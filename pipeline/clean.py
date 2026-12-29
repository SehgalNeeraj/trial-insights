"""Flatten raw API records and standardise them into data/clean/trials.csv."""
import json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW, OUT = ROOT / "data/raw/ctgov_ibd.json", ROOT / "data/clean/trials.csv"

def g(d, *path, default=None):
    for p in path:
        if not isinstance(d, dict) or p not in d: return default
        d = d[p]
    return d

def year(s):
    m = re.match(r"(\d{4})", s or "")
    return int(m.group(1)) if m else None

def condition_group(conds):
    t = " ".join(conds).lower()
    cd, uc = bool(re.search(r"crohn", t)), bool(re.search(r"ulcerative|colitis", t))
    if cd and uc: return "Both CD & UC / IBD"
    if cd: return "Crohn's"
    if uc: return "Ulcerative colitis"
    return "IBD (general)"

# Free-text stop reasons -> a few standard categories
REASONS = [
    ("Recruitment / enrollment", r"recruit|enrol|accrual|low (patient|subject)|participants|feasib"),
    ("Funding / business", r"fund|sponsor|business|strategic|commercial|financ|portfolio|priorit|company|budget"),
    ("Efficacy / futility", r"efficacy|futil|lack of|no benefit|interim analysis|endpoint"),
    ("Safety", r"safety|adverse|toxic|tolerab"),
    ("COVID-19", r"covid|pandemic|sars"),
    ("Logistics / drug supply", r"supply|logistic|drug availab|manufactur|site|staff|investigator|pi left|moved"),
]
def stop_reason(text):
    if not isinstance(text, str) or not text.strip(): return None
    t = text.lower()
    for name, pat in REASONS:
        if re.search(pat, t): return name
    return "Other / unclear"

def phase_label(phases):
    """Readable phase label. The registry's 'NA' must not look like a missing value to pandas."""
    if not phases: return "Not stated"
    return "/".join("Not applicable" if p == "NA" else p.replace("EARLY_PHASE", "Early Phase ").replace("PHASE", "Phase ") for p in phases)

def is_stopped(status):
    """Stopped early = terminated or withdrawn. Suspended trials may resume, so they don't count."""
    return status in ("TERMINATED", "WITHDRAWN")

def sponsor_type(c):
    return {"INDUSTRY": "Industry", "NIH": "Government/NIH", "FED": "Government/NIH",
            "OTHER_GOV": "Government/NIH", "OTHER": "Academic / other"}.get(c, "Other")

def registry_of(id_, domain, typ):
    """Work out which registry an alternate ID belongs to."""
    t = f"{id_} {domain or ''} {typ or ''}".upper()
    if re.search(r"CTRI/\d{4}/", t): return "CTRI (India)"
    if re.search(r"\d{4}-\d{6}-\d{2}", t) or "EUDRACT" in t or "EU CT" in t: return "EU (EudraCT/CTIS)"
    if re.search(r"\bNCT\d{8}\b", t): return "ClinicalTrials.gov"
    if "ISRCTN" in t: return "ISRCTN (UK)"
    if re.search(r"JPRN|UMIN|JRCT", t): return "Japan"
    if re.search(r"CHICTR|ChiCTR".upper(), t): return "ChiCTR (China)"
    if "REGISTRY" in t or typ == "REGISTRY": return "Other registry"
    return "Sponsor / other"

def build_id_map(raw):
    """One row per (trial, reference number): the mapping that links records across registries."""
    out = []
    for s in raw:
        p = s["protocolSection"]; nct = g(p, "identificationModule", "nctId")
        org = g(p, "identificationModule", "orgStudyIdInfo", "id")
        if org: out.append({"nct_id": nct, "ref_id": org, "id_kind": "org_study_id", "registry": registry_of(org, None, None)})
        for sec in g(p, "identificationModule", "secondaryIdInfos", default=[]):
            out.append({"nct_id": nct, "ref_id": sec.get("id"), "id_kind": sec.get("type", "SECONDARY").lower(),
                        "registry": registry_of(sec.get("id", ""), sec.get("domain"), sec.get("type"))})
    return pd.DataFrame(out).drop_duplicates()

def clean():
    rows = []
    raw = json.load(open(RAW))
    for s in raw:
        p = s["protocolSection"]
        conds = g(p, "conditionsModule", "conditions", default=[])
        countries = sorted({l.get("country") for l in g(p, "contactsLocationsModule", "locations", default=[]) if l.get("country")})
        phases = g(p, "designModule", "phases", default=[])
        rows.append({
            "nct_id": g(p, "identificationModule", "nctId"),
            "title": g(p, "identificationModule", "briefTitle"),
            "status": g(p, "statusModule", "overallStatus"),
            "why_stopped": g(p, "statusModule", "whyStopped"),
            "start_year": year(g(p, "statusModule", "startDateStruct", "date")),
            "phase": phase_label(phases),
            "study_type": g(p, "designModule", "studyType"),
            "enrollment": g(p, "designModule", "enrollmentInfo", "count"),
            "sponsor": g(p, "sponsorCollaboratorsModule", "leadSponsor", "name"),
            "sponsor_type": sponsor_type(g(p, "sponsorCollaboratorsModule", "leadSponsor", "class")),
            "condition_group": condition_group(conds),
            "randomised": g(p, "designModule", "designInfo", "allocation") == "RANDOMIZED",
            "masked": g(p, "designModule", "designInfo", "maskingInfo", "masking") not in (None, "NONE"),
            "has_results": bool(s.get("hasResults")),
            "n_countries": len(countries),
            "countries": "|".join(countries),
            "in_india": "India" in countries,
            "in_us": "United States" in countries,
        })
    df = pd.DataFrame(rows)
    idmap = build_id_map(raw)
    df["stopped"] = df.status.map(is_stopped)
    df["stop_reason"] = df.why_stopped.map(stop_reason)
    df["region"] = df.apply(lambda r: "India" if r.in_india else ("No site listed" if r.n_countries == 0 else "Rest of world"), axis=1)
    # Data-quality report: what the pipeline had to cope with
    qa = {"rows": len(df), "dup_ids": int(df.nct_id.duplicated().sum()),
          "missing_start_year": int(df.start_year.isna().sum()),
          "missing_enrollment": int(df.enrollment.isna().sum()),
          "no_country_listed": int((df.n_countries == 0).sum()),
          "stopped_without_reason": int((df.stopped & df.why_stopped.isna()).sum())}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    idmap.to_csv(ROOT / "data/clean/id_map.csv", index=False)
    qa["reference_ids"] = len(idmap); qa["trials_with_ctri_id"] = int(idmap[idmap.registry == "CTRI (India)"].nct_id.nunique())
    qa["by_registry"] = idmap.registry.value_counts().to_dict()
    (ROOT / "data/clean/qa.json").write_text(json.dumps(qa, indent=2))
    return df, qa

if __name__ == "__main__":
    df, qa = clean(); print(qa)
