"""One command: fetch -> clean -> analyse -> docs/index.html.   python pipeline/run.py [--offline]"""
import json, sys
from pathlib import Path
import pandas as pd
import fetch, clean, analyse, dashboard

ROOT = Path(__file__).resolve().parent.parent
MIN_TRIALS = 100  # fewer than this means the API call went wrong, not that IBD has few trials

def ensure_enough(df):
    if len(df) < MIN_TRIALS:
        raise RuntimeError(f"Only {len(df)} trials came back (expected thousands). Dashboard left unchanged.")

def main(offline=False):
    if not offline: fetch.fetch()
    df, qa = clean.clean()
    ensure_enough(df)
    idmap = pd.read_csv(ROOT / "data/clean/id_map.csv")
    results = dict(
        by_phase=analyse.stop_rate_by(df, "phase"), by_sponsor=analyse.stop_rate_by(df, "sponsor_type"),
        by_disease=analyse.stop_rate_by(df, "condition_group"), reasons=analyse.stop_reasons(df),
        india=analyse.india_vs_world(df), model=analyse.model_report(df))
    src = json.loads((ROOT / "data/clean/source.json").read_text())
    out = ROOT / "docs/index.html"; out.parent.mkdir(exist_ok=True)
    out.write_text(dashboard.render(df, qa, idmap, results, src))
    print("wrote", out)

if __name__ == "__main__":
    try: main("--offline" in sys.argv)
    except Exception as e: sys.exit(f"FAILED: {e}")
