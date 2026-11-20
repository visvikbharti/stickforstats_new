"""
A yes or a no about a request is true or false, and nothing else.

Four things are declared about the data with a yes or a no: that row i is the same unit in every
column (``matched``), that every row is a different unit (``declared_independent``), that the rows
are in time or sequence order (``sequential``), and that the distributional checks run
(``check_assumptions``). Guardian's check has a fifth yes/no option, ``welch``.

To Python every text with a character in it is true, and so are 2 and ``[False]``; 0, an empty
text and None are false. Left to Python, a request that says "no" is read as a yes, and a request
that says null is read as a no. So:

- the engine (``router.make_context``, ``GuardianCore.decide`` and what calls them) takes True or
  False, of Python or of numpy, and refuses everything else with one sentence;
- a route takes JSON's true and false and answers anything else with status 400, null included.
  No route turns a text into a yes or a no;
- a field that is absent has the engine's default.

``TheRoutesTest`` sends every yes/no field of every route that hands a request to the engine. The
field ``sequential`` is not among them: no request has it. Two routes read the order of the rows
from the text field ``observation_order``, and ``WhatARequestSaysOfTheOrderOfTheRowsTest`` holds
what they do with it today.
"""

import json

import numpy as np
from django.test import Client, SimpleTestCase, TestCase, override_settings

from core.guardian import router as R
from core.guardian.guardian_core import GuardianCore, GuardianInputError, UnknownTestTypeError, read_yes_or_no_fields
from core.guardian.service_integration import GuardianServiceWrapper
from core.guardian.views import YES_NO_FIELDS
from core.manuscript.claim_extractor import StatisticalClaim
from core.manuscript.reanalysis_engine import verify_claim
from core.manuscript.verdicts import ClaimDataSpec, ClaimVerificationRequest, Verdict
from core.services.cascade_engine import AutonomousCascadeEngine

SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "a-yes-or-a-no"}})

A = [9.1, 10.4, 8.7, 11.2, 9.9, 10.8, 9.4, 10.1]
B = [10.9, 12.3, 9.5, 13.1, 11.0, 12.6, 11.8, 10.2]
SAMPLES = ["x"] * 8 + ["y"] * 8

# The four declarations of the engine, and the option of Guardian's check.
DECLARATIONS = ("matched", "declared_independent", "sequential", "check_assumptions")
# What is neither True nor False to the engine. To Python the first six are true and the last
# four are false.
NEITHER = ("no", "False", "true", [False], 2, float("nan"), 0, "", None, [])
# What is neither true nor false in a JSON body.
NEITHER_IN_JSON = ("true", "false", "no", "", 1, 0, None, [False], {"value": True})


def sentence(name):
    return f"{name} must be True or False"


def sentence_of_a_route(name):
    return f'"{name}" must be true or false.'


