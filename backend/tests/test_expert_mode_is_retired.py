"""
One behaviour. No finding of an assumption check stops a test, so there is no mode to override one.

Until v1.3.0 a critical finding held back the result, and a switch, "Expert Mode", let it through. A
request that still names the mode is answered as any other, with one line that says the mode is gone.
"""

import re
from importlib import import_module
from pathlib import Path
from unittest import mock

import numpy as np
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient, APITestCase
from scipy import stats

from core.guardian import procedures as P
from core.guardian import router as R
from core.guardian.outcomes import CheckOutcome, Status
from core.guardian.service_integration import GuardianServiceWrapper
from core.middleware.retired_mode import SAYS
from core.models import CertificationQuestion
from core.services.cascade_engine import AutonomousCascadeEngine

BACKEND = Path(__file__).resolve().parents[1]


def _scores(n, shift=0.0, roll=0, scale=1.0):
    """As normal as n points can be; deterministic."""
    return np.roll(stats.norm.ppf((np.arange(1, n + 1) - 0.5) / n), roll) * scale + shift


def _request_for(spec):
    """Data that fit the design of one procedure, and what is declared about them."""
    a, b, c = _scores(20), _scores(20, 0.4, 5), _scores(20, 0.8, 9)
    if spec.family == "contingency":
        return {"observed": [[12, 18], [20, 10]]}, {"declared_independent": True}
    if spec.family in ("matched", "blocked"):
        return ([a, b] if spec.family == "matched" else [a, b, c]), {"matched": True, "outcome_type": "continuous"}
    groups = {"one_sample": [a], "k_independent": [a, b, c]}.get(spec.family, [a, b])
    return groups, {"declared_independent": True, "outcome_type": "continuous"}


def _critical(name):
    return lambda ctx: CheckOutcome(name, f"forced: {name}", Status.VIOLATED, severity="critical", p_value=1e-6,
                                    statistic=9.0, message="A critical finding, forced for this test.")


# The checks that look at the data of a request: everything the registry lists that does not read a
# declaration and does not ask whether the test is defined for the table (a 2 x 2 table, or expected
# counts too small for the approximation, which are the rules of the two tests of a table of counts).
DISTRIBUTIONAL = {
    spec.key: [a.diagnostic for a in spec.assumptions if a.diagnostic and a.on_violation in ("warn", "inform")]
    for spec in P.REGISTRY.values()
}


