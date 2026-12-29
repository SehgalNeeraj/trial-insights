"""Statistics for the dashboard. Pure functions over the cleaned trials table."""
import math
import numpy as np
import pandas as pd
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

def stop_rate_by(df, col):
    rows = []
    for key, g in closed(df).groupby(col, dropna=False):
        n, s = len(g), int(g.stopped.sum()); lo, hi = wilson(s, n)
        rows.append(dict(group=str(key), n=n, stopped=s, rate=s / n, lo=lo, hi=hi, small=n < MIN_N))
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)

def stop_reasons(df):
    return df[df.stopped].stop_reason.fillna("No reason given").value_counts().rename_axis("reason").reset_index(name="n")

def india_vs_world(df):
    d = df[df.region.isin(["India", "Rest of world"])]
    out = {}
    for name, g in d.groupby("region"):
        c = closed(g); s = int(c.stopped.sum()); lo, hi = wilson(s, len(c))
        out[name] = dict(trials=len(g), closed=len(c), stop_rate=s / len(c) if len(c) else None, lo=lo, hi=hi,
                         industry_share=float((g.sponsor_type == "Industry").mean()),
                         randomised_share=float(g.randomised.mean()), results_share=float(g.has_results.mean()),
                         median_enrollment=float(g.enrollment.median()), top_phase=g.phase.mode().iat[0])
    return dict(regions=out, india_small=out.get("India", {}).get("closed", 0) < MIN_N,
                excluded_no_site=int((df.region == "No site listed").sum()))

# Planned size is deliberately absent: the registry records enrollment after the outcome is known
# (withdrawn trials show 0, terminated ones show who actually joined), so it would leak the answer.
FEATURES = ["phase", "sponsor_type", "condition_group", "randomised", "masked",
            "start_year", "n_countries", "in_india"]
LABELS = {"phase": "Phase", "sponsor_type": "Sponsor type", "condition_group": "Disease type", "randomised": "Randomised",
          "masked": "Masked/blinded", "start_year": "Start year",
          "n_countries": "Number of countries", "in_india": "Has an Indian site"}

def model_report(df):
    """Compare two models on predicting early stops; only claim a pattern if it beats chance by a clear margin."""
    c = closed(df).copy()
    if c.stopped.sum() < MIN_STOPPED_FOR_MODEL:
        return dict(verdict="insufficient data", has_signal=False, n=len(c), stopped=int(c.stopped.sum()))
    c["start_year"] = c.start_year.fillna(c.start_year.median())
    X = pd.get_dummies(c[FEATURES].astype({"randomised": int, "masked": int, "in_india": int}), dtype=float)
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
