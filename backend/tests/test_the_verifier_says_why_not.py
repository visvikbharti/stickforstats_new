"""
The manuscript verifier says why it did not compute a result again, in four cases told apart.

No statistical claim in the text; a claim, and no uploaded data that could be matched to it; a claim of a
kind of analysis that the verifier does not support; a step of the processing that failed. Each comes with
one sentence on what the user can do. The four requests go through the endpoint that the page uses.
"""

import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient
from scipy import stats

from api.v1 import verify_views
from core.manuscript import test_resolver, why_not
from core.manuscript.claim_data_linker import link_claim_to_table
from core.manuscript.verdicts import ClaimVerdict, Verdict
from tests.saved_answers import differences

BUNDLE, SINGLE = "/api/v1/verify/bundle/", "/api/v1/verify/analyze/"
REPO = Path(__file__).resolve().parents[2]


def _table():
    """Two groups of forty, with a difference. The columns are `group` and `biomarker`."""
    rng = np.random.default_rng(7)
    first, second = rng.normal(58.0, 8.0, 40).round(3), rng.normal(50.0, 8.0, 40).round(3)
    frame = pd.DataFrame({"group": ["treatment"] * 40 + ["control"] * 40, "biomarker": np.concatenate([first, second])})
    return frame, stats.ttest_ind(first, second)


def _csv(frame):
    return SimpleUploadedFile("trial.csv", frame.to_csv(index=False).encode(), content_type="text/csv")


def _paper(text):
    return SimpleUploadedFile("paper.txt", text.encode(), content_type="text/plain")


FIXTURE = REPO / "frontend/src/components/manuscript/__tests__/fixtures/whyNotComputed.json"


