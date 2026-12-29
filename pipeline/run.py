"""One command: fetch -> clean -> analyse -> docs/index.html.   python pipeline/run.py [--offline]"""
import json, sys
from pathlib import Path
import fetch, clean, analyse, dashboard

ROOT = Path(__file__).resolve().parent.parent
MIN_TRIALS = 100  # fewer than this means the API call went wrong, not that IBD has few trials
BOTH = "Both CD & UC / IBD"
SLICES = {"All IBD": None, "Crohn's disease": ["Crohn's", BOTH], "Ulcerative colitis": ["Ulcerative colitis", BOTH]}

def ensure_enough(df):
    if len(df) < MIN_TRIALS:
        raise RuntimeError(f"Only {len(df)} trials came back (expected thousands). Nothing was changed.")

def main(offline=False):
    if not offline: fetch.fetch()
    df, idmap, qa = clean.build(json.loads(clean.RAW.read_text()))
    ensure_enough(df)
    slices = {name: analyse.summary(df if groups is None else df[df.condition_group.isin(groups)]) for name, groups in SLICES.items()}
    page = dashboard.render(slices, qa, json.loads(fetch.SOURCE.read_text()))
    clean.save(df, idmap, qa)  # write only once every step has succeeded
    out = ROOT / "docs/index.html"; out.parent.mkdir(exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print("wrote", out)

if __name__ == "__main__":
    try: main("--offline" in sys.argv)
    except Exception as e: sys.exit(f"FAILED: {e}")
