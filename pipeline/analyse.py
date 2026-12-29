"""Statistics for the dashboard. Pure functions over the cleaned trials table."""
import math
import pandas as pd
from scipy.stats import fisher_exact
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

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

def model_report(df):
    """Compare two models on predicting early stops; only claim a pattern if it beats chance by a clear margin."""
    c = closed(df).copy()
    if c.stopped.sum() < MIN_STOPPED_FOR_MODEL:
        return dict(verdict="insufficient data", has_signal=False, n=len(c), stopped=int(c.stopped.sum()))
    X = pd.get_dummies(c[FEATURES].astype({"randomised": int, "masked": int}), dtype=float)
    y = c.stopped.astype(int).values
    cv = StratifiedKFold(5, shuffle=True, random_state=0)
    models = {"Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
              "Random forest": RandomForestClassifier(300, min_samples_leaf=5, random_state=0, n_jobs=-1)}
    auc = {name: float(cross_val_score(m, X, y, cv=cv, scoring="roc_auc").mean()) for name, m in models.items()}
    best = max(auc, key=auc.get); signal = auc[best] >= SIGNAL_AUC
    report = dict(verdict="pattern found" if signal else "no reliable pattern", has_signal=signal, n=len(c),
                  stopped=int(y.sum()), cv_auc=auc, best=best, importance=[])
    if signal:
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, stratify=y, random_state=0)
        m = models[best].fit(Xtr, ytr)
        imp = permutation_importance(m, Xte, yte, scoring="roc_auc", n_repeats=10, random_state=0)
        scores = {}
        for col, v in zip(X.columns, imp.importances_mean):  # fold dummy columns back to their feature
            feat = next(f for f in FEATURES if col == f or col.startswith(f + "_"))
            scores[feat] = scores.get(feat, 0) + max(v, 0)
        report["importance"] = sorted(((LABELS[k], float(v)) for k, v in scores.items()), key=lambda x: -x[1])
    return report

def summary(df):
    """Everything the dashboard shows for one slice of trials."""
    c = closed(df)
    return dict(trials=len(df), overall=rate_row("All", c), status={s: int((c.status == s).sum()) for s in CLOSED},
                by_phase=stop_rate_by(df, "phase").to_dict("records"), by_sponsor=stop_rate_by(df, "sponsor_type").to_dict("records"),
                reasons=stop_reasons(df), trend=trend(df), india=india_vs_world(df), model=model_report(df))