def the_answers_of_the_page(client):
    """One answer of each kind, as the page gets it. The page's test reads them from its fixture."""
    frame, t = _table()
    claim = ("Results. An independent-samples t-test showed that the biomarker was higher in the treatment group than in the control group, "
             f"t(78) = {t.statistic:.2f}, p = {t.pvalue:.6f}.")
    sent = {
        "computed_again": [_paper(claim), _csv(frame)],
        "no_claim_found": [_paper("Results. The biomarker rose after trauma (p < 0.05, n = 3)."), _csv(frame)],
        "no_data_matched": [_paper(claim)],
        "analysis_not_supported": [_paper("Results. Recovery differed between the groups, chi-square(1) = 4.21, p = 0.040."), _csv(frame)],
        "processing_failed": [_paper(claim), _csv(frame.assign(biomarker=5.0))],
        "request_failed": [SimpleUploadedFile("paper.pdf", b"%PDF-1.4 not a pdf", content_type="application/pdf")],
    }
    answers = {}
    for name, files in sent.items():
        body = client.post(BUNDLE, {"files": files}, format="multipart").json()
        answers[name] = {key: value for key, value in body.items() if key not in ("run_id", "report_token", "report_url")}
    return answers


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheFourCases(TestCase):
    def setUp(self):
        self.client = APIClient()
        throttled = mock.patch.object(verify_views.APIView, "check_throttles", lambda *_: None)
        throttled.start()
        self.addCleanup(throttled.stop)
        self.frame, self.t = _table()
        self.claim = ("An independent-samples t-test showed that the biomarker was higher in the treatment group than in the control group, "
                      f"t(78) = {self.t.statistic:.2f}, p = {self.t.pvalue:.6f}.")

    def _sent(self, *files, status=200):
        response = self.client.post(BUNDLE, {"files": list(files)}, format="multipart")
        self.assertEqual(response.status_code, status, response.content[:400])
        return response.json()

    def _is(self, answer, case, claims):
        """The answer has this one case, with the two sentences of the module, for these claims."""
        message, what_to_do = why_not.CASES[case]
        self.assertEqual(answer["not_computed"], [{"case": case, "message": message, "what_to_do": what_to_do, "claims": claims}])
        for claim in answer.get("claims", []):
            self.assertEqual(claim["not_computed"], case)

    def test_a_claim_that_was_computed_again_has_no_case(self):
        answer = self._sent(_paper(f"Results. {self.claim}"), _csv(self.frame))
        self.assertEqual([(c["verdict"], c["not_computed"]) for c in answer["claims"]], [("VERIFIED", None)])
        self.assertEqual(answer["not_computed"], [])

    def test_1_no_statistical_claim_was_found_in_the_text(self):
        # p-values without a test statistic, and a table: what an article with its results in tables looks like
        answer = self._sent(_paper("Results. The biomarker rose after trauma (p < 0.05, n = 3). Values are given in Table 2."), _csv(self.frame))
        self.assertEqual((answer["n_claims"], answer["claims"]), (0, []))
        self._is(answer, "no_claim_found", [])
        self.assertIn("a p-value without one is not read as a claim", answer["not_computed"][0]["what_to_do"])

    def test_2_a_claim_was_found_and_no_uploaded_data_could_be_matched_to_it(self):
        paper = f"Results. {self.claim}"
        unrelated = pd.DataFrame({"site": ["a", "b", "c", "d"], "depth": [1.0, 2.0, 3.0, 4.0], "width": [4.0, 5.0, 6.0, 9.0]})
        smaller = self.frame.groupby("group").head(12)               # the claim was not computed from these rows
        for label, files in (("no table", []), ("another table", [_csv(unrelated)]), ("a part of the table", [_csv(smaller)])):
            with self.subTest(label):
                text = paper if label != "a part of the table" else paper.replace("An independent-samples t-test showed that the", "The")
                self._is(self._sent(_paper(text), *files), "no_data_matched", ["C001"])

    def test_of_a_workbook_only_the_first_sheet_is_read_and_the_second_case_says_so(self):
        paper = f"Results. {self.claim}"
        other = pd.DataFrame({"site": ["a", "b", "c", "d"], "depth": [1.0, 2.0, 3.0, 4.0], "width": [4.0, 5.0, 6.0, 9.0]})

        def workbook(first, second):
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                first.to_excel(writer, sheet_name="one", index=False)
                second.to_excel(writer, sheet_name="two", index=False)
            return SimpleUploadedFile("trial.xlsx", buffer.getvalue())

        # the table of the claim on the first sheet: the statistic is computed again
        answer = self._sent(_paper(paper), workbook(self.frame, other))
        self.assertEqual([(c["verdict"], c["not_computed"]) for c in answer["claims"]], [("VERIFIED", None)])
        # the same table on the second sheet is not read: the second case, and its sentence on workbooks
        answer = self._sent(_paper(paper), workbook(other, self.frame))
        self._is(answer, "no_data_matched", ["C001"])
        self.assertTrue(answer["not_computed"][0]["what_to_do"].endswith(" Of a workbook only the first sheet is read."))
        self.assertEqual(sum("workbook" in what_to_do for _message, what_to_do in why_not.CASES.values()), 1)

    def test_3_the_claim_is_of_a_kind_of_analysis_that_is_not_supported(self):
        sentences = {
            "a chi-square test": "Recovery differed between the groups, chi-square(1) = 4.21, p = 0.040.",
            "a regression coefficient": "The biomarker predicted survival, beta = 0.42, p = 0.013.",
            "an odds ratio": "The odds of recovery were higher, OR = 2.31, 95% CI [1.20, 4.45], p = 0.012.",
        }
        for label, sentence in sentences.items():
            for files in ([], [_csv(self.frame)]):                   # whatever is uploaded
                with self.subTest(label, uploaded=len(files)):
                    answer = self._sent(_paper(f"Results. {sentence}"), *files)
                    self.assertEqual(answer["n_claims"], 1, answer["claims"])
                    self._is(answer, "analysis_not_supported", ["C001"])

    def test_4_the_processing_failed(self):
        constant = self.frame.assign(biomarker=5.0)
        with self.subTest("the test cannot be computed on the data"):
            answer = self._sent(_paper(f"Results. {self.claim}"), _csv(constant))
            self._is(answer, "processing_failed", ["C001"])
            self.assertTrue(answer["claims"][0]["test_failed"])
            self.assertIn("constant", answer["claims"][0]["test_failure_reason"])
        with self.subTest("the engine refuses the data of the test"):
            answer = self._sent(_paper("Results. The biomarker differed between the levels of group (Mann-Whitney U = 640.5, p = 0.012)."), _csv(constant))
            self._is(answer, "processing_failed", ["C001"])
            self.assertTrue(answer["claims"][0]["test_failure_reason"].startswith("engine error: "), answer["claims"][0])
        with self.subTest("Guardian stops the test: the differences of the pairs do not vary"):
            before = self.frame["biomarker"][:40]
            pairs = pd.DataFrame({"visit": ["before"] * 40 + ["after"] * 40, "biomarker": [*before, *(before + 2.0)]})
            answer = self._sent(_paper("Results. The biomarker rose from the first visit to the second (paired t-test, t(39) = 4.10, p < 0.001)."), _csv(pairs))
            self._is(answer, "processing_failed", ["C001"])
            self.assertTrue(answer["claims"][0]["test_failure_reason"].startswith("test not run: "), answer["claims"][0])
        case = [{"case": "processing_failed", "message": "The processing failed.",
                 "what_to_do": why_not.CASES["processing_failed"][1], "claims": []}]
        with self.subTest("an error of the server"), mock.patch.object(verify_views, "run_verification", side_effect=RuntimeError("broken")):
            for url, body in ((BUNDLE, {"files": [_paper(self.claim)]}), (SINGLE, {"file": _paper(self.claim)})):
                response = self.client.post(url, body, format="multipart")
                self.assertEqual((response.status_code, response.json()),
                                 (500, {"error": "The verification stopped on an error of the server.", "not_computed": case}))
        with self.subTest("the files cannot be read"), mock.patch.object(verify_views, "ingest_bundle", side_effect=RuntimeError("broken")):
            answer = self._sent(_paper(self.claim), status=500)
            self.assertEqual(answer, {"error": "The uploaded files could not be read.", "not_computed": case})
        with self.subTest("no text in the file"):
            answer = self._sent(SimpleUploadedFile("paper.pdf", b"%PDF-1.4 not a pdf", content_type="application/pdf"), status=400)
            self.assertIn("No manuscript text could be extracted", answer["error"])
            self.assertEqual(answer["not_computed"], case)
            self.assertEqual(answer["ingestion"]["n_files"], 1)
        with self.subTest("a table that cannot be read"):
            broken = SimpleUploadedFile("trial.xlsx", b"not a workbook")
            response = self.client.post(SINGLE, {"file": _paper(self.claim), "data": broken}, format="multipart")
            self.assertEqual((response.status_code, response.json().get("not_computed")), (400, case))

    def test_several_cases_in_one_report_are_told_apart(self):
        text = f"Results. {self.claim} Recovery differed between the groups, chi-square(1) = 4.21, p = 0.040. The weight and the height were related, r(38) = 0.52, p < 0.001."
        answer = self._sent(_paper(text), _csv(self.frame))
        self.assertEqual([(c["claim_id"], c["not_computed"]) for c in answer["claims"]],
                         [("C001", None), ("C002", "analysis_not_supported"), ("C003", "no_data_matched")])
        self.assertEqual([(each["case"], each["claims"]) for each in answer["not_computed"]],
                         [("no_data_matched", ["C003"]), ("analysis_not_supported", ["C002"])])

    def test_the_fixture_of_the_page_holds_the_servers_answers(self):
        given, saved = the_answers_of_the_page(self.client), json.loads(FIXTURE.read_text(encoding="utf-8"))
        # One warning says what the machine has for reading a scanned PDF (poppler, tesseract). It is the last warning
        # of the file that could not be read, and it is held apart from the comparison.
        for answers in (given, saved):
            warnings = answers["request_failed"]["ingestion"]["files"][0]["warnings"]
            self.assertEqual(len(warnings), 5)
            self.assertTrue(warnings.pop().startswith(("Scanned-PDF OCR unavailable: ", "Scanned-PDF OCR failed during rasterisation: ")))
        # number by number: the last digits of a float differ between two processors
        self.assertEqual(differences(given, saved), [])

    def test_a_stored_report_keeps_it(self):
        answer = self._sent(_paper("Results. The biomarker rose (p < 0.05)."))
        kept = self.client.get(f"/api/v1/verify/report/{answer['run_id']}/", {"token": answer["report_token"]}).json()
        self.assertEqual(kept["not_computed"], answer["not_computed"])


