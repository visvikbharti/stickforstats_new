"""A request that names an analysis outside the registry is answered "not assessed by Guardian".

Guardian has rules for the procedures of its registry and for nothing else. Until v1.3.0 the check
also accepted the names of other analyses (a mixed model, a Bayesian test, a MANOVA, a two-way ANOVA,
a propensity score, ...) and answered each with a list of checks borrowed from the tests on means, a
score and, where nothing was found, the sentence "No violation was found in the checks that ran."
None of those lists described the analysis.

For every such name the check now answers with the marker and nothing else: no list of checks, no
finding, no score, no verdict. The JSON export is that same answer, the PDF export has nothing to
print, and the list of requirements has no entry. The tests below go over every such name.
"""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.test import Client, SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from core.guardian import procedures, scope
from core.guardian.guardian_core import GuardianCore, NotAssessedByGuardian, UnknownTestTypeError
from core.guardian.service_integration import GuardianIntegratedService, GuardianServiceWrapper
from core.guardian.views import GuardianTestRequirementsView

CHECK, EXPORT_JSON, EXPORT_PDF = "/api/guardian/check/", "/api/guardian/export/json/", "/api/guardian/export/pdf/"
REQUIREMENTS, HEALTH, ENGINE = "/api/guardian/requirements/", "/api/guardian/health/", "/api/v1/autonomous/cascade/"

# The keys of the table of checks that v1.2.0 held and that are not procedures of the registry.
KEYS_OF_V120 = (
    "bayesian_anova", "bayesian_correlation", "bayesian_t_test", "cox_regression", "did", "difference_in_differences",
    "factor_analysis", "hlm", "iv", "lmm", "manova", "mediation", "mixed_model", "multilevel", "pca", "propensity_score",
    "psm", "survival",
)
# The two-way ANOVA under its four names. v1.2.0 answered them with the list of the one-way ANOVA.
TWO_WAY = ("factorial_anova", "two_way", "two_way_anova", "twoway_anova")
# The chi-square goodness-of-fit test, of one row of observed counts. v1.2.0 answered its name with the list of the
# chi-square test, and the name was an alias of the test of independence after that.
GOODNESS_OF_FIT = ("chi_square_goodness_of_fit",)
COUNTS = {"observed": [[18, 22], [20, 40]]}              # a table of counts, as the check asks for one
ONE_ROW = [18, 22, 20, 40]                               # what a goodness-of-fit test has

A = [4.1, 5.0, 5.6, 6.2, 6.9, 7.4, 5.2, 6.6, 4.8, 7.1, 5.9, 6.3]
B = [5.9, 6.4, 7.1, 7.7, 8.2, 9.0, 6.1, 8.4, 7.0, 8.8, 7.5, 6.8]
C = [3.9, 4.4, 5.1, 5.7, 6.2, 7.0, 4.1, 6.4, 5.0, 6.8, 5.5, 4.8]
# What the sentences of the older answers were made of.
GONE = ("No violation was found", "checks that ran", "Findings were reported", "confidence", "can_proceed", "violations",
        "assumptions_checked")


