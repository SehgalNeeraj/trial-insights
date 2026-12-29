"""Render the results as one self-contained HTML page. Layout and charts live in template.html; this fills in the data."""
import json
from html import escape as e
from pathlib import Path
from urllib.parse import quote
from fetch import COND

TEMPLATE = Path(__file__).with_name("template.html")
SAFE_LT = chr(92) + "u003c"  # JSON escape for '<', so registry text can never close the script tag

def source_line(src):
    """Where the data came from, with links to the original dataset and the exact search."""
    search = "https://clinicaltrials.gov/search?cond=" + quote(COND) + "&viewType=Table"
    snap = (src.get("data_timestamp") or src.get("fetched_on") or "unknown")[:10]
    return (f'Source: <a href="https://clinicaltrials.gov">ClinicalTrials.gov</a> (<a href="{e(search)}">see these trials there</a>, or '
            '<a href="https://github.com/SehgalNeeraj/trial-insights/raw/main/data/clean/trials.csv">download our cleaned data</a>), '
            f'data as of {e(snap)}. Courtesy of the U.S. National Library of Medicine.')

def source_notice():
    return ("This site is independent and not endorsed by the U.S. National Library of Medicine or the NIH. The data may not be the most "
            "up to date or accurate version; check ClinicalTrials.gov for the current record. Some records may carry third-party copyright. "
            'See the <a href="https://clinicaltrials.gov/about-site/terms-conditions">ClinicalTrials.gov terms and conditions</a>. '
            'Our code is MIT-licensed; the data is not covered by that licence.')

def qa_items(qa):
    return (f"<li>Data gaps: {qa['stopped_without_reason']} stopped trials give no reason, {qa['no_country_listed']} trials list no country and "
            f"{qa['missing_start_year']} have no start year.</li>\n"
            f"<li>Each trial's other reference numbers ({qa['reference_ids']:,} in all, {qa['trials_with_ctri_id']} trials with a CTRI number) are kept in "
            '<a href="https://github.com/SehgalNeeraj/trial-insights/blob/main/data/clean/id_map.csv">id_map.csv</a>.</li>\n')

def render(slices, qa, src):
    """slices: {name shown in the filter: analyse.summary(...)}"""
    data = json.dumps(slices, allow_nan=False).replace("<", SAFE_LT)
    page = TEMPLATE.read_text(encoding="utf-8")
    for key, value in (("__SOURCE__", source_line(src)), ("__NOTICE__", source_notice()), ("__QA__", qa_items(qa)), ("__DATA__", data)):
        page = page.replace(key, value)
    return page