class WhatItRestsOn(SimpleTestCase):
    def test_what_is_supported_is_what_the_linker_finds_data_for(self):
        """The list of the sentence, the list of the code, and the linker itself."""
        frame, _ = _table()
        frame = frame.assign(arm=np.resize(["a", "b", "c"], 80), height=np.arange(80.0))
        kinds = {("t_statistic", "independent t-test"): "independent_t", ("t_statistic", "welch t-test"): "welch_t",
                 ("t_statistic", "paired t-test"): "paired_t", ("t_statistic", "one-sample t-test"): "one_sample_t",
                 ("mann_whitney", ""): "mann_whitney_u", ("r_value", "pearson"): "pearson", ("r_value", "spearman"): "spearman",
                 ("r_value", "kendall"): "kendall", ("f_statistic", ""): "one_way_anova", ("kruskal_wallis", ""): "kruskal_wallis",
                 ("chi_square", ""): "chi_square_independence", ("beta", ""): None, ("odds_ratio", ""): None, ("z_statistic", ""): None}
        linked = set()
        for (claim_type, name), test in kinds.items():
            claim = SimpleNamespace(claim_type=claim_type, test_name=name, raw_text="")
            self.assertEqual(test_resolver.resolve_test(claim).intended_test, test)
            found = any(link_claim_to_table(claim, frame, context_text=sentence).status == "linked"
                        for sentence in ("the biomarker by group", "the biomarker by arm", "the biomarker and the height"))
            self.assertEqual(found, test_resolver.resolve_test(claim).supported, test)
            linked |= {test} if found else set()
        self.assertEqual(linked, set(test_resolver.COMPUTED_AGAIN))
        # the paired t-test is named by itself, as the guide names it in the table of the designs
        words = {"t-tests of two groups": {"independent_t", "welch_t"}, "the paired t-test": {"paired_t"},
                 "the Mann-Whitney test": {"mann_whitney_u"}, "one-way ANOVA": {"one_way_anova"},
                 "the Kruskal-Wallis test": {"kruskal_wallis"}, "Pearson's": {"pearson"}, "Spearman's": {"spearman"}, "Kendall's": {"kendall"}}
        said = why_not.CASES["analysis_not_supported"][1]
        self.assertEqual([each for each in words if each not in said], [])
        self.assertEqual(said.split("the verifier computes ")[1],       # these, and no other
                         "t-tests of two groups, the paired t-test, the Mann-Whitney test, one-way ANOVA, the Kruskal-Wallis test, and Pearson's, "
                         "Spearman's and Kendall's correlations.")
        guide = (REPO / "docs" / "VERIFIER_GUIDE.md").read_text(encoding="utf-8")
        self.assertIn(said, guide)
        self.assertIn("| Paired t-test | the same test |", guide)
        self.assertEqual(set().union(*words.values()), set(test_resolver.COMPUTED_AGAIN))

    def test_a_claim_that_could_not_be_read_is_the_fourth_case(self):
        self.assertEqual(ClaimVerdict.unverifiable_extraction("C001").not_computed, "processing_failed")
        self.assertEqual(ClaimVerdict.insufficient_data("C001").not_computed, "no_data_matched")
        self.assertIsNone(ClaimVerdict("C001", Verdict.VERIFIED).not_computed)

    def test_the_documentation_has_the_four_cases_word_for_word(self):
        text = (REPO / "docs" / "INGESTION_ARCHITECTURE.md").read_text(encoding="utf-8")
        self.assertEqual(len(why_not.CASES), 4)
        for case, (message, what_to_do) in why_not.CASES.items():
            self.assertIn(f"| `{case}` | {message} | {what_to_do} |", text)
            self.assertNotRegex(message + what_to_do, r"\bverified\b")
