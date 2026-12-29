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
    cd, uc = bool(re.search(r"crohn", t)), bool(re.search(r"ulcerative|\buc\b|proctitis", t))
    if cd and uc: return "Both CD & UC / IBD"
    if cd: return "Crohn's"
    if uc: return "Ulcerative colitis"
    return "IBD (general)"

# Free-text stop reasons -> a few standard categories. First match wins, so specific causes come first.
REASONS = [
    ("Recruitment / enrollment", r"(enrol\w*|recruit\w*) futil"),
    ("Safety", r"safety (concern|issue|reason|signal|finding|margin|problem)|adverse|toxic|tolerab"),
    ("Efficacy / futility", r"efficacy|futil|(lack|absence) of (\w+ )?(benefit|effect|response)|no (\w+ )?(benefit|effect)\b|ineffective|primary endpoint"),
    ("COVID-19", r"covid|pandemic|sars-cov"),
    ("Recruitment / enrollment", r"recruit|enrol|accru|inclusion|feasib|(lack|low number|insufficient number|shortage) of[^.;]{0,40}(patient|subject|participant)|(no|few|insufficient) (eligible )?(patient|subject|participant)"),
    ("Funding / business", r"fund|financ|budget|sponsor|business|strateg|commercial|portfolio|priorit|company|bankrupt"),
    ("Staff, sites or supply", r"supply|logistic|drug availab|manufactur|\bsites?\b|staff|investigator|\bpi\b|left (the )?institution|resident"),
]
# "Not due to safety concerns", "no safety issues", "reasons other than safety": the cause is being denied, so ignore it.
TOPIC = r"(safety|efficacy)( (concerns?|issues?|reasons?|problems?|signals?))?"
DENIED = re.compile(rf"(\bnon-?|\bno (\w+ ){{0,3}}?|\bnot (due|related|because|based|linked|for)[^.;,]{{0,40}}?|\bunrelated to (any )?|\bother than (for )?){TOPIC}( (and/or|or|and|nor) {TOPIC})?")

def stop_reason(text):
    if not isinstance(text, str) or not text.strip(): return None
    t = DENIED.sub(" ", text.lower())
    for name, pat in REASONS:
        if re.search(pat, t): return name
    return "Other / unclear"

def phase_label(phases, study_type):
    """Readable phase. Observational studies have no phase by design; 'NA' means a trial of a device, diet, procedure, etc."""
    if study_type == "OBSERVATIONAL": return "Observational"
    if not phases or phases == ["NA"]: return "No drug phase"
    if phases == ["EARLY_PHASE1"]: return "Early Phase 1"
    return "Phase " + "/".join(p.replace("PHASE", "") for p in phases)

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

def build(raw):
    """Raw API records -> (trials table, reference-number map, data-quality counts). Writes nothing."""
    rows = []
    for s in raw:
        p = s["protocolSection"]
        study_type = g(p, "designModule", "studyType")
        if study_type == "EXPANDED_ACCESS": continue  # access programmes, not trials
        conds = g(p, "conditionsModule", "conditions", default=[])
        countries = sorted({l.get("country") for l in g(p, "contactsLocationsModule", "locations", default=[]) if l.get("country")})
        phases = g(p, "designModule", "phases", default=[])
        rows.append({
            "nct_id": g(p, "identificationModule", "nctId"),
            "title": g(p, "identificationModule", "briefTitle"),
            "status": g(p, "statusModule", "overallStatus"),
            "why_stopped": g(p, "statusModule", "whyStopped"),
            "start_year": year(g(p, "statusModule", "startDateStruct", "date")),
            "phase": phase_label(phases, study_type),
            "study_type": study_type,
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
    qa["reference_ids"] = len(idmap)
    qa["trials_with_ctri_id"] = int(idmap[idmap.registry == "CTRI (India)"].nct_id.nunique())
    qa["by_registry"] = idmap.registry.value_counts().to_dict()
    return df, idmap, qa

def save(df, idmap, qa):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    idmap.to_csv(OUT.parent / "id_map.csv", index=False)
    (OUT.parent / "qa.json").write_text(json.dumps(qa, indent=2))
