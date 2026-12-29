# trial-insights

Prototype: a plug-and-play pipeline that turns a clinical-trial registry into a dashboard with minimal human intervention.
First test case: IBD trials from ClinicalTrials.gov, with an India vs rest-of-world comparison.

```bash
python3 -m venv .venv && .venv/bin/pip install pandas scikit-learn scipy
.venv/bin/python pipeline/run.py            # fetch -> clean -> analyse -> docs/index.html
.venv/bin/python pipeline/run.py --offline  # reuse data/raw
.venv/bin/python -m unittest discover -s tests
```

| Step | File | Job |
|---|---|---|
| fetch | pipeline/fetch.py | Pull records from the ClinicalTrials.gov v2 API |
| clean | pipeline/clean.py | Flatten, standardise, and build `data/clean/id_map.csv` (NCT ID <-> CTRI / EU / sponsor reference numbers) |
| analyse | pipeline/analyse.py | Stop rates with 95% intervals, India vs world, model comparison |
| dashboard | pipeline/dashboard.py | One self-contained HTML page in `docs/` |

Design choices worth knowing:
- Planned enrollment is **not** a model feature: the registry records it after the outcome (withdrawn = 0), which leaks the answer.
- Groups under 30 trials are flagged; the model only reports a pattern if it clearly beats chance, and always says association, not cause.
- A near-empty fetch aborts the run and leaves the last dashboard untouched.
- Known gap: many Indian trials are only in CTRI (ctri.nic.in), which has no API. `id_map.csv` is the hook for adding it.
