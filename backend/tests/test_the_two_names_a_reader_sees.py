"""
Two names that a reader of a manuscript's report meets, each with one sentence on what it means.

"Statistic reproduced" stands in the place of "verified", and "Reporting checklist score (rule-based)" in
the place of "Statistical Quality Score (SQS)". The sentences are held here to the code that they speak
of, the client's texts to the server's, and the old words to being shown nowhere. The codes and the
fields of the API stay, and the new name stands beside each of them.
"""

import ast
import json
import re
from importlib import import_module
from pathlib import Path

import pandas as pd
from django.apps import apps
from django.test import Client, SimpleTestCase, TestCase, override_settings
from scipy import stats

from core.manuscript import verdict_decision
from core.manuscript.manuscript_guardian import ManuscriptGuardian
from core.manuscript.verdicts import STATISTIC_REPRODUCED, STATISTIC_REPRODUCED_MEANS, Verdict
from core.manuscript.verify_pipeline import CERTIFY_NOTE, verify_manuscript
from core.models import CertificationQuestion, ClaimVerdictRecord, Plugin
from core.sqs_rules import ALL_RULES, CATEGORIES, CHECKLIST_SCORE, CHECKLIST_SCORE_MEANS
from core.sqs_scoring import SQSReportGenerator, analyze_manuscript

REPO = Path(__file__).resolve().parents[2]
CLIENT = REPO / "frontend" / "src"
OLD_SCORE = re.compile(r"\bSQS\b|(?i:statistical quality score)")     # the addresses and the fields hold "sqs"
TEXT = ("Methods. Normality was assessed with the Shapiro-Wilk test. Results. The groups differed, t(38.2) = 2.41, "
        "p = 0.021, Cohen's d = 0.74, 95% CI [0.12, 1.36]. The data are available at https://zenodo.org.")


class WhatTheNamesMean(SimpleTestCase):
    LOW, HIGH = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8], [5.2, 5.6, 5.1, 5.9, 5.4, 4.7]

    def _claim(self, printed_p, times=1.0):
        statistic = f"{times * stats.ttest_ind(self.LOW, self.HIGH).statistic:.2f}"
        table = pd.DataFrame({"group": ["low"] * 6 + ["high"] * 6, "weight": self.LOW + self.HIGH})
        text = f"An independent-samples t-test showed that weight differed by group, t(10) = {statistic}, p = {printed_p}."
        profile = verify_manuscript(text, dataframe=table)
        self.assertEqual(profile.n_claims, 1, text)
        return profile.to_dict()["claims"][0]

    def test_reproduced_is_about_the_statistic_alone(self):
        right, wrong_p = self._claim("0.0001"), self._claim("0.9")
        for claim in (right, wrong_p):
            self.assertEqual((claim["verdict"], claim.get("verdict_name"), claim["match"]["statistic"]),
                             ("VERIFIED", "Statistic reproduced", True), claim)
            # "the p-value and the effect size are not compared"
            self.assertEqual((claim["match"]["p_value"], claim["match"]["effect_size"]), (None, None))
        other = self._claim("0.0001", times=0.5)
        self.assertEqual((other["verdict"], other["verdict_name"]), ("DISCREPANT", "Discrepant"))

    def test_within_its_rounding_or_2_per_cent(self):
        self.assertIn(f"within its rounding or {verdict_decision.DEFAULT_REL_TOL:.0%}", STATISTIC_REPRODUCED_MEANS)
        agrees = verdict_decision.statistic_matches
        self.assertEqual([agrees(2.1, 2.1499, "2.1"), agrees(100.0, 101.9, "100.00"), agrees(100.0, 102.1, "100.00")], [True, True, False])
        self.assertIn("does not say that the analysis was the right one", STATISTIC_REPRODUCED_MEANS)

    def test_the_score_counts_what_rules_find_in_words(self):
        self.assertEqual((len(ALL_RULES), len(CATEGORIES)), (45, 6))
        self.assertIn("what 45 rules in 6 categories find in the words of the text", CHECKLIST_SCORE_MEANS)
        self.assertIn("not a measure of the quality of the statistics", CHECKLIST_SCORE_MEANS)
        # words alone earn the points: a sentence that names the tests and reports nothing scores more than a silent text
        silent = analyze_manuscript("We compared the groups and found what we expected to find. " * 4).total_score
        words = analyze_manuscript("Shapiro-Wilk was not used, and no power analysis was carried out for this study. " * 4).total_score
        self.assertGreater(words, silent)

    def test_every_code_has_a_name_in_words(self):
        self.assertEqual({v.value: v.words for v in Verdict}, {
            "VERIFIED": STATISTIC_REPRODUCED, "DISCREPANT": "Discrepant", "ASSUMPTION_VIOLATED": "Assumption violated",
            "ASSUMPTION_UNREPORTED": "Assumption unreported", "INSUFFICIENT_DATA": "Insufficient data",
            "UNVERIFIABLE_EXTRACTION": "Unverifiable extraction", "INCONSISTENT_REPORTING": "Inconsistent reporting"})
        self.assertEqual(dict(ClaimVerdictRecord._meta.get_field("verdict").choices), {v.value: v.words for v in Verdict})
        page = (CLIENT / "components/manuscript/VerificationReport.jsx").read_text(encoding="utf-8")
        for verdict in Verdict:
            label = "label: STATISTIC_REPRODUCED," if verdict is Verdict.VERIFIED else f"label: '{verdict.words}',"
            self.assertRegex(page, rf"{verdict.value}: \{{\n    {re.escape(label)}")


