"""The answer of the Analyzer holds no grade and no assessment of a manuscript, and no rate where nothing was checked.

The written report of the Analyzer gave no verdict any more, and its answer still did: a letter in the field sqs_grade, one of
"pass", "minor_issues", "major_issues" and "critical" in the field overall_assessment (stored as "minor_issues" where the
answer gave none), finding titles such as "Poor ... score", and a consistency rate of 0 where no claim had been
computed again, which the page printed as 0%. The Verifier's page called a share of the p-values in the text its
"extraction recall". The page of the Analyzer took four forms of a manuscript up to 50 MB, and the server takes seven
up to 25 MB.

Since version 1.3.0 the two fields stay in the answer and hold null, in the route, the webhook and the batch; the
receipt holds the counts of the findings and no grade; a finding's title gives its points; the rate is null where no
claim was computed again; and the pages say what the server takes.
"""
import io
import json
import re
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from api.v1 import _upload_utils
from core.manuscript.consistency_validator import ConsistencyValidator
from core.manuscript.manuscript_guardian import ManuscriptGuardian
from core.models import ManuscriptSubmission
from core.services import receipt_service
from core.sqs_scoring import SQSReportGenerator, SQSScorer

ROOT = Path(settings.BASE_DIR).parent
SRC = ROOT / "frontend" / "src"
TEXT = ("Methods. Two groups of twenty mice were compared with a t-test. Results. The treated group weighed more than the "
        "control group, t(38) = 2.41, p = 0.021. A second comparison gave t(38) = 0.52, p = 0.004. ")
#: A text that reports statistics of which none can be computed again: a p-value without its statistic.
NOTHING_TO_COMPUTE = ("Methods. The groups were compared. Results. The groups differed (p = 0.03). Survival was longer in the "
                      "treated group (p < 0.001). ")
JUDGING = (r"\bPoor\b", r"\bStrong\b", r"\bExcellent\b", r"\bWeak\b", r"\bGood\b")
TICK = chr(96)


def read(path):
    return path.read_text(encoding="utf-8")


class TheAnswerOfTheAnalyzerTest(SimpleTestCase):
    def test_the_two_fields_stay_and_hold_null(self):
        body = ManuscriptGuardian().review_text(TEXT * 3).to_dict()
        self.assertIn("sqs_grade", body)
        self.assertIn("overall_assessment", body)
        self.assertIsNone(body["sqs_grade"])
        self.assertIsNone(body["overall_assessment"])
        # the score itself stays, under its name and with its sentence
        self.assertIsInstance(body["sqs_score"], float)
        self.assertEqual(json.loads(json.dumps(body))["overall_assessment"], None)

    def test_the_answer_of_the_reporting_checklist_holds_no_grade_and_its_reports_print_none(self):
        report = SQSScorer().analyze(TEXT * 3, title="A title")
        self.assertIn("grade", report.to_dict())
        self.assertIsNone(report.to_dict()["grade"])
        for written in (SQSReportGenerator.generate_text_report(report), SQSReportGenerator.generate_html_report(report),
                        SQSReportGenerator.generate_journal_summary(report)):
            self.assertNotRegex(written, r"Grade")
            self.assertNotRegex(written, r'score-circle">[A-F]<')

    def test_a_rate_where_claims_were_computed_again(self):
        report = ManuscriptGuardian().review_text(TEXT * 3)
        self.assertGreater(report.consistency_summary.total_checked, 0)
        self.assertIsInstance(report.to_dict()["consistency_rate"], float)
        self.assertIn("Consistency Rate: ", report.generate_editor_summary())
        self.assertNotIn("No claim could be computed again.", report.generate_editor_summary())

    def test_no_rate_where_no_claim_was_computed_again(self):
        report = ManuscriptGuardian().review_text(NOTHING_TO_COMPUTE * 3)
        self.assertGreater(report.claims_found, 0)
        self.assertEqual(report.consistency_summary.total_checked, 0)
        self.assertIsNone(report.to_dict()["consistency_rate"])
        self.assertIsNone(report.consistency_summary.overall_consistency_rate)
        summary = report.generate_editor_summary()
        self.assertIn("Consistency Rate: none. No claim could be computed again.", summary)
        self.assertNotIn("0.0%", summary)

    def test_the_validator_gives_no_rate_for_no_claim(self):
        self.assertIsNone(ConsistencyValidator().validate([]).overall_consistency_rate)

    def test_the_title_of_a_finding_gives_its_points_and_no_adjective(self):
        report = ManuscriptGuardian().review_text(TEXT * 3)
        of_the_checklist = [finding for finding in report.findings + report.positive_findings if finding.category == "sqs"]
        self.assertTrue(of_the_checklist)
        for finding in of_the_checklist:
            self.assertRegex(finding.title, r"^.+: [0-9.]+ of [0-9.]+ points \(\d+%\)$")
            for word in JUDGING:
                self.assertNotRegex(finding.title, word)
                self.assertNotRegex(finding.description, word)
        # the example that the release notes give is one of them
        notes = read(ROOT / "docs/RELEASE_NOTES_v1.3.0.md")
        self.assertIn('"Guideline Compliance: 3 of 15 points (20%)". It read "Poor Guideline Compliance score (20%)".', notes)
        self.assertIn("Guideline Compliance: 3 of 15 points (20%)", [finding.title for finding in of_the_checklist])