class TheEngineTest(SimpleTestCase):
    """The functions that are called from Python."""

    def refused(self, call, name):
        """The call is refused for this declaration, with the engine's sentence. Another refusal,
        or none, fails the test here: it does not end it with an error."""
        try:
            call()
        except Exception as refusal:
            self.assertEqual((type(refusal).__name__, str(refusal)), ("GuardianInputError", sentence(name)))
        else:
            self.fail(f"{name}: nothing was refused")

    def test_the_place_where_a_request_becomes_a_context_refuses_what_is_neither(self):
        guardian = GuardianCore()
        for name in DECLARATIONS + ("welch",):
            for value in NEITHER + (np.array([True, False]),):
                with self.subTest(name=name, value=repr(value)):
                    self.refused(lambda: guardian.decide([A, B], "welch_t", **{name: value}), name)

    def test_the_check_refuses_what_is_neither(self):
        guardian = GuardianCore()
        for name in ("matched", "declared_independent", "check_assumptions", "welch"):
            for value in NEITHER:
                with self.subTest(name=name, value=repr(value)):
                    self.refused(lambda: guardian.check([A, B], "welch_t", **{name: value}), name)

    def test_the_engine_that_runs_the_tests_refuses_what_is_neither(self):
        engine = AutonomousCascadeEngine()
        for name in DECLARATIONS:
            for value in NEITHER:
                with self.subTest(name=name, value=repr(value)):
                    self.refused(lambda: engine.execute_with_cascade({"a": A, "b": B}, "welch_t", **{name: value}), name)

    def test_a_computation_behind_the_check_does_not_run_for_what_is_neither(self):
        ran = []
        for name in ("matched", "declared_independent", "check_assumptions"):
            for value in ("true", 1, None):
                with self.subTest(name=name, value=repr(value)):
                    self.refused(lambda: GuardianServiceWrapper().execute_with_guardian(
                        "welch_t", [np.array(A), np.array(B)], lambda data: ran.append(1) or {"p_value": 0.5}, **{name: value}), name)
        self.assertEqual(ran, [])

    def test_true_and_false_of_numpy_are_read_and_kept_as_those_of_python(self):
        guardian = GuardianCore()
        for name in DECLARATIONS:
            for value in (np.True_, np.False_, True, False):
                if name == "matched" and value:
                    continue                      # a matched design does not fit Welch's t-test; asked below
                with self.subTest(name=name, value=repr(value)):
                    _decision, context, _note = guardian.decide([A, B], "welch_t", **{name: value})
                    kept = getattr(context, name)
                    self.assertIs(type(kept), bool)
                    self.assertEqual(kept, bool(value))
        for value in (np.True_, True):
            decision, context, _note = guardian.decide([A, B], "paired_t", matched=value)
            self.assertIs(context.matched, True)
            self.assertEqual(decision.selected, "paired_t")

    def test_a_declaration_is_asked_before_the_name_of_the_test_and_before_the_data(self):
        guardian = GuardianCore()
        # alone, each of these is refused for its own reason
        with self.assertRaises(UnknownTestTypeError):
            guardian.decide([A, B], "no_such_test")
        with self.assertRaisesRegex(GuardianInputError, "text, not numbers"):
            guardian.decide([["a", "b", "c"], B], "welch_t")
        # with a declaration that is neither, the declaration is named: each of the five, before
        # the name of the test and before the data
        for name in DECLARATIONS + ("welch",):
            for value in ("no", 0, None):
                with self.subTest(name=name, value=repr(value)):
                    self.refused(lambda: guardian.decide([A, B], "no_such_test", **{name: value}), name)
                    self.refused(lambda: guardian.decide([["a", "b", "c"], B], "welch_t", **{name: value}), name)
        self.refused(lambda: guardian.decide([A, B], "welch_t", alpha=7, check_assumptions=None), "check_assumptions")

    def test_the_manuscript_check_hands_the_order_of_the_rows_on_as_it_is(self):
        x = np.linspace(1.0, 9.0, 30) + np.sin(np.arange(30))
        y = 2.0 * x + np.cos(np.arange(30))

        def verdict_for(rows_sequential):
            claim = StatisticalClaim(location="Results", claim_id="C1", claim_type="f_statistic", statistic_value=10.0,
                                     statistic_raw="10.00", p_value=0.01, test_name="linear regression")
            spec = ClaimDataSpec(intended_test="linear_regression", x=list(x), y=list(y), rows_sequential=rows_sequential)
            return verify_claim(ClaimVerificationRequest(claim=claim, data_spec=spec))

        for value in (True, False):
            self.assertFalse(verdict_for(value).test_failed, value)
        # To Python the text "no" is true: it was read as rows in sequence. It is the engine's to refuse.
        for value in ("no", 1, None):
            with self.subTest(value=repr(value)):
                verdict = verdict_for(value)
                self.assertEqual(verdict.verdict, Verdict.INSUFFICIENT_DATA)
                self.assertTrue(verdict.test_failed)
                self.assertIn(sentence("sequential"), verdict.test_failure_reason)


class TheReaderOfARequestTest(SimpleTestCase):
    def test_a_field_that_is_present_is_true_or_false(self):
        names = ("matched", "declared_independent")
        self.assertEqual(read_yes_or_no_fields({}, names), {})
        self.assertEqual(read_yes_or_no_fields({"matched": True, "other": "x"}, names), {"matched": True})
        self.assertEqual(read_yes_or_no_fields({"matched": False, "declared_independent": True}, names),
                         {"matched": False, "declared_independent": True})
        for value in NEITHER_IN_JSON:
            with self.subTest(value=repr(value)):
                with self.assertRaises(GuardianInputError) as refusal:
                    read_yes_or_no_fields({"matched": True, "declared_independent": value}, names)
                self.assertEqual(str(refusal.exception), sentence_of_a_route("declared_independent"))

    def test_a_form_cannot_say_yes(self):
        """A form-encoded body holds texts only. The text "true" is not a yes."""
        from django.http import QueryDict

        with self.assertRaises(GuardianInputError):
            read_yes_or_no_fields(QueryDict("matched=true"), ("matched",))
        self.assertEqual(read_yes_or_no_fields(QueryDict("other=true"), ("matched",)), {})


class AnErrorIsAnAnswer(Client):
    """An error that a route lets out is the answer with status 500 that a caller would get."""

    def __init__(self, **defaults):
        super().__init__(raise_request_exception=False, **defaults)


