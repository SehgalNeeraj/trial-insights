"""Fetch IBD trials from the ClinicalTrials.gov v2 API into data/raw/."""
import datetime, json, sys, time, urllib.parse, urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "ctgov_ibd.json"
SOURCE = OUT.parent.parent / "clean" / "source.json"  # when and from which API version the data came
FIELDS = ("NCTId|BriefTitle|OverallStatus|WhyStopped|Phase|EnrollmentCount|StartDate|"
          "PrimaryCompletionDate|LeadSponsorName|LeadSponsorClass|Condition|InterventionType|"
          "LocationCountry|DesignAllocation|DesignMasking|StudyType|HasResults|StdAge|Sex|OrgStudyId|SecondaryId|SecondaryIdType|SecondaryIdDomain")
COND = '"inflammatory bowel disease" OR "Crohn disease" OR "ulcerative colitis"'

def check_complete(got, total):
    if got != total:
        raise RuntimeError(f"Fetched {got} of {total} trials. Partial data is not used.")

def fetch():
    studies, token, total = [], None, None
    while True:
        q = {"query.cond": COND, "pageSize": 1000, "fields": FIELDS, "countTotal": "true"}
        if token: q["pageToken"] = token
        url = "https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(q)
        with urllib.request.urlopen(url, timeout=60) as r:
            page = json.load(r)
        studies += page["studies"]
        total = page.get("totalCount", total)  # the API sends the total with the first page only
        print(f"fetched {len(studies)}/{total}", file=sys.stderr)
        token = page.get("nextPageToken")
        if not token: break
        time.sleep(0.3)
    check_complete(len(studies), total)
    with urllib.request.urlopen("https://clinicaltrials.gov/api/v2/version", timeout=30) as r:
        version = json.load(r)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(studies))
    SOURCE.parent.mkdir(parents=True, exist_ok=True)
    SOURCE.write_text(json.dumps({"fetched_on": datetime.date.today().isoformat(), "api_version": version.get("apiVersion"),
                                  "data_timestamp": version.get("dataTimestamp"), "n_studies": len(studies)}, indent=2))
    return len(studies)

if __name__ == "__main__":
    print(fetch(), "studies ->", OUT)
