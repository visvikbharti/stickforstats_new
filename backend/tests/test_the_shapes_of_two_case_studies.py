"""
Two designs of the paper's own case studies, sent to Guardian as they are.

Case Study 1 holds 40 scores: ten variants, each scored under all four editing modalities. It
was analysed with a one-way ANOVA and a Kruskal-Wallis test, as if the 40 scores came from 40
variants. Case Study 4 holds 91 tumour samples of 55 patients: ten patients gave a primary
tumour and a metastasis, and seventeen gave more than one sample. It was analysed with a test
for two independent groups, gene by gene.

With the variant or the patient given as the unit of every observation, each of the two entry
points that run such a test stops it and runs nothing in its place: Guardian's check and the
engine's route. For the complete blocks of Case Study 1 the message
names the blocked test of the same kind (repeated-measures ANOVA for an ANOVA, the Friedman test
for the Kruskal-Wallis test). For Case Study 4 no test of the registry fits, and the message
says that the patient must enter the model.

The route of the genomics page reads the same sheet. Until v1.3.0 it ran a test for every gene
and was the third entry point; it fits a count model now. It fits none until the request says
where the samples come from, and with the patients given it offers the two designs that hold
the patient.

The scores are those of the replication folder. The patients and tissues are the sample sheet of
the replication folder; the values sent for them are drawn here with a seed, because only the
design is under test.
"""

import collections
import csv
import json
import math
import random
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from core.guardian import procedures

REPLICATION = Path(__file__).resolve().parents[2] / "paper" / "replication"
CHECK = "/api/guardian/check/"
ENGINE = "/api/v1/autonomous/cascade/"
COUNT_MODELS = "/api/v1/genomics/count-models/"

with open(REPLICATION / "data" / "crispr_topsis_scores.json", encoding="utf-8") as handle:
    SCORES = json.load(handle)
MODALITIES = list(dict.fromkeys(row["modality"] for row in SCORES))
CS1 = {modality: [row["topsis_score"] for row in SCORES if row["modality"] == modality] for modality in MODALITIES}
CS1_UNITS = {modality: [row["variant_id"] for row in SCORES if row["modality"] == modality] for modality in MODALITIES}

with open(REPLICATION / "case_study_4" / "data" / "GSE271517_sample_assignment.csv", newline="", encoding="utf-8") as handle:
    SHEET = list(csv.DictReader(handle))
TISSUES = ("Primary_tumor", "Metastasis")
_drawn = random.Random(20261214)
CS4 = {tissue: [round(_drawn.gauss(10, 2), 3) for row in SHEET if row["tumor_type"] == tissue] for tissue in TISSUES}
CS4_UNITS = {tissue: [row["patient_id"] for row in SHEET if row["tumor_type"] == tissue] for tissue in TISSUES}
CS4_COUNTS = [[_drawn.randrange(0, 400) for _ in SHEET] for _ in range(5)]       # raw counts of five genes in the 91 samples


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class Asked(SimpleTestCase):

    def ask(self, url, **body):
        answer = self.client.post(url, data=json.dumps(body), content_type="application/json")
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        return answer.json()

    def check(self, test, data, units, **more):
        return self.ask(CHECK, test_type=test, data=data, unit_ids=units, alpha=0.05, outcome_type="continuous", **more)

    def engine(self, test, data, units, **more):
        return self.ask(ENGINE, test=test, data=data, unit_ids=units, alpha=0.05, outcome_type="continuous", **more)