def names():
    return GuardianCore().names_not_assessed()


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class EveryNameOutsideTheRegistryTest(SimpleTestCase):
    def _post(self, url, body):
        return Client().post(url, json.dumps(body), content_type="application/json")

    def test_the_names(self):
        found = names()
        self.assertEqual(found, sorted(KEYS_OF_V120 + TWO_WAY + GOODNESS_OF_FIT))
        self.assertEqual((len(KEYS_OF_V120), len(TWO_WAY), len(GOODNESS_OF_FIT), len(found)), (18, 4, 1, 23))
        guardian = GuardianCore()
        self.assertEqual({guardian._canonical_test_type(name) for name in found}, set(procedures.UNREGISTERED))
        self.assertEqual({guardian._canonical_test_type(name) for name in TWO_WAY}, {"two_way_anova"})
        # no name is both
        self.assertEqual(set(found) & set(guardian.known_test_types()), set())
        self.assertEqual(set(procedures.UNREGISTERED) & set(procedures.REGISTRY), set())

    def test_the_check_answers_with_the_marker_and_nothing_else(self):
        procedure_answer = self._post(CHECK, {"data": [A, B], "test_type": "welch_t"}).json()
        fields_of_a_report = set(procedure_answer) - {"test_type"}
        self.assertGreaterEqual(len(fields_of_a_report), 20)
        self.assertNotIn("guardian", procedure_answer)
        guardian = GuardianCore()
        for name in names():
            with self.subTest(name=name):
                response = self._post(CHECK, {"data": [A, B, C], "test_type": name})
                self.assertEqual(response.status_code, 200, response.content[:300])
                body = response.json()
                self.assertEqual(set(body), {"test_type", "guardian"})
                self.assertEqual(body["test_type"], name)
                self.assertEqual(body["guardian"], scope.not_assessed(guardian._canonical_test_type(name))["guardian"])
                self.assertEqual((body["guardian"]["assessed"], body["guardian"]["status"]), (False, "not assessed by Guardian"))
                self.assertEqual(set(body) & fields_of_a_report, set())
                text = response.content.decode()
                for gone in GONE:
                    self.assertNotIn(gone, text)

    def test_the_marker_says_what_was_not_done_and_names_the_analysis(self):
        marker = self._post(CHECK, {"data": [A, B], "test_type": "Bayesian T-Test"}).json()["guardian"]
        # the four fields of the marker, and "passed": false for the Python client that is published
        self.assertEqual(set(marker), {"assessed", "status", "analysis", "message", "passed"})
        self.assertIs(marker["passed"], False)
        self.assertEqual(marker["analysis"], "bayesian_t_test")          # however the name was spelled
        self.assertEqual(marker["message"], "Guardian did not assess this analysis. It is not one of the procedures Guardian has "
                                            "rules for, so none of its assumptions was checked.")

    def test_the_name_decides_before_the_data_are_read(self):
        # Requests that a check of a procedure refuses or stops. Nothing in them is assessed here, so
        # nothing in them is a reason to refuse.
        for label, extra in (("no data", {}), ("an empty list", {"data": []}), ("one value a group", {"data": [[1.0], [2.0]]}),
                             ("groups that do not vary", {"data": [[5.0] * 8, [7.0] * 8]}),
                             ("text", {"data": [["a", "b", "c"], ["d", "e", "f"]]}),
                             ("a declaration that is not true or false", {"data": [A, B], "matched": "yes"}),
                             ("an alpha that is none", {"data": [A, B], "alpha": 7})):
            with self.subTest(request=label):
                response = self._post(CHECK, {"test_type": "manova", **extra})
                self.assertEqual(response.status_code, 200, response.content[:300])
                self.assertEqual(set(response.json()), {"test_type", "guardian"})
                # the same request under the name of a procedure is refused, stopped or not verified
                control = self._post(CHECK, {"test_type": "welch_t", **extra})
                self.assertTrue(control.status_code == 400 or control.json()["status"] in ("blocked", "unverified"), label)

    def test_no_check_runs(self):
        from unittest import mock

        from core.guardian import router

        with mock.patch.object(router, "route") as route, mock.patch.object(router, "make_context") as gate:
            for name in names():
                self.assertEqual(self._post(CHECK, {"data": [A, B, C], "test_type": name}).status_code, 200)
        route.assert_not_called()
        gate.assert_not_called()

    def test_the_json_export_is_the_answer_of_the_check_and_the_pdf_export_has_nothing_to_print(self):
        for name in names():
            with self.subTest(name=name):
                request = {"data": [A, B, C], "test_type": name}
                check = self._post(CHECK, request).json()
                as_json = self._post(EXPORT_JSON, request)
                self.assertEqual((as_json.status_code, as_json.json()), (200, check))
                as_pdf = self._post(EXPORT_PDF, request)
                self.assertEqual((as_pdf.status_code, as_pdf["Content-Type"]), (400, "application/json"))
                self.assertFalse(as_pdf.content.startswith(b"%PDF"))
                body = as_pdf.json()
                self.assertEqual(set(body), {"error", "error_type", "test_type", "guardian"})
                self.assertEqual((body["guardian"], body["error_type"]), (check["guardian"], "NotAssessedByGuardian"))
                self.assertEqual(body["error"], "Guardian did not assess this analysis, so there is no report to print.")

    def _requirements(self, name=None):
        """The requirements route as a signed-in visitor gets it (it answers 401 without a sign-in)."""
        cache.clear()                    # the view keeps its answers for an hour
        request = APIRequestFactory().get(f"{REQUIREMENTS}{name}/" if name else REQUIREMENTS)
        force_authenticate(request, user=SimpleNamespace(is_authenticated=True, pk=1))
        response = GuardianTestRequirementsView.as_view()(request, **({"test_type": name} if name else {}))
        response.render()
        return response.status_code, json.loads(response.content)

    def test_the_requirements_have_no_list_for_such_a_name(self):
        self.assertEqual(Client().get(REQUIREMENTS).status_code, 401)
        for name in names():
            with self.subTest(name=name):
                status, body = self._requirements(name)
                self.assertEqual(status, 200, body)
                self.assertEqual(set(body), {"test_type", "canonical_test_type", "guardian"})
                self.assertEqual(body["guardian"]["status"], "not assessed by Guardian")
                self.assertEqual(body["guardian"]["analysis"], body["canonical_test_type"])
        status, listing = self._requirements()
        self.assertEqual(status, 200)
        self.assertEqual(set(listing), {"available_tests", "requirements", "not_assessed_by_guardian"})
        self.assertEqual(listing["available_tests"], list(procedures.REGISTRY))
        self.assertEqual(set(listing["requirements"]), set(procedures.REGISTRY))
        self.assertEqual(listing["not_assessed_by_guardian"], names())
        # a procedure still gets its list
        status, welch = self._requirements("welch_t")
        self.assertEqual((status, welch["requirements"]), (200, procedures.requirements("welch_t")))
        self.assertNotIn("guardian", welch)
        # and a name that nothing recognises is not found
        self.assertEqual(self._requirements("variance_test")[0], 404)

    def test_the_health_answer_lists_the_procedures_only(self):
        body = Client().get(HEALTH).json()
        self.assertEqual(body["status"], "operational")
        self.assertEqual(body["tests_supported"], list(procedures.REGISTRY))
        self.assertEqual(set(body["tests_supported"]) & set(procedures.UNREGISTERED), set())

    def test_a_name_that_nothing_recognises_is_still_refused_and_the_message_gives_both_lists(self):
        for url in (CHECK, EXPORT_JSON, EXPORT_PDF):
            response = self._post(url, {"data": [A, B], "test_type": "variance_test"})
            self.assertEqual(response.status_code, 400, url)
            body = response.json()
            self.assertEqual(body["error_type"], "UnknownTestTypeError")
            self.assertNotIn("guardian", body)
            valid, _, not_assessed = body["error"].partition(". Recognised and not assessed by Guardian: ")
            self.assertEqual(not_assessed.split(", "), names())
            self.assertEqual(valid.split("Valid values: ")[1].split(", "), GuardianCore().known_test_types())

    def test_the_engine_that_runs_the_tests_refuses_such_a_name(self):
        # It runs the procedures of the registry. It has never run one of these analyses, and its answer says so
        # without a result and without a Guardian field.
        for name in ("lmm", "manova", "two_way_anova", "bayesian_t_test", "chi_square_goodness_of_fit"):
            with self.subTest(name=name):
                response = self._post(ENGINE, {"test": name, "data": {"a": A, "b": B}})
                self.assertEqual(response.status_code, 400, response.content[:300])
                body = response.json()
                self.assertEqual(body["error_type"], "UnknownTestTypeError")
                self.assertNotIn("result", body)
                for field in scope.GUARDIAN_FIELDS:
                    self.assertNotIn(field, body)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheGoodnessOfFitTestIsNotTheTestOfIndependenceTest(SimpleTestCase):
    """The chi-square goodness-of-fit test compares one row of observed counts with expected counts. The registry has
    the test of independence, of a table of two or more rows, and no goodness-of-fit procedure. The name of the one was
    an alias of the other: the check answered it with the checks of the test of independence, and the engine ran that
    test under its name. The route that computes the goodness-of-fit test names its method by that name."""

    NAME = "chi_square_goodness_of_fit"
    ROUTE = "/api/v1/categorical/chi-square/goodness/"

    def _post(self, url, body):
        return Client().post(url, json.dumps(body), content_type="application/json")

    def test_the_name_is_no_alias_of_a_procedure(self):
        guardian = GuardianCore()
        self.assertNotIn(self.NAME, guardian._TEST_TYPE_ALIASES)
        for spelled in (self.NAME, "Chi-Square Goodness of Fit", " chi_square_goodness_of_fit "):
            try:
                read_as = guardian._canonical_test_type(spelled)
            except UnknownTestTypeError:
                self.fail(f"the check does not know the name {spelled!r}")
            self.assertEqual(read_as, self.NAME, spelled)
        self.assertIn(self.NAME, procedures.UNREGISTERED)
        self.assertFalse(scope.is_procedure(self.NAME))
        self.assertIn(self.NAME, guardian.names_not_assessed())
        self.assertNotIn(self.NAME, guardian.known_test_types())
        # the names that the table of aliases leads to the test of independence are spellings of "chi-square"
        self.assertEqual({alias for alias, target in guardian._TEST_TYPE_ALIASES.items() if target == "chi_square_independence"},
                         {"chi_squared", "chisquare", "chi2", "chi2_contingency"})
        # and "chi_square" is that test, as before
        self.assertEqual(procedures.REGISTRY["chi_square_independence"].aliases, ("chi_square",))
        self.assertEqual(guardian._canonical_test_type("chi_square"), "chi_square_independence")

    def test_the_check_answers_with_the_statement_whatever_the_request_holds(self):
        expected = {"test_type": self.NAME, **scope.not_assessed(self.NAME)}
        for label, extra in (("a table of counts of two rows", {"data": COUNTS}),
                             ("two lists of two numbers", {"data": COUNTS["observed"]}),
                             ("one row of observed counts", {"data": [ONE_ROW]}),
                             ("observed and expected counts", {"data": {"observed": ONE_ROW, "expected": [25, 25, 25, 25]}}),
                             ("no data", {})):
            with self.subTest(request=label):
                response = self._post(CHECK, {"test_type": self.NAME, **extra})
                self.assertEqual(response.status_code, 200, response.content[:300])
                self.assertEqual(response.json(), expected)
        # the same table under a name of the test of independence is assessed as that test
        for name in ("chi_square_independence", "chi_square", "chisquare"):
            with self.subTest(name=name):
                answer = self._post(CHECK, {"test_type": name, "data": COUNTS, "declared_independent": True}).json()
                self.assertEqual((answer.get("requested"), answer.get("selected")),
                                 ("chi_square_independence", "chi_square_independence"))
                self.assertNotIn("guardian", answer)
                self.assertIn("expected_frequencies", answer.get("assumptions_checked", []))

    def test_the_engine_does_not_run_the_test_of_independence_under_that_name(self):
        from scipy import stats

        for label, data in (("a table of counts of two rows", COUNTS), ("one row of observed counts", [ONE_ROW])):
            with self.subTest(request=label):
                response = self._post(ENGINE, {"test": self.NAME, "data": data, "declared_independent": True})
                self.assertEqual(response.status_code, 400, response.content[:300])
                body = response.json()
                self.assertEqual(body.get("error_type"), "UnknownTestTypeError")
                said = f"'{self.NAME}' is not a test this engine can run. It runs: "
                self.assertEqual(str(body.get("error"))[:len(said)], said)
                for field in ("result", "final_test", "guardian_report"):
                    self.assertNotIn(field, body)
        # the table under the name of the test of independence is tested
        response = self._post(ENGINE, {"test": "chi_square_independence", "data": COUNTS, "declared_independent": True})
        self.assertEqual(response.status_code, 200, response.content[:300])
        body = response.json()
        self.assertEqual(body.get("final_test"), "chi_square_independence")
        p_value = (body.get("result") or {}).get("p_value")
        self.assertIsInstance(p_value, float)
        self.assertAlmostEqual(p_value, stats.chi2_contingency(COUNTS["observed"], correction=False).pvalue, places=10)

    def test_the_sentence_for_a_name_nobody_knows_has_it_among_the_names_not_assessed(self):
        error = str(self._post(CHECK, {"test_type": "variance_test", "data": COUNTS}).json().get("error"))
        valid, _, outside = error.partition(". Recognised and not assessed by Guardian: ")
        valid = valid.split("Valid values: ")[-1].split(", ")
        self.assertIn(self.NAME, outside.split(", "))
        self.assertNotIn(self.NAME, valid)
        for name in ("chi_square", "chi_square_independence", "chisquare"):
            self.assertIn(name, valid)

    def test_the_route_of_the_test_computes_it_and_says_that_guardian_did_not_assess_it(self):
        from scipy import stats

        from tests.test_the_other_routes_carry_the_marker import every_route

        expected = [20, 30, 20, 30]                                       # not the equal counts that the test takes when none are sent
        response = self._post(self.ROUTE, {"observed": ONE_ROW, "expected": expected})
        self.assertEqual(response.status_code, 200, response.content[:300])
        body = response.json()
        self.assertEqual(body.get("method"), self.NAME)                     # the name a caller reads in the answer
        self.assertEqual((body.get("guardian") or {}).get("status"), "not assessed by Guardian")
        p_value = (body.get("results") or {}).get("p_value")
        self.assertIsNotNone(p_value)
        self.assertAlmostEqual(float(p_value), stats.chisquare(ONE_ROW, expected).pvalue, places=10)
        self.assertNotAlmostEqual(stats.chisquare(ONE_ROW, expected).pvalue, stats.chisquare(ONE_ROW).pvalue, places=3)
        views = [callback for path, callback in every_route() if path == self.ROUTE.lstrip("/")]
        self.assertEqual([scope.marked_analysis(view) for view in views], ["goodness_of_fit_test"])