class NoFindingStopsATest(SimpleTestCase):
    def test_no_distributional_finding_blocks_any_procedure(self):
        engine, seen = AutonomousCascadeEngine(), set()
        for key, spec in P.REGISTRY.items():
            data, declared = _request_for(spec)
            plain = engine.execute_with_cascade(data, key, **declared)
            self.assertIsNotNone(plain.result, key)
            for diagnostic in DISTRIBUTIONAL[key]:
                with self.subTest(procedure=key, diagnostic=diagnostic):
                    with mock.patch.dict(R.DIAGNOSTICS, {diagnostic: _critical(diagnostic)}):
                        answer = engine.execute_with_cascade(data, key, **declared)
                    # the requested test ran, and its numbers are those of the run without the finding
                    self.assertEqual((answer.final_test, answer.n_cascades), (key, 0))
                    self.assertEqual((answer.result.statistic, answer.result.p_value),
                                     (plain.result.statistic, plain.result.p_value))
                    self.assertTrue(answer.guardian_report["can_proceed"])
                    said = str(answer.guardian_report["violations"]) + str(answer.guardian_report["information"])
                    self.assertIn("forced", said)
                    seen.add(diagnostic)
            with self.subTest(procedure=key, diagnostic="all of them at once"):
                with mock.patch.dict(R.DIAGNOSTICS, {d: _critical(d) for d in DISTRIBUTIONAL[key]}):
                    answer = engine.execute_with_cascade(data, key, **declared)
                self.assertEqual(answer.result.p_value, plain.result.p_value)
        # Every check that reads the data was forced once at least. The rest of the list reads a
        # declaration, or is a rule of a table of counts.
        self.assertEqual(set(P.active_diagnostics()) - seen, {
            "unit_independence", "row_independence", "matching_complete", "outcome_type", "expected_frequencies", "table_is_2x2"})

    def test_the_service_layer_computes_with_a_critical_finding_and_takes_no_mode(self):
        ran = []
        groups = [_scores(25), _scores(25, scale=9.0, roll=4)]
        answer = GuardianServiceWrapper().execute_with_guardian(
            "student_t", groups, lambda data: ran.append(1) or {"p_value": 0.5}, declared_independent=True, outcome_type="continuous")
        self.assertEqual((ran, answer.can_proceed, answer.guardian_report["critical_findings"]), ([1], True, ["variance_homogeneity"]))
        self.assertNotIn("expert_mode_override", answer.to_dict())
        with self.assertRaises(TypeError):
            GuardianServiceWrapper().execute_with_guardian("student_t", groups, lambda data: {}, expert_mode=True)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class ARequestThatNamesTheMode(APITestCase):
    def setUp(self):
        self.client.force_authenticate(get_user_model().objects.create_user(
            username="reader@example.invalid", email="reader@example.invalid", password="unused-pw-123"))
        self.a, self.b = _scores(12).round(4).tolist(), _scores(12, 0.8, 5, 6.0).round(4).tolist()

    def _answers(self, url, body):
        return [self.client.post(url, sent, format="json") for sent in (body, {**body, "expert_mode": True}, {**body, "expert_mode": False})]

    def test_expert_mode_in_a_request_is_ignored_with_a_notice(self):
        groups = {"a": self.a, "b": self.b}
        requests = {
            "/api/guardian/check/": {"data": groups, "test_type": "student_t", "declared_independent": True},
            "/api/v1/stats/ttest/": {"data1": self.a, "data2": self.b, "test_type": "two_sample"},
            "/api/v1/autonomous/cascade/": {"data": groups, "test": "student_t", "declared_independent": True},
            "/api/bayesian/correlation/": {"x": self.a, "y": self.b},
            # a request that the router stops is stopped whatever the mode says
            "/api/v1/nonparametric/mann-whitney/": {"group1": self.a, "group2": self.b, "matched": True},
        }
        for url, body in requests.items():
            with self.subTest(url=url):
                plain, on, off = self._answers(url, body)
                status = 422 if body.get("matched") else 200
                self.assertEqual((plain.status_code, on.status_code, off.status_code), (status,) * 3, plain.content[:300])
                plain, on, off = plain.json(), on.json(), off.json()
                self.assertNotIn("expert_mode", plain)
                for answer in (on, off):
                    self.assertEqual(answer.pop("expert_mode", None), SAYS)
                    self.assertEqual(self._without_the_clock(answer), self._without_the_clock(plain))
        # the line is one sentence on the mode and one on the request
        self.assertEqual(SAYS, "Expert Mode no longer exists: no finding of an assumption check stops a test. "
                               "This request was answered as any other.")

    @staticmethod
    def _without_the_clock(answer):
        """An answer holds the time at which it was computed, and how long that took."""
        if isinstance(answer, dict):
            return {k: ARequestThatNamesTheMode._without_the_clock(v) for k, v in answer.items()
                    if not re.search("time|duration|request_id|computed_at", k)}
        if isinstance(answer, list):
            return [ARequestThatNamesTheMode._without_the_clock(v) for v in answer]
        return answer

    def test_the_finding_is_in_the_answer_and_so_is_the_result(self):
        body = {"data": {"a": self.a, "b": self.b}, "test": "student_t", "declared_independent": True, "expert_mode": False}
        answer = self.client.post("/api/v1/autonomous/cascade/", body, format="json").json()
        self.assertEqual(answer["guardian_report"]["critical_findings"], ["variance_homogeneity"])
        self.assertAlmostEqual(answer["result"]["p_value"], float(stats.ttest_ind(self.a, self.b).pvalue), places=10)

    def test_a_form_that_names_it_is_told_too_and_a_refusal_keeps_its_reason(self):
        refused = self.client.post("/api/guardian/check/", {"expert_mode": "true"}, format="multipart")
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(refused.json()["expert_mode"], SAYS)
        self.assertIn("error", refused.json())

    def test_an_answer_given_without_reading_the_request_is_left_alone(self):
        # no login: the view never reads the body, and neither does the notice
        answer = APIClient().post("/api/bayesian/correlation/", {"x": self.a, "y": self.b, "expert_mode": True}, format="json")
        self.assertIn(answer.status_code, (401, 403))
        self.assertNotIn("expert_mode", answer.json())

    def test_the_notice_is_written_into_the_answer_of_this_request_only(self):
        # some answers come from the cache: the line must not stay in the copy that the cache holds
        body = {"data1": self.a, "data2": self.b, "test_type": "two_sample"}
        self.assertIn("expert_mode", self.client.post("/api/v1/stats/ttest/", {**body, "expert_mode": True}, format="json").json())
        self.assertNotIn("expert_mode", self.client.post("/api/v1/stats/ttest/", body, format="json").json())


