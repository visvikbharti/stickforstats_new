"""
Parts S1.1.2 and S1.1.3 of Additional file 1: the severity of a finding, the score, and the three
rules that lower a severity.

Both parts are written from the code of this version. Every number in them is executed here: the
weights and the four values of the score, the thresholds of the three rules, and the two requests
of the example. Two things that the parts say are no longer so are held as well: a critical
severity does not stop a test, and the answer does not say that a severity was lowered.
"""

import json
import re
from dataclasses import replace
from pathlib import Path

import numpy as np
from django.test import SimpleTestCase, override_settings

from core.guardian import procedures, router

ROOT = Path(__file__).resolve().parents[2]
SUPPLEMENT = ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md"
MARK = re.compile(r"<!-- DRAFT, to be read by V\.B\..*?-->\n?", re.S)
CODES = {0: None, 1: "minor", 2: "warning", 3: "critical"}


def the_two_pairs_of_groups():
    """Two pairs of groups of lognormal values, of 12 and of 40, drawn with a fixed seed."""
    rng = np.random.default_rng(20261215)
    pairs = {}
    for n in (12, 40):
        pairs[n] = (np.exp(rng.normal(0, 1.0, n)).round(4).tolist(), (np.exp(rng.normal(0, 1.0, n)) + 0.5).round(4).tolist())
    return pairs


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class TheTwoPartsOfS11(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        whole = MARK.sub("", SUPPLEMENT.read_text(encoding="utf-8"))
        cls.score = whole[whole.index("### S1.1.2 "):whole.index("### S1.1.3 ")]
        cls.rules = whole[whole.index("### S1.1.3 "):whole.index("## S1.2 Programmatic access")]
        cls.flat_score, cls.flat_rules = " ".join(cls.score.split()), " ".join(cls.rules.split())
        rng = np.random.default_rng(1)
        a, b = rng.normal(10, 1, 20), rng.normal(11, 1, 20)
        cls.clean = router.route("welch_t", router.make_context([a, b], declared_independent=True, outcome_type="continuous"))
        cls.groups = (a, b)

    def check(self, **body):
        answer = self.client.post("/api/guardian/check/", data=json.dumps(body), content_type="application/json")
        self.assertEqual(answer.status_code, 200, answer.content[:300])
        return answer.json()

    def scored(self, severities, action="warn"):
        """The score of a decision whose last step holds findings of these severities."""
        step = self.clean.trace[-1]
        outcomes = tuple(replace(step.outcomes[0], status=router.Status.VIOLATED, severity=severity) for severity in severities)
        return replace(self.clean, status="caveats", trace=self.clean.trace[:-1] + (replace(step, outcomes=outcomes, actions=(action,) * len(outcomes)),)).confidence_score

    # ---- S1.1.2 -------------------------------------------------------------------------------------

    def test_the_headings_are_the_two(self):
        self.assertTrue(self.score.startswith("### S1.1.2 Severity weights, the confidence score, and what it can take\n"))
        self.assertTrue(self.rules.startswith("### S1.1.3 Contextual severity adjustment\n"))
        for of_version_1_2_0 in ("SEVERITY_WEIGHTS", "ContextualSeverityAdjuster", "context_adjustments_applied", "audit_trail", "can_proceed = len(",
                                 "S1.3.1", "S1.3.2", "guardian_core.py"):
            self.assertNotIn(of_version_1_2_0, self.score + self.rules)

    def test_the_table_of_the_score_is_executed(self):
        self.assertIn("with the weights critical 3.0, warning 2.0 and minor 1.0:", self.flat_score)
        self.assertIn("*C* = max(0, 1 − Σ*w*ᵢ / (*k* × 3.0 × 1.2)), rounded to three decimals.", self.flat_score)
        rows = dict(re.findall(r"^\| (.+?) \| ([\d.]+) \|$", self.score, re.M))
        self.assertEqual(list(rows), ["none", "any number of `minor` only", "any number of `warning` only", "any number of `critical` only"])
        self.assertEqual(repr(self.clean.confidence_score), rows["none"])
        self.assertIn("in sets of 1, 2, 5 and 100:", self.flat_score)
        for severity in ("minor", "warning", "critical"):
            values = {self.scored([severity] * k) for k in (1, 2, 5, 100)}
            self.assertEqual({repr(value) for value in values}, {rows[f"any number of `{severity}` only"]}, severity)
        self.assertIn("With at least one finding that warns the score is therefore at most 0.722.", self.flat_score)
        self.assertEqual(max(self.scored(mix) for mix in (["minor"], ["minor", "warning"], ["critical", "minor"], ["minor"] * 9 + ["warning"])), 0.722)
        # the formula, by itself, for a mixed set
        self.assertEqual(self.scored(["critical", "warning", "minor", "minor"]), round(max(0, 1 - (3.0 + 2.0 + 1.0 + 1.0) / (4 * 3.0 * 1.2)), 3))

    def test_what_does_not_enter_the_score_and_where_it_is_absent(self):
        self.assertIn("A finding that is reported for information does not enter it.", self.flat_score)
        self.assertEqual(self.scored(["critical", "critical"], action="inform"), 1.0)
        self.assertIn("The score is absent (`null`) where it would not be earned: when the test is stopped, and when an assumption of the test was "
                      "not assessed, as for a t-test whose outcome type was not declared and for the Wilcoxon signed-rank test, one of whose "
                      "assumptions has no diagnostic.", self.flat_score)
        a, b = (group.tolist() for group in self.groups)
        stopped = self.check(test_type="welch_t", data=[a, b], unit_ids=[list(range(20)), list(range(20))], outcome_type="continuous")
        self.assertEqual((stopped["status"], stopped["can_proceed"], stopped["confidence_score"]), ("blocked", False, None))
        undeclared = self.check(test_type="welch_t", data=[a, b], declared_independent=True)
        self.assertEqual((undeclared["status"], undeclared["confidence_score"]), ("unverified", None))
        wilcoxon = self.check(test_type="wilcoxon_signed_rank", data=[a, b], matched=True)
        self.assertEqual((wilcoxon["status"], wilcoxon["confidence_score"]), ("unverified", None))
        self.assertEqual([spec.name for spec in procedures.REGISTRY["wilcoxon_signed_rank"].assumptions if spec.diagnostic is None], ["symmetry_of_differences"])
        declared = self.check(test_type="welch_t", data=[a, b], declared_independent=True, outcome_type="continuous")
        self.assertEqual((declared["status"], declared["confidence_score"]), ("clear", 1.0))

    def test_the_severity_does_not_decide_and_the_registry_does(self):
        self.assertIn("The severity does not decide what happens to the analysis. What a violated assumption does is fixed for each assumption in "
                      "the registry (S1.1.1): the test is stopped, an exact computation takes its place, the finding is reported as a warning, or "
                      "it is reported for information.", self.flat_score)
        actions = {assumption.on_violation for spec in procedures.REGISTRY.values() for assumption in spec.assumptions if assumption.diagnostic is not None}
        self.assertEqual({str(getattr(action, "value", action)) for action in actions}, {"stop", "reroute", "warn", "inform"})
        self.assertIn("the answer names the assumptions with a critical finding apart (`critical_findings`)", self.flat_score)

    # ---- S1.1.3 -------------------------------------------------------------------------------------

    def test_the_three_rules_have_the_thresholds_of_the_policy(self):
        policy = router.DEFAULT_POLICY
        self.assertIn("(`SeverityPolicy` in `core/guardian/router.py`)", self.flat_rules)
        self.assertTrue((ROOT / "backend" / "core" / "guardian" / "router.py").is_file() and isinstance(policy, router.SeverityPolicy))
        self.assertIn(f"when the smallest group has at least {policy.clt_min_n} observations: `critical` becomes `warning`, and `warning` becomes "
                      "`minor`", self.flat_rules)
        self.assertIn(f"with more than two groups, a `critical` finding on the equality of variances becomes `warning` when the largest group is at "
                      f"most {policy.anova_balance_ratio:g} times the smallest", self.flat_rules)
        self.assertIn(f"a `critical` finding whose *p*-value is above {policy.borderline_p:g} becomes `warning`", self.flat_rules)
        self.assertIn(f"a normality finding is `critical` when its *p*-value is below α/{policy.normality_critical_divisor:g}, for the level α "
                      "of the request, and `warning` when it is below α", self.flat_rules)
        self.assertEqual(policy.normality_critical_divisor, 10.0)
        self.assertIn(f"`critical` above {policy.variance_ratio_critical:g}, `warning` above {policy.variance_ratio_warning:g}, `minor` otherwise",
                      self.flat_rules)
        self.assertEqual((policy.clt_min_n, policy.anova_balance_ratio, policy.borderline_p, policy.variance_ratio_critical, policy.variance_ratio_warning),
                         (30, 1.5, 0.01, 4.0, 2.0))

    def test_the_three_rules_are_what_the_grading_does(self):
        normality = lambda p, n, alpha=0.05: CODES[router.normality_severity_code(p, n, alpha)]     # noqa: E731
        variance = lambda p, ratio, **more: CODES[router.variance_severity_code(p, ratio, 0.05, **more)]     # noqa: E731
        # before the rules
        self.assertEqual((normality(0.004, 10), normality(0.006, 10), normality(0.049, 10), normality(0.05, 10)), ("critical", "warning", "warning", None))
        self.assertEqual((variance(0.001, 4.1), variance(0.001, 4.0), variance(0.001, 2.1), variance(0.001, 2.0), variance(0.06, 9.0)),
                         ("critical", "warning", "warning", "minor", None))
        # 1. large samples: one level lower from 30 on, and not at 29
        self.assertEqual((normality(0.001, 29), normality(0.001, 30), normality(0.02, 29), normality(0.02, 30)), ("critical", "warning", "warning", "minor"))
        # 2. balanced designs: more than two groups, the largest at most 1.5 times the smallest
        self.assertEqual((variance(0.001, 5.0, k_groups=3, n_max=15, n_min=10), variance(0.001, 5.0, k_groups=3, n_max=16, n_min=10),
                          variance(0.001, 5.0, k_groups=2, n_max=10, n_min=10)), ("warning", "critical", "critical"))
        # 3. borderline p-values: a critical finding above 0.01
        self.assertEqual((variance(0.011, 5.0), variance(0.01, 5.0)), ("warning", "critical"))
        self.assertEqual((normality(0.015, 10, alpha=0.2), normality(0.009, 10, alpha=0.2)), ("warning", "critical"))
        # each lowers a severity and none raises one: over a grid, no grade is above the grade before the rules
        self.assertIn("each lowers a severity and none raises one.", self.flat_rules)
        for p in (0.0001, 0.004, 0.006, 0.011, 0.03, 0.2):
            for n in (5, 29, 30, 200):
                before = 3 if p < 0.005 else (2 if p < 0.05 else 0)
                self.assertLessEqual(router.normality_severity_code(p, n, 0.05), before, (p, n))

    def test_the_example_is_executed_and_the_answer_does_not_say_that_a_severity_was_lowered(self):
        said = re.search(r"for two groups of 12 values, normality is rejected at \*p\* = ([\d.e-]+) and the finding is `(\w+)`; for two groups of 40 "
                         r"values, normality is rejected at \*p\* = ([\d.e-]+) and the finding is `(\w+)`\.", self.flat_rules)
        self.assertIsNotNone(said)
        self.assertIn("`backend/tests/test_additional_file_1_severity_and_score.py` draws them again", self.flat_rules)
        answers = {}
        for n, (first, second) in the_two_pairs_of_groups().items():
            answers[n] = self.check(test_type="welch_t", data=[first, second], declared_independent=True, outcome_type="continuous")
        found = {n: next(v for v in answer["violations"] if v["assumption"] == "normality") for n, answer in answers.items()}
        # the two p-values as the text gives them, to two significant digits
        self.assertEqual((float(f"{found[12]['p_value']:.2g}"), found[12]["severity"], float(f"{found[40]['p_value']:.2g}"), found[40]["severity"]),
                         (float(said.group(1)), said.group(2), float(said.group(3)), said.group(4)))
        self.assertEqual((said.group(1), said.group(3)), ("0.0028", "5.5e-9"))
        self.assertEqual((said.group(2), said.group(4)), ("critical", "warning"))
        # the p-value of the larger groups is critical before the rule of the large samples, and that rule alone lowers it
        self.assertEqual((CODES[router.normality_severity_code(found[40]["p_value"], 29, 0.05)], CODES[router.normality_severity_code(found[40]["p_value"], 40, 0.05)]),
                         ("critical", "warning"))
        # both tests run: neither severity stops the test, and the critical finding is named apart
        self.assertIn("Both tests run: neither severity stops Welch's *t*-test.", self.flat_rules)
        for n, answer in answers.items():
            self.assertEqual((answer["can_proceed"], answer["selected"], answer["status"]), (True, "welch_t", "caveats"), n)
        self.assertEqual((answers[12]["critical_findings"], answers[40]["critical_findings"]), (["normality"], []))
        # the score of the first example, as S1.1.2 gives it
        self.assertIn("The score gates nothing: in the first example of S1.1.3 it is 0.306, and the test runs.", self.flat_score)
        self.assertEqual(answers[12]["confidence_score"], 0.306)
        # the answer gives the severity after the rules and does not say that it was lowered
        self.assertIn("The answer gives the severity after them and does not say that a severity was lowered; version 1.2.0 wrote each adjustment "
                      "into the report. What a reader sees is the size of the smallest group, in the message of a normality finding.", self.flat_rules)
        # (the images of the answer are left out of the search: they are letters and digits by the thousand)
        whole = json.dumps({key: value for key, value in answers[40].items() if key != "visual_evidence"}).lower()
        self.assertIn('"severity": "warning"', whole)
        for word in ("downgrad", "lowered", "context_adjust", "clt", "central limit", "adjusted from"):
            self.assertNotIn(word, whole, word)
        self.assertNotIn("context_adjustments_applied", answers[40])
        self.assertIn("smallest n = 40", found[40]["message"])
        self.assertIn("smallest n = 12", found[12]["message"])