class TheShapeOfCaseStudy1(Asked):
    """Ten variants, each under all four modalities."""

    # the test that was run, the procedure it is, and the blocked test of the same kind
    STOPPED = (("anova", "welch_anova", "repeated_measures_anova"),
               ("one_way_anova", "one_way_anova", "repeated_measures_anova"),
               ("kruskal_wallis", "kruskal_wallis", "friedman"))

    def test_forty_scores_of_ten_variants_under_four_modalities(self):
        self.assertEqual(len(SCORES), 40)
        self.assertEqual({modality: len(scores) for modality, scores in CS1.items()},
                         {"ABE": 10, "PE": 10, "HDR_SSODN": 10, "HDR_CSSDNA": 10})
        self.assertEqual(len({tuple(sorted(units)) for units in CS1_UNITS.values()}), 1)
        self.assertEqual(len(set(CS1_UNITS["ABE"])), 10)

    def test_the_check_stops_the_test_and_names_the_blocked_test_of_the_same_kind(self):
        for requested, procedure, named in self.STOPPED:
            with self.subTest(requested=requested):
                answer = self.check(requested, CS1, CS1_UNITS)
                self.assertEqual((answer["status"], answer["can_proceed"]), ("blocked", False))
                self.assertEqual(answer["alternative_tests"], [named])
                self.assertEqual((answer["selected"], answer["rerouted"]), (None, False))
                message = answer["guardian_status"]["message"]
                self.assertTrue(message.startswith(procedures.REGISTRY[procedure].label + " does not run: "), message)
                self.assertIn("40 observations come from 10 units; 10 units contribute more than one (maximum 4); "
                              "10 appear in more than one group. Every unit appears exactly once in each group.", message)
                self.assertIn("If the same units were measured in every group, request the ", message)
                self.assertIn(procedures.REGISTRY[named].label.split(" (")[0].split(" ", 1)[1], message)

    def test_a_comparison_of_means_names_one_and_a_rank_test_names_one(self):
        for _, procedure, named in self.STOPPED:
            self.assertEqual(procedures.REGISTRY[procedure].compares, procedures.REGISTRY[named].compares)

    def test_the_engine_runs_nothing_and_names_the_same_test(self):
        for requested, procedure, named in self.STOPPED:
            with self.subTest(requested=requested):
                answer = self.engine(requested, CS1, CS1_UNITS)
                self.assertIsNone(answer["result"])
                self.assertEqual(answer["final_test"], procedure)
                self.assertEqual(answer["n_cascades"], 0)
                report = answer["guardian_report"]
                self.assertEqual((report["status"], report["can_proceed"]), ("blocked", False))
                self.assertEqual(report["alternative_tests"], [named])

    def test_without_the_variants_the_same_requests_are_not_stopped(self):
        for requested, _, _ in self.STOPPED:
            with self.subTest(requested=requested):
                answer = self.ask(CHECK, test_type=requested, data=CS1, alpha=0.05, outcome_type="continuous")
                self.assertIn(answer["status"], ("unverified", "caveats"))
                self.assertTrue(answer["can_proceed"])
                self.assertEqual(answer["alternative_tests"], [name for name in answer["alternative_tests"]
                                                                if name not in ("repeated_measures_anova", "friedman")])
                self.assertIn("Not assessed: Independence was not assessed: no subject or sample identifier was supplied "
                              "and the rows were not declared independent.", answer["notes"])

    def test_the_friedman_test_that_is_named_runs_when_it_is_requested(self):
        # Every variant ranks the four modalities in the same order, so the rank sums are 10, 20,
        # 30 and 40: 12 / (10 * 4 * 5) * (100 + 400 + 900 + 1600) - 3 * 10 * 5 = 30, on 3 degrees
        # of freedom. The upper tail of chi-square with 3 degrees of freedom has a closed form:
        # erfc(sqrt(x / 2)) + sqrt(2 x / pi) * exp(-x / 2).
        order = {tuple(sorted(MODALITIES, key=lambda modality: CS1[modality][unit])) for unit in range(10)}
        self.assertEqual(len(order), 1)

        answer = self.engine("friedman", CS1, CS1_UNITS)
        self.assertEqual(answer["final_test"], "friedman")
        self.assertNotEqual(answer["guardian_report"]["status"], "blocked")
        self.assertAlmostEqual(float(answer["result"]["statistic"]), 30.0, places=9)
        by_hand = math.erfc(math.sqrt(15.0)) + math.sqrt(60.0 / math.pi) * math.exp(-15.0)
        self.assertTrue(1.38e-06 < by_hand < 1.381e-06)
        self.assertTrue(math.isclose(float(answer["result"]["p_value"]), by_hand, rel_tol=1e-9), answer["result"]["p_value"])

    def test_the_repeated_measures_anova_that_is_named_runs_when_it_is_requested(self):
        answer = self.engine("repeated_measures_anova", CS1, CS1_UNITS)
        self.assertEqual(answer["final_test"], "repeated_measures_anova")
        self.assertNotEqual(answer["guardian_report"]["status"], "blocked")
        self.assertLess(float(answer["result"]["p_value"]), 1e-6)