CHECK = {"test_type": "welch_t", "data": [A, B], "outcome_type": "continuous"}
ENGINE = {"test": "welch_t", "data": {"a": A, "b": B}, "outcome_type": "continuous"}
MATRIX = {"expression_matrix": [A + B, [2 * value + 0.1 * i for i, value in enumerate(A + B)]], "sample_groups": SAMPLES,
          "input_scale": "linear"}
# Every route that hands a request to the engine, with a request that it answers and the yes/no
# fields it reads.
ROUTES = {
    "/api/guardian/check/": (CHECK, YES_NO_FIELDS),
    "/api/guardian/export/json/": (CHECK, YES_NO_FIELDS),
    "/api/guardian/export/pdf/": (CHECK, YES_NO_FIELDS),
    "/api/v1/autonomous/cascade/": (ENGINE, ("matched", "declared_independent", "check_assumptions")),
    "/api/v1/genomics/differential-expression/": (MATRIX, ("declared_independent",)),
    "/api/v1/genomics/volcano-plot/": (MATRIX, ("declared_independent",)),
}


@override_settings(**SETTINGS)
class TheRoutesTest(TestCase):
    client_class = AnErrorIsAnAnswer

    def post(self, url, body):
        return self.client.post(url, data=json.dumps(body), content_type="application/json")

    def test_the_fields_of_the_check_are_the_four_it_has_always_read(self):
        self.assertEqual(YES_NO_FIELDS, ("matched", "declared_independent", "check_assumptions", "welch"))

    def test_what_is_neither_true_nor_false_is_the_callers_error(self):
        asked = 0
        for url, (body, fields) in ROUTES.items():
            self.assertEqual(self.post(url, body).status_code, 200, url)           # the request itself is answered
            for name in fields:
                for value in NEITHER_IN_JSON:
                    with self.subTest(url=url, name=name, value=repr(value)):
                        response = self.post(url, dict(body, **{name: value}))
                        self.assertEqual(response.status_code, 400, response.content[:200])
                        self.assertEqual(response.json()["error"], sentence_of_a_route(name))
                        asked += 1
        self.assertEqual(asked, (3 * 4 + 3 + 1 + 1) * len(NEITHER_IN_JSON))

    def test_true_and_false_are_read(self):
        check = "/api/guardian/check/"
        basis = lambda answer: [d["basis"] for d in answer["design"] if d["assumption"] == "unit_independence"]   # noqa: E731
        yes = self.post(check, dict(CHECK, declared_independent=True)).json()
        no = self.post(check, dict(CHECK, declared_independent=False)).json()
        left_out = self.post(check, CHECK).json()
        self.assertEqual((yes["status"], basis(yes)), ("clear", ["declared"]))
        self.assertEqual((no["status"], basis(no)), ("unverified", [None]))
        self.assertEqual(no, left_out)
        matched = self.post(check, dict(CHECK, test_type="paired_t", matched=True)).json()
        self.assertEqual(matched["selected"], "paired_t")
        self.assertEqual(self.post(check, dict(CHECK, test_type="paired_t", matched=False)).json()["selected"], None)

        engine = "/api/v1/autonomous/cascade/"
        yes = self.post(engine, dict(ENGINE, declared_independent=True)).json()
        no = self.post(engine, dict(ENGINE, declared_independent=False)).json()
        left_out = self.post(engine, ENGINE).json()
        self.assertEqual((yes["guardian_report"]["status"], no["guardian_report"]["status"]), ("clear", "unverified"))
        self.assertEqual(no, left_out)
        paired = dict(ENGINE, test="paired_t")
        self.assertIsNotNone(self.post(engine, dict(paired, matched=True)).json()["result"])
        self.assertIsNone(self.post(engine, dict(paired, matched=False)).json()["result"])
        # the distributional checks run unless the request says no
        with_checks = self.post(engine, dict(ENGINE, check_assumptions=True)).json()
        without = self.post(engine, dict(ENGINE, check_assumptions=False)).json()
        self.assertEqual(with_checks, left_out)
        self.assertEqual(with_checks["guardian_report"]["assumptions_checked"], ["outcome_type", "normality", "outliers"])
        self.assertEqual(without["guardian_report"]["assumptions_checked"], ["outcome_type"])
        self.assertEqual((with_checks["guardian_report"]["check_assumptions"], without["guardian_report"]["check_assumptions"]),
                         (True, False))

    def test_the_text_true_was_a_yes_on_the_engines_route_and_is_none_now(self):
        """With "true" read as a yes, this request ran as a declared independent design."""
        response = self.post("/api/v1/autonomous/cascade/", dict(ENGINE, declared_independent="true"))
        self.assertEqual(response.status_code, 400, response.content[:200])      # the status first
        self.assertEqual((response.json()["error"], response.json()["error_type"]),
                         (sentence_of_a_route("declared_independent"), "GuardianInputError"))

    def test_a_declaration_is_named_even_when_the_data_cannot_be_read(self):
        for url in ("/api/guardian/check/", "/api/guardian/export/json/", "/api/guardian/export/pdf/"):
            for body in ({"test_type": "welch_t", "matched": "yes"}, {"test_type": "welch_t", "data": "abc", "matched": "yes"}):
                with self.subTest(url=url, body=body):
                    response = self.post(url, body)
                    self.assertEqual(response.status_code, 400, response.content[:200])
                    self.assertEqual(response.json()["error"], sentence_of_a_route("matched"))
        # without the declaration, the same bodies are refused for their data
        self.assertEqual(self.post("/api/guardian/check/", {"test_type": "welch_t"}).json()["error"], "Data is required")


