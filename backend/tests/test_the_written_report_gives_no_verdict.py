"""The Analyzer's written report says what the checks found, and gives no verdict on the manuscript.

It said "Pass — statistical quality meets reviewer expectations" over a manuscript in which its rules had matched
nothing above the minor level, beside a score that is said not to measure the quality of the statistics. The other
three headlines told an editor what to do ("revisions recommended", "substantial revision needed", "do not accept
without reanalysis"), and a letter grade stood beside the score. The report now counts the findings by the severity
that each rule gives its finding. The answer of the API keeps its fields `overall_assessment` and `sqs_grade`; since
version 1.3.0 both hold null (tests/test_the_analyzer_gives_no_grade_and_no_assessment.py).
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from core.manuscript.manuscript_guardian import ManuscriptGuardian
from core.sqs_rules import CHECKLIST_SCORE, CHECKLIST_SCORE_MEANS

SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"
REPORT = SRC / "components/manuscript/ReviewerReport.jsx"
ANALYZER = SRC / "components/manuscript/ManuscriptAnalyzer.jsx"
RECEIPT = SRC / "pages/ReceiptVerifyPage.jsx"
TEXT = ("Methods. Two groups of twenty mice were compared with a t-test. Results. The treated group weighed more than the "
        "control group, t(38) = 2.41, p = 0.021. A second comparison gave t(38) = 0.52, p = 0.004. ")
VERDICT_WORDS = (r"\bPass\b", r"(?i)statistical quality", r"(?i)reviewer expectations", r"(?i)meets .*expectations",
                 r"(?i)overall assessment", r"\bGrade\b", r"(?i)revisions? (recommended|needed)", r"(?i)do not accept",
                 r"(?i)\b(MAJOR|MINOR|BLOCKING) ISSUES\b")


def read(path):
    return path.read_text(encoding="utf-8")


class TheWrittenReportGivesNoVerdictTest(SimpleTestCase):
    def test_the_summary_for_an_editor(self):
        report = ManuscriptGuardian().review_text(TEXT * 3)
        summary = report.generate_editor_summary()
        self.assertTrue(summary.startswith("REPORT OF THE AUTOMATED CHECKS — "))
        for word in VERDICT_WORDS:
            self.assertNotRegex(summary, word)
        # the score stands under its name, with its sentence, and without a grade after it
        self.assertIn(f"{CHECKLIST_SCORE}: {report.sqs_score:.1f}/100\n", summary)
        self.assertIn(f"  {CHECKLIST_SCORE_MEANS}\n", summary)
        self.assertTrue(summary.endswith("The findings are no verdict on the manuscript."))
        # the two fields of the answer are still there, and hold null since version 1.3.0
        body = report.to_dict()
        self.assertIsNone(body["overall_assessment"])
        self.assertIsNone(body["sqs_grade"])
        for word in ("PASS", "MINOR_ISSUES", "MAJOR_ISSUES", "CRITICAL"):
            self.assertNotIn(word, summary.replace("FINDINGS OF SEVERITY MAJOR", ""))

    def test_the_summary_names_a_finding_by_the_severity_of_its_rule(self):
        report = ManuscriptGuardian().review_text(TEXT * 3)
        summary = report.generate_editor_summary()
        major = [finding for finding in report.findings if finding.severity == "major"]
        blocking = [finding for finding in report.findings if finding.severity == "blocking"]
        self.assertEqual("FINDINGS OF SEVERITY MAJOR:" in summary, bool(major))
        self.assertEqual("FINDINGS OF SEVERITY BLOCKING:" in summary, bool(blocking))
        self.assertEqual("No finding of severity blocking or major." in summary, not (major or blocking))
        for finding in major + blocking:
            self.assertIn(f"  - {finding.title}: {finding.description}", summary)

    def test_the_pages_print_no_assessment_and_no_grade(self):
        report, analyzer, receipt = read(REPORT), read(ANALYZER), read(RECEIPT)
        for source in (report, analyzer):
            # neither field of the answer is read by the two pages of the Analyzer
            self.assertNotIn("overall_assessment ", source.replace("`overall_assessment`", ""))
            self.assertNotIn("report?.overall_assessment", source)
            self.assertNotIn("report?.sqs_grade", source)
            for word in ("meets reviewer expectations", "statistical quality", "Overall Assessment", "do not accept",
                         "revisions recommended", "substantial revision needed", "getScoreGrade", 'label="Grade"', "Grade: "):
                self.assertNotIn(word, source, word)
        self.assertNotIn("sqs_grade", receipt)
        # what stands in their place
        self.assertIn("<WhatTheChecksFound report={report} />", report)
        self.assertIn("return `The checks reported ${findings.length} finding${findings.length === 1 ? '' : 's'}: ${counted}`;", report)
        self.assertIn("title: 'Findings of the Checks',", analyzer)
        self.assertEqual(len(re.findall(r"They are no verdict on the manuscript\.", report)), 1)