class TheCoreHasNoReportForSuchANameTest(SimpleTestCase):
    def test_the_check_raises_and_the_router_is_not_asked(self):
        guardian = GuardianCore()
        for name in names():
            with self.subTest(name=name):
                with self.assertRaises(NotAssessedByGuardian) as raised:
                    guardian.check([A, B, C], name)
                self.assertEqual(raised.exception.analysis, guardian._canonical_test_type(name))
                with self.assertRaises(UnknownTestTypeError):       # the engine's reader asks about procedures only
                    guardian.decide([A, B, C], name)

    def test_it_is_not_an_error_of_the_request(self):
        # A handler written for a request that cannot be read must not answer this one.
        self.assertFalse(issubclass(NotAssessedByGuardian, ValueError))
        self.assertFalse(issubclass(NotAssessedByGuardian, UnknownTestTypeError))

    def test_a_procedure_still_gets_its_report(self):
        report = GuardianCore().check([A, B], "welch_t", declared_independent=True, outcome_type="continuous")
        self.assertEqual((report.status, report.selected, report.procedure), ("clear", "welch_t", "welch_t"))
        self.assertIsNotNone(report.ruleset)

    def test_no_list_of_checks_is_left_for_such_a_name(self):
        guardian = GuardianCore()
        self.assertEqual(set(guardian.test_requirements), set(procedures.REGISTRY))
        self.assertIsInstance(procedures.UNREGISTERED, tuple)
        for name in procedures.UNREGISTERED:
            self.assertIsInstance(name, str)
            with self.assertRaises(KeyError):
                procedures.requirements(name)
            with self.assertRaises(KeyError):
                procedures.engine_family(name)

    def test_a_computation_behind_the_check_does_not_run_under_such_a_name(self):
        ran = []
        for wrapper in (GuardianServiceWrapper(), GuardianIntegratedService()):
            with self.assertRaises(NotAssessedByGuardian):
                wrapper.execute_with_guardian("lmm", [np.array(A), np.array(B)], lambda data: ran.append(1) or {"p_value": 0.5})
        with self.assertRaises(NotAssessedByGuardian):
            GuardianIntegratedService().check_assumptions_only("manova", [np.array(A), np.array(B)])
        self.assertEqual(ran, [])


