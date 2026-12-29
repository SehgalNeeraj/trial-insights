import sys, unittest
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import clean, analyse, run, dashboard, fetch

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
    def test_india_comparison_includes_a_like_for_like_view(self):
        df = frame(); df.loc[df.region == "Rest of world", "n_countries"] = 10
        views = analyse.india_vs_world(df)["views"]
        self.assertEqual([v["key"] for v in views], ["all", "like_for_like"])
        like = {r["group"]: r for r in views[1]["rows"]}
        self.assertEqual(like["Rest of world"]["n"], 100)
        self.assertEqual(like["India"]["n"], 0)  # the Indian fixtures are single-country academic trials
        self.assertTrue(views[0]["rows"][0]["small"])
    def test_withdrawn_trials_are_left_out_of_the_india_comparison(self):
        df = frame(); df.loc[df.region == "India", "status"] = "WITHDRAWN"
        self.assertEqual(analyse.india_vs_world(df)["views"][0]["rows"][0]["n"], 0)
    def test_recent_years_with_many_ongoing_trials_are_not_in_the_trend(self):
        df = pd.concat([frame(0, 100), frame(0, 100).assign(start_year=2025, status="RECRUITING", stopped=False)])
        self.assertNotIn(2025, [r["year"] for r in analyse.trend(df)])
    def test_wilson_interval_brackets_the_estimate(self):
        lo, hi = analyse.wilson(25, 100); self.assertLess(lo, 0.25); self.assertGreater(hi, 0.25)
    def test_model_says_no_signal_when_labels_are_random(self):
        rng = np.random.default_rng(0); df = frame(0, 400); df["stopped"] = rng.random(len(df)) < 0.25
        df["enrollment"] = rng.integers(10, 500, len(df)); df["start_year"] = rng.integers(2000, 2024, len(df))
        self.assertFalse(analyse.model_report(df)["has_signal"])
    def test_model_refuses_when_too_few_stopped_trials(self):
        df = frame(0, 40); df["stopped"] = False
        self.assertEqual(analyse.model_report(df)["verdict"], "insufficient data")

class AlgorithmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(3); df = frame(0, 400).iloc[:400].copy(); df["phase"] = rng.choice(["Phase 1", "Phase 2"], 400)
        df["stopped"] = rng.random(400) < np.where(df.phase == "Phase 2", .6, .1)  # only phase carries a signal
        cls.report = analyse.model_report(df)
    def test_every_algorithm_reports_score_spread_and_warning_quality(self):
        algos = self.report["algorithms"]; self.assertEqual(len(algos), 6)
        for a in algos:
            self.assertLessEqual(a["lo"], a["auc"]); self.assertLessEqual(a["auc"], a["hi"]); self.assertTrue(0 <= a["top_hit"] <= 1)
        self.assertEqual([a["auc"] for a in algos], sorted((a["auc"] for a in algos), reverse=True))
    def test_every_algorithm_finds_the_one_fact_that_matters(self):
        for a in self.report["algorithms"]:
            self.assertEqual(max(a["importance"], key=a["importance"].get), "Phase", a["name"])