@override_settings(**SETTINGS)
class WhatARequestSaysOfTheOrderOfTheRowsTest(TestCase):
    """No request has a yes/no field for rows in sequence. The check and the engine's route read
    the text field ``observation_order``: one of eight words says that the rows are in sequence,
    and every other value is read as rows in no order. A field ``sequential`` is not read."""

    client_class = AnErrorIsAnAnswer
    X = [float(v) for v in np.linspace(1.0, 9.0, 30) + np.sin(np.arange(30))]
    Y = [2.0 * x + float(np.cos(i)) for i, x in enumerate(X)]

    def lag_1_ran(self, url, **fields):
        body = ({"test_type": "linear_regression", "data": [self.X, self.Y]} if "guardian" in url
                else {"test": "linear_regression", "data": {"x": self.X, "y": self.Y}})
        response = self.client.post(url, data=json.dumps(dict(body, declared_independent=True, outcome_type="continuous", **fields)),
                                    content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:200])
        return "lag-1" in json.dumps(response.json())

    def test_the_words_that_declare_a_sequence(self):
        self.assertEqual(GuardianCore._SEQUENTIAL_ORDER_VALUES, frozenset({
            "sequential", "temporal", "time", "timeseries", "time_series", "time-series", "ordered", "serial"}))
        for url in ("/api/guardian/check/", "/api/v1/autonomous/cascade/"):
            for word in sorted(GuardianCore._SEQUENTIAL_ORDER_VALUES) + ["Sequential ", " TIME"]:
                with self.subTest(url=url, word=word):
                    self.assertTrue(self.lag_1_ran(url, observation_order=word))
            self.assertFalse(self.lag_1_ran(url))

    def test_every_other_value_is_read_as_rows_in_no_order(self):
        for url in ("/api/guardian/check/", "/api/v1/autonomous/cascade/"):
            for value in ("sequentiel", "random", "yes", True, 1, None, ["sequential"]):
                with self.subTest(url=url, value=repr(value)):
                    self.assertFalse(self.lag_1_ran(url, observation_order=value))

    def test_a_field_named_sequential_is_not_read(self):
        for url in ("/api/guardian/check/", "/api/v1/autonomous/cascade/"):
            for value in (True, "sequential", "no"):
                with self.subTest(url=url, value=repr(value)):
                    self.assertFalse(self.lag_1_ran(url, sequential=value))


class NoRouteAsksPythonTest(SimpleTestCase):
    """The modules that hand a request to the engine hold no line that turns a text into a yes."""

    def test_no_comparison_with_the_text_true(self):
        from pathlib import Path

        from django.conf import settings

        backend = Path(settings.BASE_DIR)
        modules = ("core/guardian/views.py", "api/v1/autonomous_views.py", "api/v1/genomics_views.py",
                   "core/services/cascade_engine.py", "core/services/genomics/differential_expression.py",
                   "core/manuscript/reanalysis_engine.py", "core/services/autonomous_query_handler.py")
        import re

        a_text_read_as_a_yes = re.compile(r"""(==|\bin\b)\s*[\(\[\{]?\s*["'](true|yes|1|on)["']""", re.I)
        for module in modules:
            for number, line in enumerate((backend / module).read_text(encoding="utf-8").splitlines(), 1):
                with self.subTest(module=module, line=number):
                    self.assertIsNone(a_text_read_as_a_yes.search(line), line)
        # the expression finds what it is meant to find
        for line in ('return value.strip().lower() == "true"', "if flag in ('true', 'false'):", 'x = str(v).lower() in ("1", "true", "yes")'):
            self.assertIsNotNone(a_text_read_as_a_yes.search(line), line)

    def test_the_gate_reads_a_yes_or_no_in_one_place(self):
        self.assertTrue(R._yes_or_no(True, "x"))
        self.assertFalse(R._yes_or_no(np.False_, "x"))
        with self.assertRaisesRegex(GuardianInputError, "^x must be True or False$"):
            R._yes_or_no("True", "x")