class TheInterfaceTest(SimpleTestCase):
    """The pages. A page that shows such an analysis shows the marker and asks the check nothing."""

    SOURCES = Path(settings.BASE_DIR).parent / "frontend" / "src"

    def _files(self):
        for path in sorted(self.SOURCES.rglob("*.js*")):
            if path.suffix in (".js", ".jsx") and "__tests__" not in path.parts and ".test." not in path.name:
                yield path

    @staticmethod
    def _arguments(text, start):
        """The arguments of a call, from its opening bracket: split at the commas that belong to the call."""
        found, depth, current = [], 0, ""
        for position in range(start, min(len(text), start + 4000)):
            character = text[position]
            if character in "([{":
                depth += 1
                if depth == 1:
                    continue
            elif character in ")]}":
                depth -= 1
                if depth == 0:
                    break
            if character == "," and depth == 1:
                found.append(current)
                current = ""
            else:
                current += character
        found.append(current)
        return [re.sub(r"//[^\n]*", "", argument).strip() for argument in found]

    def _names_sent_to_the_check(self):
        """(file, name) for every name a page can send to the Guardian check, and the calls whose name
        this scan cannot read. The name is the second argument: a text, or a variable whose values are
        the texts assigned to it in the same file."""
        sent, unread, calls = [], [], 0
        for path in self._files():
            text = path.read_text(encoding="utf-8")
            where = str(path.relative_to(self.SOURCES))
            for match in re.finditer(r"[gG]uardianService\s*\.\s*checkAssumptions\s*\(", text):
                calls += 1
                arguments = self._arguments(text, match.end() - 1)
                name = arguments[1] if len(arguments) > 1 else ""
                literal = re.fullmatch(r"""['"]([^'"]*)['"]""", name)
                if literal:
                    sent.append((where, literal.group(1)))
                    continue
                assigned = re.findall(rf"""\b{re.escape(name.split(".")[-1])}\s*[:=]\s*['"]([^'"]*)['"]""", text) if name else []
                if assigned:
                    sent.extend((where, value) for value in assigned if value)
                else:
                    unread.append((where, name))
        return sent, unread, calls

    def _names_asked_through_the_panel(self):
        """{file: names} for the pages that ask through components/Guardian/GuardiansAnswer.jsx: the names stand in the
        request that the page hands to it (`testType: ...`), in the table of the designs of the ANOVA page
        (`guardianTest: ...`), and for the t-test page in the helper beside it."""
        asked = {}
        for path in self._files():
            text = path.read_text(encoding="utf-8")
            if "<GuardiansAnswer" not in text:
                continue
            if "from './ttestGuardianRequest'" in text:
                text += (path.parent / "ttestGuardianRequest.js").read_text(encoding="utf-8")
            given = re.findall(r"""\b(?:testType|guardianTest):\s*(?:\w+\s*\?\s*)?'(\w+)'(?:\s*:\s*'(\w+)')?""", text)
            asked[str(path.relative_to(self.SOURCES))] = {name for pair in given for name in pair if name}
        return asked

    def test_the_words_of_the_interface_are_the_marker_of_the_server(self):
        source = (self.SOURCES / "components/Guardian/NotAssessedByGuardian.jsx").read_text(encoding="utf-8")
        self.assertIn(f"export const NOT_ASSESSED_BY_GUARDIAN = '{scope.NOT_ASSESSED}';", source)
        # and the sentence under it says what the server's sentence says
        self.assertIn("is not one of the procedures Guardian has rules for, so none of its assumptions was checked.",
                      " ".join(source.split()))
        self.assertIn("It is not one of the procedures Guardian has rules for, so none of its assumptions was checked.",
                      scope.not_assessed("manova")["guardian"]["message"])

    def test_no_page_asks_the_check_about_a_name_outside_the_registry(self):
        outside = set(names())
        sent, unread, calls = self._names_sent_to_the_check()
        # The scan found the calls it is about. A call that is added or taken away changes the number,
        # and somebody looks at it.
        # (9 until 23 Dec 2026: the tab of the hub that computed a repeated-measures ANOVA in the browser asked the check
        # too; it computes nothing now and points to the page of the ANOVA.)
        self.assertEqual(calls, 8)
        self.assertEqual(sorted({name for _, name in sent}),
                         ["chi_square", "mann_whitney", "one_sample_t", "one_way_anova", "paired_t", "regression",
                          "student_t", "welch_anova", "welch_t_test"])
        for where, name in sent:
            normalised = name.strip().lower().replace(" ", "_").replace("-", "_")
            self.assertNotIn(normalised, outside, f"{where} asks the check about {name!r}")
        # Every name a page sends is the name of a procedure. (An interval calculator used to send
        # "variance_test", which the check does not recognise; the calculators ask nothing now.)
        procedures_by_name = set(GuardianCore().known_test_types())
        self.assertEqual({name for _, name in sent} - procedures_by_name, set())
        with self.assertRaises(UnknownTestTypeError):
            GuardianCore()._canonical_test_type("variance_test")
        # Two calls take their name from a helper in another file. A new call that this scan cannot read
        # fails here until somebody has looked at it.
        self.assertEqual(unread, [("components/Guardian/GuardiansAnswer.jsx", "body.testType"),
                                  ("components/statistical-analysis/statistical-tests/CorrelationTests.jsx", "backendTestType")])
        # The page of the advanced tests takes the name from the list of its tests: the four that are Guardian procedures.
        page = (self.SOURCES / "components/statistics/AdvancedStatisticalTests.jsx").read_text(encoding="utf-8")
        of_the_page = set(re.findall(r"""guardian:\s*['"](\w+)['"]""", page))
        self.assertEqual(of_the_page, {"welch_t_test", "student_t", "welch_anova", "one_way_anova"})
        self.assertEqual((of_the_page & outside, of_the_page - procedures_by_name), (set(), set()))
        # The first of them asks for six pages. Each hands it the name of the test that it computes. (The page of the
        # correlation and the regression hands over the coefficient that was chosen: the value of its own menu.)
        self.assertEqual(self._names_asked_through_the_panel(), {
            "modules/ANOVACompleteModule.jsx": {"welch_anova", "repeated_measures_anova"},
            "modules/ANOVARealBackend.jsx": {"welch_anova"},
            "modules/CorrelationRegressionModuleReal.jsx": {"linear_regression"},
            "modules/TTestCompleteModule.jsx": {"one_sample_t", "paired_t", "student_t", "welch_t_test"},
            "modules/TTestRealBackend.jsx": {"one_sample_t", "paired_t", "welch_t_test"},
            "pages/EnhancedStatisticalAnalysis.jsx": {"welch_t_test", "pearson", "linear_regression"},
        })
        through_the_panel = set().union(*self._names_asked_through_the_panel().values()) | {"pearson", "spearman", "kendall", "student_t", "one_way_anova"}
        self.assertEqual((through_the_panel & outside, through_the_panel - procedures_by_name), (set(), set()))
        # The correlation tab of the hub asks about the coefficient that was chosen, and takes its name from the
        # file of its coefficients.
        tab = (self.SOURCES / "components/statistical-analysis/statistical-tests/CorrelationTests.jsx").read_text(encoding="utf-8")
        self.assertIn("const backendTestType = guardianTestFor(correlationType);", tab)
        coefficients = (self.SOURCES / "components/statistical-analysis/statistical-tests/correlationCoefficients.js").read_text(encoding="utf-8")
        self.assertIn("export const guardianTestFor = (coefficient) => COEFFICIENTS[coefficient].guardianTest;", coefficients)
        of_the_tab = set(re.findall(r"""guardianTest:\s*['"](\w+)['"]""", coefficients))
        self.assertEqual(of_the_tab, {"pearson", "spearman", "kendall"})
        self.assertEqual(of_the_tab & outside, set())
        self.assertEqual(of_the_tab - procedures_by_name, set())

    def test_the_tabs_of_analyses_that_are_no_procedure_show_the_marker_and_have_no_guardian_panel(self):
        # Three tabs of the analysis hub. Each asked the check (two of them under the name of another test), showed
        # the answer as a Guardian panel and hid its own result after a critical finding.
        tabs = {"MANOVA.jsx": "A MANOVA", "TwoWayANOVA.jsx": "A two-way ANOVA", "PostHocTests.jsx": "A set of post-hoc comparisons"}
        for name, analysis in tabs.items():
            source = (self.SOURCES / "components/statistical-analysis/advanced-stats" / name).read_text(encoding="utf-8")
            self.assertEqual(source.count(f'<NotAssessedByGuardian analysis="{analysis}" />'), 1, name)
            for gone in ("GuardianService", "guardianService", "GuardianWarning", "checkAssumptions", "can_proceed", "isTestBlocked",
                         "Expert Mode", "expertMode"):
                self.assertNotIn(gone, source, name)

    def test_the_two_interval_calculators_show_the_marker_and_ask_nothing(self):
        # Both asked the check about a t-test "for data quality checks", showed the answer as a Guardian panel and
        # locked the button after a critical finding. Their routes answer with the statement; the pages say the same.
        folder = self.SOURCES / "components/confidence_intervals/calculators"
        for name, analysis in {"SampleBasedCalculator.jsx": "A confidence interval",
                               "BootstrapCalculator.jsx": "A bootstrap confidence interval"}.items():
            source = (folder / name).read_text(encoding="utf-8")
            self.assertEqual(source.count(f'<NotAssessedByGuardian analysis="{analysis}" />'), 1, name)
            for gone in ("GuardianService", "guardianService", "GuardianWarning", "checkAssumptions", "can_proceed",
                         "isCalculationBlocked", "Calculation Blocked", "Fix Data"):
                self.assertNotIn(gone, source, name)
        # no other calculator of the folder asks either
        for path in sorted(folder.glob("*.jsx")):
            self.assertNotIn("checkAssumptions", path.read_text(encoding="utf-8"), path.name)
        # and the server marks every answer of the family
        from core.guardian import scope
        from tests.test_the_other_routes_carry_the_marker import of_the_families, writes_the_marker_itself

        routes = [(path, callback) for path, callback in of_the_families() if path.startswith("api/v1/confidence-intervals/calculate/")]
        self.assertGreaterEqual(len(routes), 1)
        for path, callback in routes:
            self.assertTrue(scope.marked_analysis(callback) or writes_the_marker_itself(callback), path)

    def test_the_two_way_design_of_the_anova_module_shows_the_marker_and_asks_nothing(self):
        source = (self.SOURCES / "modules/ANOVACompleteModule.jsx").read_text(encoding="utf-8")
        self.assertIn("""      {anovaResults?.design === 'two_way' && (
        <Grid item xs={12}>
          <NotAssessedByGuardian analysis="A two-way ANOVA" sx={{ mb: 0 }} />
        </Grid>
      )}""", source)
        # one request is made: for the one-way and the repeated-measures design
        self.assertEqual(re.findall(r"setGuardianRequest\((\{[^\n]*)\);", source),
                         ["{ data, testType: spec.guardianTest, alpha: 0.05, options: { design: spec.guardianDesign } }"])
        two_way = source[source.index("const handleTwoWaySubmit"):source.index("const TheoryTab")]
        self.assertIn("setGuardianRequest(null);", two_way)
        self.assertNotIn("setGuardianRequest({", two_way)

    def test_the_pages_of_the_mixed_models_and_of_causal_inference_show_the_statement_of_the_server(self):
        # Each result block had a Guardian panel and a Guardian badge that the answers of these routes
        # could never fill. In their place stands the line, shown when the answer carries the marker.
        pages = {
            "modules/MixedModelsModule.jsx": {"iccResults": "An intraclass correlation", "lmmResults": "A linear mixed model"},
            "modules/CausalInferenceModule.jsx": {"treatmentEffects": "A treatment-effect estimate",
                                                  "mediationResults": "A mediation analysis",
                                                  "didResults": "A difference-in-differences estimate"},
        }
        for page, blocks in pages.items():
            source = (self.SOURCES / page).read_text(encoding="utf-8")
            lines = re.findall(r'<NotAssessedByGuardian answer=\{(\w+)\} analysis="([^"]+)" />', source)
            self.assertEqual(dict(lines), blocks, page)
            self.assertEqual(len(lines), len(blocks), page)
            for gone in ("GuardianReportDisplay", "GuardianBadge", "useGuardianReport", "confidenceScore", "Design Contract"):
                self.assertNotIn(gone, source, page)
        # and the two services hand the statement over: both lay the envelope flat with the one function that keeps it
        keeps = (self.SOURCES / "services/flattenEnvelope.js").read_text(encoding="utf-8")
        self.assertIn("...(data.guardian ? { guardian: data.guardian } : {}),", keeps)
        for service in ("services/MixedModelsService.js", "services/CausalInferenceService.js"):
            source = (self.SOURCES / service).read_text(encoding="utf-8")
            self.assertIn("response.data = flattenEnvelope(response.data);", source, service)
            self.assertNotIn("...d.results", source, service)
