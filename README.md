# trial-insights

Prototype: a plug-and-play pipeline that turns a clinical-trial registry into a dashboard with minimal human intervention.
First test case: IBD trials from ClinicalTrials.gov, with an India vs rest-of-world comparison.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python pipeline/run.py            # fetch -> clean -> analyse -> docs/index.html
.venv/bin/python pipeline/run.py --offline  # reuse data/raw
.venv/bin/python -m unittest discover -s tests
```

| Step | File | Job |
|---|---|---|
| fetch | pipeline/fetch.py | Pull records from the ClinicalTrials.gov v2 API |
| clean | pipeline/clean.py | Flatten, standardise, and build `data/clean/id_map.csv` (NCT ID <-> CTRI / EU / sponsor reference numbers) |
| analyse | pipeline/analyse.py | Stop rates with 95% intervals, trend, India vs world (all and like for like), six algorithms compared |
| dashboard | pipeline/dashboard.py + template.html | One self-contained, interactive HTML page in `docs/` |

## Data and licences

- **Code:** MIT (see `LICENSE`).
- **Data:** from [ClinicalTrials.gov](https://clinicaltrials.gov), a service of the U.S. National Library of Medicine. It is *not* covered by the MIT licence and stays subject to the [ClinicalTrials.gov terms](https://clinicaltrials.gov/about-site/terms-conditions). Courtesy of the U.S. National Library of Medicine. Some records may carry third-party copyright. This project is independent and not endorsed by NLM or NIH, and its data may not be current: `data/clean/source.json` records when and from which API version it was fetched.

## Weekly refresh

`.github/workflows/refresh.yml` re-fetches the data every Monday (03:00 UTC), runs the tests, rebuilds the dashboard and commits the result; GitHub Pages then republishes it. It can also be run by hand from the repo's Actions tab. If the tests or the fetch fail, nothing is committed and the live page stays as it was.

## Design choices worth knowing

- The model only sees facts fixed at registration. Enrollment, countries, Indian site and start year are left out because the registry's values reveal the outcome (e.g. withdrawn trials lose their site list).
- India is compared twice: all trials, and like for like (industry, Phase 2-3, five or more countries). Withdrawn trials are excluded there because their country is often unknown.
- Groups under 30 trials are flagged, and headings only make a claim when the numbers support it.
- Partial or near-empty fetches abort the run before any file is written, apart from the raw download.
- Known gap: many Indian trials are only in CTRI (ctri.nic.in). `id_map.csv` is the hook for adding it.
