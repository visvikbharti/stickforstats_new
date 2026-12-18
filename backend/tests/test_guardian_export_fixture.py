"""An export of a Guardian check holds the decision that the check returned for the same request.

The page shows what POST /api/guardian/check/ answered, and its export buttons send the body of that
check again to /api/guardian/export/json/ or /export/pdf/. The page test
(frontend/src/components/Guardian/__tests__/GuardianWarning.exportIsTheScreen.test.jsx) reads the answers
of both from one file. The first test here fails when the server answers otherwise than the file says;
the others compare the check, the JSON export and the PDF for each request of the file, ruleset included.
"""
import io
import json
import math
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, override_settings

FIXTURE = Path(settings.BASE_DIR).parent / "frontend/src/components/Guardian/__tests__/fixtures/guardianExport.json"
CHECK, EXPORT_JSON, EXPORT_PDF = "/api/guardian/check/", "/api/guardian/export/json/", "/api/guardian/export/pdf/"
# What an export holds of the decision, and the field of the check that it must equal.
SAME = ("status", "requested", "selected", "rerouted", "assumptions_satisfied", "critical_findings",
        "recommendations", "notes", "design", "information", "ruleset")


def _without_pictures(value):
    if isinstance(value, dict):
        return {k: ({} if k == "visual_evidence" else _without_pictures(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_pictures(v) for v in value]
    return value


def _differences(expected, found, where=""):
    """Where two answers differ. Numbers may differ in the last digits between machines; nothing else may."""
    if isinstance(expected, bool) or isinstance(found, bool) or expected is None or found is None:
        return [] if expected is found else [f"{where}: {expected!r} != {found!r}"]
    if isinstance(expected, (int, float)) and isinstance(found, (int, float)):
        same = math.isclose(expected, found, rel_tol=1e-6, abs_tol=1e-9)
        return [] if same else [f"{where}: {expected!r} != {found!r}"]
    if isinstance(expected, dict) and isinstance(found, dict):
        out = [f"{where}: keys {sorted(set(expected) ^ set(found))}"] if set(expected) != set(found) else []
        for key in sorted(set(expected) & set(found)):
            out += _differences(expected[key], found[key], f"{where}.{key}")
        return out
    if isinstance(expected, list) and isinstance(found, list):
        out = [f"{where}: {len(expected)} items != {len(found)}"] if len(expected) != len(found) else []
        for i, (e, f) in enumerate(zip(expected, found)):
            out += _differences(e, f, f"{where}[{i}]")
        return out
    return [] if expected == found else [f"{where}: {expected!r} != {found!r}"]


def _pdf_text(content):
    from PyPDF2 import PdfReader

    return " ".join("".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages).split())


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheExportHoldsTheDecisionOfTheCheckTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]

    def _post(self, url, body):
        return Client().post(url, json.dumps(body), content_type="application/json")

    def test_the_file_is_what_the_server_answers(self):
        self.assertEqual(len(self.cases), 6)
        for case in self.cases:
            with self.subTest(case=case["label"]):
                check = _without_pictures(self._post(CHECK, case["request"]).json())
                self.assertEqual(_differences(case["check"], check, "check"), [])
                export = _without_pictures(self._post(EXPORT_JSON, case["request"]).json())
                expected = json.loads(json.dumps(case["export"]))
                for answer in (export, expected):
                    for volatile in ("report_id", "generated_at"):
                        self.assertTrue(answer["report_metadata"].pop(volatile))
                self.assertEqual(_differences(expected, export, "export"), [])

    def test_the_kinds_of_decision_in_the_file(self):
        kinds = {(c["check"]["status"], c["check"]["requested"], c["check"]["selected"]) for c in self.cases}
        self.assertEqual(kinds, {
            ("clear", "welch_t", "welch_t"), ("caveats", "independent_t", "independent_t"), ("blocked", "welch_t", None),
            ("clear", "chi_square_independence", "fisher_exact"), ("caveats", "paired_t", "paired_t"),
            ("unverified", "welch_t", "welch_t")})

    def test_the_json_export_holds_the_decision_of_the_check(self):
        for case in self.cases:
            with self.subTest(case=case["label"]):
                check = self._post(CHECK, case["request"]).json()
                export = self._post(EXPORT_JSON, case["request"]).json()
                for field in SAME:
                    self.assertEqual(export["decision"][field], check[field], field)
                self.assertRegex(export["decision"]["ruleset"], r"^[0-9a-f]{12}$")
                self.assertEqual(export["decision"]["summary"], check["guardian_status"]["message"])
                self.assertEqual(export["test_information"]["procedure"], check["procedure"])
                self.assertEqual(export["validation_results"]["can_proceed"], check["can_proceed"])
                self.assertEqual(export["not_evaluable"], check["not_evaluable"])
                self.assertEqual([(v["assumption"], v["severity"], v["message"]) for v in export["violations"]],
                                 [(v["assumption"], v["severity"], v["message"]) for v in check["violations"]])

    def test_the_pdf_prints_the_sentence_and_the_ruleset_of_the_check(self):
        for case in self.cases:
            with self.subTest(case=case["label"]):
                check = self._post(CHECK, case["request"]).json()
                pdf = self._post(EXPORT_PDF, case["request"])
                self.assertEqual((pdf.status_code, pdf["Content-Type"]), (200, "application/pdf"))
                text = _pdf_text(pdf.content)
                self.assertIn(" ".join(check["guardian_status"]["message"].split()), text)
                self.assertIn(f"Ruleset: {check['ruleset']}", text)
                self.assertEqual(text.count("Ruleset:"), 1)

    def test_an_analysis_outside_the_registry_has_no_report_to_export(self):
        a = [0.1 * i for i in range(12)]
        request = {"data": [a, [v * 1.5 + 0.3 for v in a], [v + 0.2 for v in a]], "test_type": "two_way_anova"}
        check = self._post(CHECK, request)
        as_json = self._post(EXPORT_JSON, request)
        as_pdf = self._post(EXPORT_PDF, request)
        self.assertEqual((check.status_code, as_json.status_code, as_pdf.status_code), (200, 200, 400))
        self.assertEqual(set(check.json()), {"test_type", "guardian"})
        self.assertEqual(as_json.json(), check.json())               # the export is what the check answered
        self.assertEqual(as_pdf["Content-Type"], "application/json")
        self.assertFalse(as_pdf.content.startswith(b"%PDF"))
        self.assertEqual(as_pdf.json()["guardian"], check.json()["guardian"])
        self.assertEqual(as_pdf.json()["error_type"], "NotAssessedByGuardian")