class WhereTheyStand(SimpleTestCase):
    def test_the_client_shows_the_same_two_names_and_sentences(self):
        source = (CLIENT / "components/manuscript/names.js").read_text(encoding="utf-8")
        shown = dict(re.findall(r"export const (\w+) =\s*'([^']+)';", source))
        self.assertEqual(shown, {
            "STATISTIC_REPRODUCED": STATISTIC_REPRODUCED, "STATISTIC_REPRODUCED_MEANS": STATISTIC_REPRODUCED_MEANS,
            "CHECKLIST_SCORE": CHECKLIST_SCORE, "CHECKLIST_SCORE_MEANS": CHECKLIST_SCORE_MEANS})
        self.assertEqual((STATISTIC_REPRODUCED, CHECKLIST_SCORE), ("Statistic reproduced", "Reporting checklist score (rule-based)"))

    def test_every_report_that_holds_the_score_names_it_and_says_what_it_means(self):
        report = analyze_manuscript(TEXT)
        written = {
            "text": " ".join(SQSReportGenerator.generate_text_report(report).split()),
            "html": SQSReportGenerator.generate_html_report(report),
            "summary": SQSReportGenerator.generate_journal_summary(report),
        }
        for kind, said in written.items():
            self.assertIn(CHECKLIST_SCORE.lower(), said.lower(), kind)
            self.assertIn(CHECKLIST_SCORE_MEANS, said, kind)
            self.assertNotRegex(said, OLD_SCORE, kind)
        self.assertEqual([report.to_dict()[k] for k in ("score_name", "score_means")], [CHECKLIST_SCORE, CHECKLIST_SCORE_MEANS])

    def test_the_certify_note_says_what_reproduced_means(self):
        self.assertIn(f'"{STATISTIC_REPRODUCED}": {STATISTIC_REPRODUCED_MEANS[0].lower()}{STATISTIC_REPRODUCED_MEANS[1:]}', CERTIFY_NOTE)
        self.assertNotRegex(CERTIFY_NOTE, r"\bverified\b")

    def test_the_old_words_stand_in_no_file_of_the_client(self):
        files = [p for p in CLIENT.rglob("*.js*") if p.suffix in (".js", ".jsx") and "__tests__" not in p.parts and ".test." not in p.name]
        self.assertGreater(len(files), 400)
        self.assertEqual([p.relative_to(CLIENT).as_posix() for p in files if OLD_SCORE.search(p.read_text(encoding="utf-8"))], [])
        for p in files:
            if "manuscript" in p.parts or p.name.startswith("Manuscript"):
                self.assertNotRegex(p.read_text(encoding="utf-8"), r"""['">]\s*Verified\b|\b(not|been|were|was) (be )?verified\b""", p.name)

    def test_the_old_words_stand_in_no_text_that_the_server_sends(self):
        """Every string of the server that is neither a docstring nor a line of a log."""
        found = []
        for folder in ("api", "core", "stickforstats"):
            for path in (REPO / "backend" / folder).rglob("*.py"):
                if "tests" in path.parts or "migrations" in path.parts:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"))
                unread = set()
                for node in ast.walk(tree):
                    body = getattr(node, "body", None)
                    if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                        unread.add(id(body[0].value))
                    called = node.func if isinstance(node, ast.Call) else None
                    if (isinstance(called, ast.Attribute) and getattr(called.value, "id", "") == "logger") or getattr(called, "id", "") == "print":
                        unread.update(id(each) for each in ast.walk(node))
                found += [f"{path.name}: {node.value[:60]}" for node in ast.walk(tree)
                          if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in unread and OLD_SCORE.search(node.value)]
        self.assertEqual(found, [])

    def test_the_old_words_stand_in_no_current_document(self):
        documents = [REPO / "README.md", REPO / "CONTRIBUTING.md"] + [REPO / "docs" / name for name in (
            "API_DOCUMENTATION.md", "FEATURES_DOCUMENTATION.md", "INGESTION_ARCHITECTURE.md")] + sorted((REPO / "docs/user-guide").glob("*.md"))
        for path in documents:
            self.assertNotRegex(path.read_text(encoding="utf-8"), OLD_SCORE, path.name)
        for name in ("README.md", "docs/API_DOCUMENTATION.md", "docs/FEATURES_DOCUMENTATION.md"):
            text = (REPO / name).read_text(encoding="utf-8")
            self.assertIn(CHECKLIST_SCORE, text, name)
            self.assertIn(CHECKLIST_SCORE_MEANS, text, name)
        self.assertIn(f'named "{STATISTIC_REPRODUCED}". {STATISTIC_REPRODUCED_MEANS}',
                      " ".join((REPO / "docs/INGESTION_ARCHITECTURE.md").read_text(encoding="utf-8").split()))

    def test_the_documents_list_the_six_categories_of_the_code(self):
        for name in ("README.md", "docs/FEATURES_DOCUMENTATION.md"):
            text = (REPO / name).read_text(encoding="utf-8")
            for key, category in CATEGORIES.items():
                rules = sum(rule["category"] == key for rule in ALL_RULES)
                self.assertIn(f"| {category['name']} | {category['max_points']} | {rules} | {category['description']} |", text, name)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheAnswers(TestCase):
    def test_the_example_of_the_documentation_is_the_answer_of_the_server(self):
        text = (REPO / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        section = text[text.index(f"## 5. {CHECKLIST_SCORE}"):text.index("## 6. AI Advisor")]
        asked, answered = re.findall(r"```json\n(?:POST \S+\n)?(.*?)```", section, re.S)
        answer = Client().post("/api/v1/sqs/analyze-text/", json.loads(asked), content_type="application/json").json()
        shown = json.loads(answered)
        self.assertEqual({k: v for k, v in answer.items() if k in shown and k != "top_recommendations"},
                         {k: v for k, v in shown.items() if k != "top_recommendations"})
        self.assertEqual(answer["top_recommendations"][:2], shown["top_recommendations"])

    def test_the_report_of_a_manuscript_holds_the_name_beside_the_field(self):
        report = ManuscriptGuardian().review_text(TEXT * 3)
        body = report.to_dict()
        self.assertIsInstance(body["sqs_score"], float)
        self.assertEqual([body["sqs_score_name"], body["sqs_score_means"]], [CHECKLIST_SCORE, CHECKLIST_SCORE_MEANS])
        summary = report.generate_editor_summary()
        self.assertIn(f"{CHECKLIST_SCORE}: {body['sqs_score']:.1f}/100", summary)
        self.assertIn(CHECKLIST_SCORE_MEANS, summary)
        self.assertNotRegex(json.dumps(body["findings"]), OLD_SCORE)
        self.assertNotIn("category of statistical quality", json.dumps(body["findings"]))

    def test_the_api_schema_names_it(self):
        schema = Client().get("/api/v1/schema/").content.decode()
        self.assertIn(CHECKLIST_SCORE, schema)
        self.assertNotRegex(schema.replace("/sqs/", ""), OLD_SCORE)

    def test_the_question_of_the_exam_is_reworded_and_can_be_taken_back(self):
        migration = import_module("core.migrations.0019_the_names_a_reader_sees")
        self.assertFalse([q for q in CertificationQuestion.objects.all() if OLD_SCORE.search(f"{q.question_text} {q.explanation} {q.topic}")])
        row = CertificationQuestion.objects.get(question_text=migration.AFTER["question_text"])
        self.assertEqual(row.options[row.correct_index], "Whether statistical assumptions were tested and reported")
        self.assertIn('"' + CATEGORIES["assumptions"]["name"] + '"', row.question_text)
        migration.backwards(apps, None)
        self.assertEqual(CertificationQuestion.objects.filter(**migration.BEFORE).count(), 1)
        migration.forwards(apps, None)
        self.assertEqual(CertificationQuestion.objects.filter(**migration.AFTER).count(), 1)
        self.assertEqual(dict(Plugin.PLUGIN_TYPES)["sqs_rule_pack"], "Checklist Rule Pack")