class LeakageTests(unittest.TestCase):
    def test_enrollment_alone_cannot_fake_a_pattern(self):
        # Registry enrollment is recorded AFTER the outcome (withdrawn = 0), so it must never feed the model.
        rng = np.random.default_rng(1); df = frame(0, 400); df["stopped"] = rng.random(len(df)) < 0.25
        df["enrollment"] = np.where(df.stopped, 0, 200); df["start_year"] = 2015
        self.assertFalse(analyse.model_report(df)["has_signal"])
    def test_site_list_cannot_fake_a_pattern(self):
        # Withdrawn trials often lose their site list, so country counts reveal the outcome.
        rng = np.random.default_rng(1); df = frame(0, 400); df["stopped"] = rng.random(len(df)) < 0.25
        df["n_countries"] = np.where(df.stopped, 0, 5); df["in_india"] = ~df.stopped
        self.assertFalse(analyse.model_report(df)["has_signal"])
    def test_registry_phase_codes_become_readable_labels(self):
        self.assertEqual(clean.phase_label(["NA"], "INTERVENTIONAL"), "No drug phase")
        self.assertEqual(clean.phase_label(["PHASE2", "PHASE3"], "INTERVENTIONAL"), "Phase 2/3")
        self.assertEqual(clean.phase_label(["EARLY_PHASE1"], "INTERVENTIONAL"), "Early Phase 1")
        self.assertEqual(clean.phase_label([], "OBSERVATIONAL"), "Observational")
    def test_a_denied_safety_problem_is_not_a_safety_stop(self):
        for text in ("Not due to safety concerns, but changes in strategy", "Evidence of very low probability to success. No safety issues",
                     "Early Termination for Reasons other than Safety", "Terminated for business purposes, not for safety or efficacy reasons",
                     "Difficulty enrolling. There were no safety and/or efficacy concerns", "Decision by the company (not related to safety or efficacy)"):
            self.assertNotIn(clean.stop_reason(text), ("Safety", "Efficacy / futility"), text)
        self.assertEqual(clean.stop_reason("Adverse Event"), "Safety")
        self.assertEqual(clean.stop_reason("Sponsor stopped due to safety concerns"), "Safety")
    def test_lack_of_patients_is_recruitment_and_lack_of_efficacy_is_efficacy(self):
        self.assertEqual(clean.stop_reason("Lack of eligible and interested patients"), "Recruitment / enrollment")
        self.assertEqual(clean.stop_reason("The study did not show efficacy"), "Efficacy / futility")
        self.assertEqual(clean.stop_reason("lack of efficacy"), "Efficacy / futility")
    def test_other_kinds_of_colitis_are_not_ulcerative_colitis(self):
        self.assertEqual(clean.condition_group(["Microscopic colitis", "Inflammatory Bowel Diseases"]), "IBD (general)")

class AttributionTests(unittest.TestCase):
    SRC = {"fetched_on": "2026-12-29", "data_timestamp": "2026-12-28T10:00:05", "api_version": "2.0.5"}
    def test_reader_can_trace_numbers_to_the_original_dataset(self):
        h = dashboard.source_line(self.SRC)
        self.assertIn('href="https://clinicaltrials.gov"', h); self.assertIn("clinicaltrials.gov/search?cond=", h)
        self.assertIn("&amp;viewType=Table", h)  # opens on the list of trials; the default view leads with a filter form
        self.assertIn("trials.csv", h)
        self.assertIn("Courtesy of the U.S. National Library of Medicine", h); self.assertIn("2026-12-28", h)
    def test_page_says_it_is_not_endorsed_and_may_be_out_of_date(self):
        h = dashboard.source_notice()
        self.assertIn("not endorsed", h.lower()); self.assertIn("up to date", h.lower()); self.assertIn("terms", h.lower())

class DashboardTests(unittest.TestCase):
    def page(self, df):
        return dashboard.render({"All IBD": analyse.summary(df)}, {"missing_start_year": 0, "missing_enrollment": 0, "no_country_listed": 0,
            "stopped_without_reason": 0, "trials_with_ctri_id": 0, "reference_ids": 0}, AttributionTests.SRC)
    def test_page_has_no_unfilled_placeholders_and_no_nan(self):
        h = self.page(frame()); self.assertNotIn("__", h.split("<script")[0]); self.assertNotIn("NaN,", h)
    def test_registry_text_cannot_break_out_of_the_page(self):
        df = frame(); df["sponsor_type"] = "</script><script>alert(1)</script>"
        self.assertNotIn("<script>alert(1)", self.page(df))

class FetchTests(unittest.TestCase):
    def test_a_partial_fetch_is_rejected(self):
        with self.assertRaises(RuntimeError): fetch.check_complete(2000, 4126)
        fetch.check_complete(4126, 4126)

class RunTests(unittest.TestCase):
    def test_a_near_empty_fetch_never_overwrites_the_dashboard(self):
        with self.assertRaises(RuntimeError): run.ensure_enough(pd.DataFrame({"a": range(5)}))

if __name__ == "__main__": unittest.main()