class TheShapeOfCaseStudy4(Asked):
    """91 samples of 55 patients; ten patients in both tissues, seventeen with more than one sample."""

    WHY = ("91 observations come from 55 units; 17 units contribute more than one (maximum 9); 10 appear in more than one "
           "group. Observations are not independent. Use a model with the unit as a random or blocking factor; some units "
           "appear in more than one group, so per-unit averaging does not remove the dependence.")

    def test_the_sample_sheet_has_the_design_the_paper_reports(self):
        tissues = collections.defaultdict(list)
        for row in SHEET:
            tissues[row["patient_id"]].append(row["tumor_type"])
        both = [patient for patient, given in tissues.items() if len(set(given)) == 2]
        self.assertEqual((len(SHEET), len(tissues)), (91, 55))
        self.assertEqual({tissue: len(values) for tissue, values in CS4.items()}, {"Primary_tumor": 55, "Metastasis": 36})
        self.assertEqual((len(both), sum(len(tissues[patient]) for patient in both)), (10, 35))
        self.assertEqual(sum(set(given) == {"Primary_tumor"} for given in tissues.values()), 39)
        self.assertEqual(sum(set(given) == {"Metastasis"} for given in tissues.values()), 6)
        self.assertEqual(sum(len(given) > 1 for given in tissues.values()), 17)
        self.assertEqual(max(len(given) for given in tissues.values()), 9)

    def test_the_check_stops_a_test_for_two_independent_groups_and_names_no_test(self):
        for requested, procedure in (("t_test", "welch_t"), ("student_t", "independent_t"), ("mann_whitney", "mann_whitney_u")):
            with self.subTest(requested=requested):
                answer = self.check(requested, CS4, CS4_UNITS)
                self.assertEqual((answer["status"], answer["can_proceed"]), ("blocked", False))
                self.assertEqual(answer["alternative_tests"], [])
                self.assertEqual(answer["guardian_status"]["message"], f"{procedures.REGISTRY[procedure].label} does not run: {self.WHY}")

    def test_the_engine_runs_nothing(self):
        for requested, procedure in (("t_test", "welch_t"), ("mann_whitney", "mann_whitney_u")):
            with self.subTest(requested=requested):
                answer = self.engine(requested, CS4, CS4_UNITS)
                self.assertIsNone(answer["result"])
                self.assertEqual(answer["final_test"], procedure)
                report = answer["guardian_report"]
                self.assertEqual((report["status"], report["can_proceed"], report["alternative_tests"]), ("blocked", False, []))

    def count_models(self, **declared):
        """The route of the genomics page: a table of raw counts for the 91 samples of the sheet, and what the request declares."""
        body = dict(gene_names=[f"gene{number}" for number in range(1, 6)], sample_names=[row["gsm"] for row in SHEET], counts=CS4_COUNTS,
                    conditions=[row["tumor_type"] for row in SHEET], contrast={"level": "Metastasis", "against": "Primary_tumor"}, **declared)
        answer = self.client.post(COUNT_MODELS, data=json.dumps(body), content_type="application/json")
        design_check = answer.json()["guardian"]["design_check"]
        self.assertEqual(design_check["status"], "design checked by Guardian")
        return answer.status_code, answer.json(), [(check["check"], check["outcome"]) for check in design_check["checks"]]

    def test_the_route_of_the_genomics_page_fits_no_model_when_nothing_is_declared(self):
        status, answer, checks = self.count_models()
        self.assertEqual((status, answer["status"], answer["stopped_by"]), (422, "stopped", "unit_of_analysis"))
        self.assertEqual(checks, [("raw_counts", "passed"), ("replicates", "passed"), ("unit_of_analysis", "failed"),
                                  ("design", "not_reached"), ("estimable", "not_reached")])
        self.assertEqual((answer["design"], answer["results"], answer["script_name"]), (None, None, None))
        self.assertIn('"subjects"', answer["how_to_declare"])
        self.assertIn('"declared_independent": true', answer["how_to_declare"])

    def test_the_route_of_the_genomics_page_offers_the_two_designs_that_hold_the_patient_when_the_patients_are_given(self):
        status, answer, checks = self.count_models(subjects=[row["patient_id"] for row in SHEET])
        self.assertEqual((status, answer["status"], answer["stopped_by"]), (422, "stopped", "design"))
        self.assertEqual(checks, [("raw_counts", "passed"), ("replicates", "passed"), ("unit_of_analysis", "passed"),
                                  ("design", "failed"), ("estimable", "not_reached")])
        self.assertIsNone(answer["design"]["design"])
        self.assertEqual([(offer["design"], offer["samples"], offer["subjects"]) for offer in answer["design"]["offered"]],
                         [("random_block", 91, 55), ("paired", 35, 10)])
        self.assertEqual((answer["results"], answer["script_name"]), (None, None))
        # named in the request, each of the two passes the design check
        for design, samples, subjects in (("random_block", 91, 55), ("paired", 35, 10)):
            status, answer, checks = self.count_models(subjects=[row["patient_id"] for row in SHEET], design=design)
            self.assertEqual((status, answer["stopped_by"], {outcome for _check, outcome in checks}), (200, None, {"passed"}), design)
            self.assertEqual((answer["design"]["design"], answer["design"]["samples"], answer["design"]["subjects"]), (design, samples, subjects))

    def test_the_route_of_the_genomics_page_takes_the_independent_design_only_for_samples_declared_to_be_of_different_patients(self):
        status, answer, checks = self.count_models(declared_independent=True)
        self.assertEqual((status, answer["stopped_by"], {outcome for _check, outcome in checks}), (200, None, {"passed"}))
        self.assertEqual((answer["design"]["design"], answer["design"]["samples"], answer["design"]["subjects"]), ("independent", 91, 91))
        # the count model itself is not assessed, and no answer reads "clear"
        self.assertEqual((answer["guardian"]["count_model"]["assessed"], answer["guardian"]["count_model"]["status"]),
                         (False, "not assessed by Guardian"))
        self.assertNotIn("clear", json.dumps(answer["guardian"]).lower())
