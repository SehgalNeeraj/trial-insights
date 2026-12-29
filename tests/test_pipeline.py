import sys, unittest
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import clean, analyse, run, dashboard

def frame(n_india_closed=10, n_world_closed=100):
    rows = []
    for i in range(n_world_closed):
        rows.append(dict(status="TERMINATED" if i % 4 == 0 else "COMPLETED", region="Rest of world", sponsor_type="Industry",
                         phase="Phase 3", enrollment=100 + i, randomised=True, masked=True, has_results=True,
                         stop_reason="Funding / business", start_year=2010 + i % 10, n_countries=3, in_india=False,
                         condition_group="Crohn's", study_type="INTERVENTIONAL"))
    for i in range(n_india_closed):
        rows.append(dict(status="TERMINATED" if i % 2 == 0 else "COMPLETED", region="India", sponsor_type="Academic / other",
                         phase="Phase 2", enrollment=50, randomised=False, masked=False, has_results=False,
                         stop_reason="Recruitment / enrollment", start_year=2015, n_countries=1, in_india=True,
                         condition_group="Ulcerative colitis", study_type="INTERVENTIONAL"))
    rows.append(dict(status="RECRUITING", region="India", sponsor_type="Academic / other", phase="Phase 2", enrollment=20,
                     randomised=False, masked=False, has_results=False, stop_reason=None, start_year=2025, n_countries=1,
                     in_india=True, condition_group="Crohn's", study_type="INTERVENTIONAL"))
    df = pd.DataFrame(rows)
    df["stopped"] = df.status.map(clean.is_stopped)
    return df

class CleanTests(unittest.TestCase):
    def test_suspended_trials_are_not_counted_as_stopped(self):
        self.assertTrue(clean.is_stopped("TERMINATED")); self.assertTrue(clean.is_stopped("WITHDRAWN"))
        self.assertFalse(clean.is_stopped("SUSPENDED")); self.assertFalse(clean.is_stopped("RECRUITING"))
    def test_free_text_stop_reasons_get_standard_categories(self):
        self.assertEqual(clean.stop_reason("Slow recruitment"), "Recruitment / enrollment")
        self.assertEqual(clean.stop_reason("Sponsor business decision"), "Funding / business")
        self.assertIsNone(clean.stop_reason(None))
    def test_ctri_numbers_are_recognised_as_indian_registry(self):
        self.assertEqual(clean.registry_of("CTRI/2011/08/001944", None, "REGISTRY"), "CTRI (India)")
        self.assertEqual(clean.registry_of("2019-001234-12", None, None), "EU (EudraCT/CTIS)")
    def test_id_map_links_every_reference_number_to_its_nct_id(self):
        raw = [{"protocolSection": {"identificationModule": {"nctId": "NCT1", "orgStudyIdInfo": {"id": "ABC-1"},
                "secondaryIdInfos": [{"id": "CTRI/2011/08/001944", "type": "REGISTRY"}]}}}]
        m = clean.build_id_map(raw)
        self.assertEqual(set(m.ref_id), {"ABC-1", "CTRI/2011/08/001944"}); self.assertEqual(set(m.nct_id), {"NCT1"})

class AnalyseTests(unittest.TestCase):
    def test_ongoing_trials_are_excluded_from_stop_rates(self):
        t = analyse.stop_rate_by(frame(), "region").set_index("group")
        self.assertEqual(t.loc["India", "n"], 10)  # the recruiting one is not counted
    def test_stop_rate_comes_with_a_confidence_interval(self):
        t = analyse.stop_rate_by(frame(), "region").set_index("group")
        self.assertLess(t.loc["India", "lo"], 0.5); self.assertGreater(t.loc["India", "hi"], 0.5)
    def test_small_groups_are_flagged_not_trusted(self):
        t = analyse.stop_rate_by(frame(), "region").set_index("group")
        self.assertTrue(t.loc["India", "small"]); self.assertFalse(t.loc["Rest of world", "small"])
    def test_india_vs_world_reports_both_sides_and_warns_when_india_is_small(self):
        c = analyse.india_vs_world(frame())
        self.assertEqual(set(c["regions"]), {"India", "Rest of world"}); self.assertTrue(c["india_small"])
    def test_wilson_interval_brackets_the_estimate(self):
        lo, hi = analyse.wilson(25, 100); self.assertLess(lo, 0.25); self.assertGreater(hi, 0.25)
    def test_model_says_no_signal_when_labels_are_random(self):
        rng = np.random.default_rng(0); df = frame(0, 400); df["stopped"] = rng.random(len(df)) < 0.25
        df["enrollment"] = rng.integers(10, 500, len(df)); df["start_year"] = rng.integers(2000, 2024, len(df))
        self.assertFalse(analyse.model_report(df)["has_signal"])
    def test_model_refuses_when_too_few_stopped_trials(self):
        df = frame(0, 40); df["stopped"] = False
        self.assertEqual(analyse.model_report(df)["verdict"], "insufficient data")

class LeakageTests(unittest.TestCase):
    def test_enrollment_alone_cannot_fake_a_pattern(self):
        # Registry enrollment is recorded AFTER the outcome (withdrawn = 0), so it must never feed the model.
        rng = np.random.default_rng(1); df = frame(0, 400); df["stopped"] = rng.random(len(df)) < 0.25
        df["enrollment"] = np.where(df.stopped, 0, 200); df["start_year"] = 2015
        self.assertFalse(analyse.model_report(df)["has_signal"])
    def test_registry_phase_codes_become_readable_labels(self):
        self.assertEqual(clean.phase_label(["NA"]), "Not applicable"); self.assertEqual(clean.phase_label(["PHASE2", "PHASE3"]), "Phase 2/Phase 3")
        self.assertEqual(clean.phase_label(["EARLY_PHASE1"]), "Early Phase 1"); self.assertEqual(clean.phase_label([]), "Not stated")

class AttributionTests(unittest.TestCase):
    SRC = {"fetched_on": "2026-12-29", "data_timestamp": "2026-12-28T10:00:05", "api_version": "2.0.5"}
    def test_reader_can_trace_numbers_to_the_original_dataset(self):
        h = dashboard.source_line(self.SRC)
        self.assertIn('href="https://clinicaltrials.gov"', h); self.assertIn("clinicaltrials.gov/search?cond=", h)
        self.assertIn("Courtesy of the U.S. National Library of Medicine", h); self.assertIn("2026-12-28", h)
    def test_page_says_it_is_not_endorsed_and_may_be_out_of_date(self):
        h = dashboard.source_notice()
        self.assertIn("not endorsed", h.lower()); self.assertIn("up to date", h.lower()); self.assertIn("terms", h.lower())

class RunTests(unittest.TestCase):
    def test_a_near_empty_fetch_never_overwrites_the_dashboard(self):
        with self.assertRaises(RuntimeError): run.ensure_enough(pd.DataFrame({"a": range(5)}))

if __name__ == "__main__": unittest.main()