@override_settings(ALLOWED_HOSTS=["*"], SECURE_SSL_REDIRECT=False)
class TheRoutesTest(TestCase):
    def upload(self, text=TEXT * 3, name="paper.txt"):
        handle = io.BytesIO(text.encode("utf-8"))
        handle.name = name
        return handle

    def test_the_route_of_the_analyzer_answers_null_for_both_fields(self):
        answer = APIClient().post("/api/v1/manuscript/analyze/", {"file": self.upload()}, format="multipart")
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        body = answer.json()
        report = body.get("report", body)
        self.assertIn("overall_assessment", report)
        self.assertIsNone(report["overall_assessment"])
        self.assertIsNone(report["sqs_grade"])

    def test_a_stored_submission_is_answered_without_its_grade(self):
        submission = ManuscriptSubmission.objects.create(file_name="paper.tex", file_type="tex", status="completed", file_hash="b" * 64,
                                                         sqs_score=80, sqs_grade="B", claims_found=3)
        token = submission.set_report_token()
        submission.save()
        answer = APIClient().get(f"/api/v1/manuscript/report/{submission.id}/?token={token}")
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        self.assertIn("sqs_grade", answer.json())
        self.assertIsNone(answer.json()["sqs_grade"])

    def test_the_receipt_holds_the_counts_of_the_findings_and_no_grade(self):
        from core.crypto import receipt_signing
        receipt_signing.reset_cache()
        submission = ManuscriptSubmission.objects.create(file_name="paper.tex", file_type="tex", status="completed", file_hash="c" * 64,
                                                         sqs_score=80, sqs_grade="B", claims_found=3, claims_consistent=2, claims_inconsistent=1)
        receipt, _token = receipt_service.issue_manuscript_receipt(submission, title="A title")
        held = receipt.receipt_json["verdict"]
        self.assertEqual(held["sqs_grade"], "")
        self.assertEqual((held["claims_found"], held["claims_consistent"], held["claims_inconsistent"]), (3, 2, 1))
        self.assertNotIn("overall_assessment", json.dumps(receipt.receipt_json))
        self.assertTrue(receipt_service.verify_receipt(receipt.receipt_id)["valid"])

    def test_the_body_of_the_webhook_holds_null_for_the_assessment(self):
        from core.services.webhook_service import WebhookDeliveryService
        submission = SimpleNamespace(id="s", manuscript_id="", title="A title", claims_found=3, consistency_rate=None, decision_errors=0, gross_errors=0)
        report = SimpleNamespace(id="r", report_type="editor", overall_assessment="", sqs_score=None, findings=[])
        body = WebhookDeliveryService.build_payload(submission, report)
        self.assertIn("overall_assessment", body)
        self.assertIsNone(body["overall_assessment"])
        self.assertIsNone(body["consistency_rate"])


