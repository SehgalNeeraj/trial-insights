"""Fetch IBD trials from the ClinicalTrials.gov v2 API into data/raw/."""
import json, sys, time, urllib.parse, urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "ctgov_ibd.json"
FIELDS = ("NCTId|BriefTitle|OverallStatus|WhyStopped|Phase|EnrollmentCount|StartDate|"
          "PrimaryCompletionDate|LeadSponsorName|LeadSponsorClass|Condition|InterventionType|"
          "LocationCountry|DesignAllocation|DesignMasking|StudyType|HasResults|StdAge|Sex|OrgStudyId|SecondaryId|SecondaryIdType|SecondaryIdDomain")
COND = '"inflammatory bowel disease" OR "Crohn disease" OR "ulcerative colitis"'

def fetch():
    studies, token = [], None
    while True:
        q = {"query.cond": COND, "pageSize": 1000, "fields": FIELDS, "countTotal": "true"}
        if token: q["pageToken"] = token
        url = "https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(q)
        with urllib.request.urlopen(url, timeout=60) as r:
            page = json.load(r)
        studies += page["studies"]
        print(f"fetched {len(studies)}/{page.get('totalCount')}", file=sys.stderr)
        token = page.get("nextPageToken")
        if not token: break
        time.sleep(0.3)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(studies))
    return len(studies)

if __name__ == "__main__":
    print(fetch(), "studies ->", OUT)
