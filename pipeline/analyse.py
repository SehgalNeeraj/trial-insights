"""Statistics for the dashboard. Pure functions over the cleaned trials table."""
import math
import numpy as np
import pandas as pd
from scipy.stats import fisher_exact
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.naive_bayes import BernoulliNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.tree import DecisionTreeClassifier

CLOSED = ["COMPLETED", "TERMINATED", "WITHDRAWN"]  # trials with a final outcome
MIN_N = 30  # below this, a rate is shown but flagged as unreliable
MIN_STOPPED_FOR_MODEL = 30
SIGNAL_AUC = 0.60

def wilson(k, n, z=1.96):
    """95% confidence interval for a proportion."""
    if n == 0: return None, None
    p, d = k / n, 1 + z * z / n
    centre, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - half) / d, (centre + half) / d

def closed(df):
    return df[df.status.isin(CLOSED)]

def rate_row(group, g):
    n, s = len(g), int(g.stopped.sum()); lo, hi = wilson(s, n)
    return dict(group=str(group), n=n, stopped=s, rate=s / n if n else None, lo=lo, hi=hi, small=n < MIN_N)

def stop_rate_by(df, col):
    rows = [rate_row(k, g) for k, g in closed(df).groupby(col, dropna=False)]
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)

def stop_reasons(df):
    counts = df[df.stopped].stop_reason.fillna("No reason given").value_counts()
    return [dict(reason=str(k), n=int(v)) for k, v in counts.items()]

ONGOING = ["RECRUITING", "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION", "SUSPENDED"]
MAX_ONGOING = 0.20

def trend(df):
    """Stop rate by start year. Skips years where many trials still run: only the quick or failed ones have ended there."""
    rows = []
    for y, g in df.dropna(subset=["start_year"]).groupby("start_year"):
        c = closed(g)
        if len(c) >= MIN_N and g.status.isin(ONGOING).mean() <= MAX_ONGOING:
            rows.append(dict(year=int(y), **rate_row(int(y), c)))
    return rows

MULTINATIONAL = 5  # countries

def india_vs_world(df):
    """Terminated vs completed only: withdrawn trials often have their site list removed, so their country is unknown."""
    d = df[df.region.isin(["India", "Rest of world"]) & df.status.isin(["COMPLETED", "TERMINATED"])]
    like = d[(d.sponsor_type == "Industry") & d.phase.isin(["Phase 2", "Phase 2/3", "Phase 3"]) & (d.n_countries >= MULTINATIONAL)]
    def view(key, label, v):
        rows = [rate_row(r, v[v.region == r]) for r in ("India", "Rest of world")]
        p = fisher_exact([[r["stopped"], r["n"] - r["stopped"]] for r in rows]).pvalue if all(r["n"] for r in rows) else None
        return dict(key=key, label=label, rows=rows, p=p)
    def share(col, test):
        return {r: float(test(d[d.region == r][col]).mean()) if (d.region == r).any() else None for r in ("India", "Rest of world")}
    return dict(
        views=[view("all", "All trials", d), view("like_for_like", "Like for like", like)],
        profile=[dict(label="Run by industry", **share("sponsor_type", lambda s: s == "Industry")),
                 dict(label="Randomised", **share("randomised", lambda s: s)),
                 dict(label="Results posted", **share("has_results", lambda s: s))],
        india_only=int(((d.region == "India") & (d.n_countries == 1)).sum()),
        trials_with_indian_site=int(df.in_india.sum()))

# Only facts fixed when a trial is registered may feed the model. Left out because they reveal the outcome:
# enrollment (withdrawn = 0), countries and Indian site (site lists are removed on withdrawal), and start year
# (a recent trial can only have ended already if it was short or failed).
FEATURES = ["phase", "sponsor_type", "condition_group", "randomised", "masked"]
LABELS = {"phase": "Phase", "sponsor_type": "Sponsor type", "condition_group": "Disease", "randomised": "Randomised", "masked": "Blinded"}

CATEGORICAL = ["phase", "sponsor_type", "condition_group"]
ALGORITHMS = {  # name: (how it works in plain words, model)
    "Logistic regression": ("adds up a weight for each fact", LogisticRegression(max_iter=2000)),
    "Decision tree": ("asks a chain of yes/no questions", DecisionTreeClassifier(max_depth=5, min_samples_leaf=20, random_state=0)),
    "Random forest": ("lets 200 varied trees vote", RandomForestClassifier(200, min_samples_leaf=5, random_state=0, n_jobs=-1)),
    "Gradient boosting": ("builds trees that correct each other", GradientBoostingClassifier(n_estimators=100, max_depth=2, random_state=0)),
    "Nearest neighbours": ("looks up the 50 most similar trials", KNeighborsClassifier(50)),
    "Naive Bayes": ("combines the odds from each fact", BernoulliNB()),
}
TOP_SHARE = 0.20  # "riskiest fifth"

def run_algorithm(name, X, y):
    """Score one algorithm on five test rounds; every trial is judged by a model that never saw it."""
    how, model = ALGORITHMS[name]
    pipe = make_pipeline(ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL)], remainder="passthrough", sparse_threshold=0), model)
    risk, scores, drops = np.zeros(len(y)), [], []
    for train, test in StratifiedKFold(5, shuffle=True, random_state=0).split(X, y):
        m = clone(pipe).fit(X.iloc[train], y[train])
        risk[test] = m.predict_proba(X.iloc[test])[:, 1]
        scores.append(roc_auc_score(y[test], risk[test]))
        drops.append(permutation_importance(m, X.iloc[test], y[test], scoring="roc_auc", n_repeats=5, random_state=0).importances_mean)
    # Many trials share the same facts and so the same risk; break ties at random, not by registry order
    order = np.lexsort((np.random.default_rng(0).random(len(y)), -risk))
    return dict(name=name, how=how, auc=float(np.mean(scores)), lo=float(min(scores)), hi=float(max(scores)),
                top_hit=float(y[order[:round(len(y) * TOP_SHARE)]].mean()),
                importance={LABELS[f]: float(v) for f, v in zip(X.columns, np.mean(drops, axis=0))})

def model_report(df):
    """Compare algorithms on predicting early stops; only claim a pattern if the best beats chance by a clear margin."""
    c = closed(df)
    if c.stopped.sum() < MIN_STOPPED_FOR_MODEL:
        return dict(verdict="insufficient data", has_signal=False, algorithms=[])
    X, y = c[FEATURES].astype({"randomised": int, "masked": int}), c.stopped.astype(int).to_numpy()
    algorithms = sorted((run_algorithm(name, X, y) for name in ALGORITHMS), key=lambda r: -r["auc"])
    signal = algorithms[0]["auc"] >= SIGNAL_AUC
    return dict(verdict="pattern found" if signal else "no reliable pattern", has_signal=signal, algorithms=algorithms)

def summary(df):
    """Everything the dashboard shows for one slice of trials."""
    c = closed(df)
    return dict(trials=len(df), overall=rate_row("All", c), status={s: int((c.status == s).sum()) for s in CLOSED},
                by_phase=stop_rate_by(df, "phase").to_dict("records"), by_sponsor=stop_rate_by(df, "sponsor_type").to_dict("records"),
                reasons=stop_reasons(df), trend=trend(df), india=india_vs_world(df), model=model_report(df))