class ThePagesTest(SimpleTestCase):
    def setUp(self):
        self.taken = read(SRC / "components/manuscript/whatIsTaken.js")
        self.analyzer = read(SRC / "components/manuscript/ManuscriptAnalyzer.jsx")

    def test_the_forms_of_the_client_are_those_that_the_server_takes(self):
        forms = re.search(r"MANUSCRIPT_FORMS = \[([^\]]+)\]", self.taken).group(1)
        self.assertEqual(re.findall(r"'(\.[a-z]+)'", forms), list(_upload_utils.MANUSCRIPT_EXT))
        self.assertIn("const ACCEPTED_EXTENSIONS = MANUSCRIPT_FORMS;", self.analyzer)
        self.assertIn("accept={MANUSCRIPT_FORMS.join(',')}", self.analyzer)
        bundle = read(SRC / "components/manuscript/BundleVerifier.jsx")
        listed = re.search(r"const MANUSCRIPT_EXT = \[([^\]]+)\]", bundle).group(1)
        self.assertEqual(re.findall(r"'(\.[a-z]+)'", listed), list(_upload_utils.MANUSCRIPT_EXT))

    def test_the_size_of_the_client_is_the_setting_of_the_server_and_the_document_says_both(self):
        megabytes = int(re.search(r"MAX_MANUSCRIPT_MB = (\d+);", self.taken).group(1))
        self.assertEqual(megabytes, 25)
        self.assertRegex(read(ROOT / "backend/stickforstats/settings.py"), r'MAX_FILE_UPLOAD_MB = int\(os\.environ\.get\("MAX_FILE_UPLOAD_MB", "25"\)\)')
        self.assertEqual(_upload_utils.max_upload_bytes(), settings.MAX_FILE_UPLOAD_BYTES)
        self.assertIn("const MAX_FILE_SIZE = MAX_MANUSCRIPT_BYTES;", self.analyzer)
        self.assertIn("Maximum file size: {MAX_MANUSCRIPT_MB} MB", self.analyzer)
        self.assertNotIn("50 MB", self.analyzer)
        row = next(line for line in read(ROOT / "docs/WHAT_THE_APPLICATION_IMPORTS.md").splitlines() if line.startswith("| A manuscript for the manuscript checker"))
        self.assertIn("| 25 MB |", row)
        for form in _upload_utils.MANUSCRIPT_EXT:
            self.assertIn(TICK + form + TICK, row)

    def test_the_message_of_the_server_names_every_form_that_it_takes(self):
        for view in ("manuscript_views.py", "verify_views.py"):
            source = read(ROOT / "backend/api/v1" / view)
            self.assertIn("ACCEPTED_FORMS", source, view)
            self.assertNotIn("Accepted: .pdf, .tex, .docx, .txt", source, view)
        self.assertEqual(_upload_utils.ACCEPTED_FORMS, ", ".join(_upload_utils.MANUSCRIPT_EXT))

    def test_both_pages_carry_the_sentence_of_the_article(self):
        sentence = ("Neither of the two tools for manuscripts has been evaluated on independent manuscripts, and their output is not to be "
                    "read as a verification of a manuscript.")
        self.assertIn(sentence, re.sub(r"<!--.*?-->", "", read(ROOT / "paper/bmc_bioinformatics/manuscript.md")))
        in_the_client = re.search(r"export const NOT_EVALUATED = ([^;]+);", self.taken).group(1)
        self.assertEqual("".join(re.findall(r"'([^']*)'", in_the_client)), sentence)
        self.assertIn('data-testid="not-evaluated">\n          {NOT_EVALUATED}', self.analyzer)
        self.assertIn("{NOT_EVALUATED}", read(SRC / "pages/ManuscriptVerifierPage.jsx"))

    def test_the_headings_say_what_each_tool_does(self):
        self.assertIn("Analyzer: checks of the statistics that a manuscript reports", self.analyzer)
        self.assertIn("Analyzer: checks of the statistics that a manuscript reports", read(SRC / "pages/ManuscriptReviewPage.jsx"))
        self.assertIn("Verifier: reported test statistics computed again from uploaded data", read(SRC / "pages/ManuscriptVerifierPage.jsx"))
        for source in (self.analyzer, read(SRC / "pages/ManuscriptReviewPage.jsx"), read(SRC / "pages/ManuscriptVerifierPage.jsx")):
            for gone in ("methodological rigor", "quality review", "Validates reported statistics", "scores reporting quality"):
                self.assertNotIn(gone, source, gone)

    def test_the_page_of_the_analyzer_says_that_no_claim_could_be_computed_again(self):
        self.assertIn("const hasRate = typeof report?.consistency_rate === 'number';", self.analyzer)
        self.assertIn("No claim could be computed again.", self.analyzer)
        self.assertNotIn("report?.consistency_rate ?? 0", self.analyzer)
        self.assertIn("'none: no claim could be computed again'", read(SRC / "components/manuscript/ReviewerReport.jsx"))

    def test_the_page_of_the_verifier_claims_no_recall(self):
        report = read(SRC / "components/manuscript/VerificationReport.jsx")
        self.assertNotRegex(report, r"(?i)recall")
        self.assertIn("The Verifier read {total} {total === 1 ? 'claim' : 'claims'} in the text. It cannot know how many it missed.", report)
        for gone in ("audits their assumptions", "Per-claim verdicts", "Filter by verdict", "Verdict distribution"):
            self.assertNotIn(gone, report, gone)