class TheCodeNamesTheModeInOnePlace(SimpleTestCase):
    def test_one_file_reads_the_name(self):
        named = set()
        for path in BACKEND.rglob("*.py"):
            place = path.relative_to(BACKEND).as_posix()
            if "/tests/" in f"/{place}" or place.startswith(("tests/", ".venv", "venv")) or "/site-packages/" in place:
                continue
            if re.search(r"expert[_ ]?mode", path.read_text(encoding="utf-8"), re.I):
                named.add(place)
        self.assertEqual(named, {
            "core/middleware/retired_mode.py",                          # the notice
            "stickforstats/settings.py",                                # where it is switched on
            "core/migrations/0005_organization_platformapikey_subscriptiontier_and_more.py",   # what was, in the year it was
            "core/migrations/0017_expert_mode_is_retired.py",
        })
        self.assertIn("core.middleware.RetiredModeMiddleware", settings.MIDDLEWARE)

    def test_the_api_documentation_says_what_a_request_that_names_it_gets(self):
        text = (BACKEND.parent / "docs" / "API_DOCUMENTATION.md").read_text(encoding="utf-8")
        self.assertIn("A request that still names it is answered as any other, and the answer says so in one line, under `expert_mode`.", text)

    def test_the_manuscript_has_one_behaviour_and_no_mode(self):
        text = (BACKEND.parent / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8")
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        self.assertNotRegex(text, r"Expert Mode|Protected Mode|override")
        self.assertIn("and (4) *One behaviour*---no finding about the distribution of the values stops a test or puts another in its "
                      "place: it is reported beside the result, for every user alike.", text)

    def test_no_sentence_of_the_server_says_that_a_finding_stops_a_test(self):
        claims = re.compile(r"evidence-based blocking|block(s|ed|ing)? (the |a |an |inappropriate |this )(independent )?(t-test|anova|analysis|calculation)"
                            r"|(critical|assumption) violations? (block|stop|prevent)s?", re.I)
        for folder in ("core/guardian", "core/services", "api"):
            for path in (BACKEND / folder).rglob("*.py"):
                if "tests" in path.parts:
                    continue
                for line in path.read_text(encoding="utf-8").splitlines():
                    if claims.search(line):
                        # one comment says what would be wrong to do
                        self.assertIn("Blocking the analysis would overstate the problem", line, path.name)


class TheQuestionOfTheExam(TestCase):
    """The question bank is in the database: a migration rewords the row that said a t-test is blocked."""

    def _rows(self):
        return list(CertificationQuestion.objects.filter(topic="Guardian Statistical Protection System", level="practitioner")
                    .order_by("question_text").values_list("question_text", "correct_index", "explanation"))

    def test_it_says_what_guardian_does_and_the_change_can_be_taken_back(self):
        migration = import_module("core.migrations.0017_expert_mode_is_retired")
        self.assertFalse(CertificationQuestion.objects.filter(question_text__icontains="blocks a t-test").exists())
        now = self._rows()
        row = CertificationQuestion.objects.get(question_text=migration.AFTER[0])
        self.assertEqual(row.options[row.correct_index], "Mann-Whitney U test")
        self.assertEqual(row.explanation, migration.AFTER[1])
        # a question that somebody edited by hand is left as it is
        CertificationQuestion.objects.create(level="practitioner", question_text="When Guardian blocks a t-test, what then?",
                                             options=["A", "B"], correct_index=0, topic="By hand")
        migration.backwards(apps, None)
        self.assertEqual(CertificationQuestion.objects.filter(question_text=migration.BEFORE[0]).count(), 1)
        migration.forwards(apps, None)
        self.assertEqual(self._rows(), now)
        self.assertTrue(CertificationQuestion.objects.filter(topic="By hand", question_text__contains="blocks a t-test").exists())

    def test_the_answer_of_the_question_is_the_answer_of_the_engine(self):
        # "two small independent groups depart from normality": the test it names beside the t-test
        skewed = [np.exp(_scores(12, scale=1.6)), np.exp(_scores(12, 0.4, 5, 1.6))]
        answer = AutonomousCascadeEngine().execute_with_cascade(skewed, "independent_t", declared_independent=True, outcome_type="continuous")
        self.assertIsNotNone(answer.result)
        self.assertIn("mann_whitney", answer.guardian_report["alternative_tests"])
