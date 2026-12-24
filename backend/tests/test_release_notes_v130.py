"""The release notes of version 1.3.0 say what the code returns.

The notes have four parts: the numbers that version 1.2.0 gave wrongly for ordinary data (one line "Fixed:" each),
the changes of a default, what left, and what a caller of the API and a user of the Python client must know. Every
number that a line gives for version 1.3.0 is computed here, through the routes and the engine. What version 1.2.0
gave was computed with the code of that version, which cannot be run from this branch; where SciPy or a formula
gives the same number, it is computed here as well. FIXED names, for each "Fixed:" line, the test that computes its
corrected number; five of them stand in the module of their own change.
"""
import importlib
import json
import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import Resolver404, resolve
from scipy import stats

from core.guardian import procedures as procedures_of_the_registry
from core.guardian import router, scope

ROOT = Path(settings.BASE_DIR).parent
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
KNOWN = ROOT / "KNOWN_ISSUES.md"
SIGNED, INDEPENDENT, ENGINE = "/api/v1/nonparametric/wilcoxon/", "/api/v1/nonparametric/mann-whitney/", "/api/v1/autonomous/cascade/"
SIGN, KRUSKAL, FRIEDMAN = "/api/v1/nonparametric/sign/", "/api/v1/nonparametric/kruskal-wallis/", "/api/v1/nonparametric/friedman/"
CORRELATION, CHI_SQUARE, FISHERS = "/api/v1/stats/correlation/", "/api/v1/categorical/chi-square/independence/", "/api/v1/categorical/fishers/"
T_TEST, ANOVA, REGRESSION, CHECK = "/api/v1/stats/ttest/", "/api/v1/stats/anova/", "/api/v1/stats/regression/", "/api/guardian/check/"
BEFORE = [5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1]
AFTER = [5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4]
HEADINGS = ["Fixed", "Changes of a default", "What left", "For a caller of the API and for a user of the Python client"]

# Each "Fixed:" line by its first words, and the test that computes the corrected number of the line. A name with a
# module before the colon is a test of that module, which reads the line as well.
FIXED = {
    "the signed-rank test of differences that are equal on paper.": "TheRankTestsSectionTest.test_the_seven_pairs",
    "the signed-rank route ranked pairs that do not differ.": "TheRankTestsSectionTest.test_pairs_that_do_not_differ",
    "the signed-rank test of tied differences.": "TheRankTestsSectionTest.test_six_positive_and_fifteen_negative_differences",
    "the Mann-Whitney test of tied values.": "TheRankTestsSectionTest.test_the_two_mann_whitney_examples",
    "the Mann-Whitney test of two groups of 9 to 50 values through the engine.": "TheRankTestsSectionTest.test_the_two_mann_whitney_examples",
    "a one-sided signed-rank request did not follow the direction it names.": "TheRankTestsSectionTest.test_a_one_sided_request",
    "rank tests of values that are equal on paper and not in the machine (0.1 + 0.2 and 0.3).":
        "TheRankTestsSectionTest.test_values_that_are_equal_on_paper",
    "Spearman's p-value of few pairs, and of rows in perfect order.": "TheRankCorrelationsTest.test_few_pairs_and_rows_in_perfect_order",
    "the p-values of both rank correlations with tied values.": "TheRankCorrelationsTest.test_nine_pairs_with_tied_values",
    "Kendall's tau of pairs that are tied in both variables, on `POST /api/v1/stats/correlation/`.":
        "TheRankCorrelationsTest.test_pairs_that_are_tied_in_both_variables",
    "the confidence interval of Kendall's tau could leave the range of a correlation (0.637 to 1.363 for 16 pairs in perfect order).":
        "tests.test_the_interval_of_a_rank_correlation:TheDocumentsNameTheTwoMethodsTest.test_the_release_notes_say_what_version_1_2_0_answered",
    "the chi-square test of a 2 x 2 table had two p-values: the engine applied Yates' continuity correction without saying so.":
        "TheChiSquareTestOfATwoByTwoTableTest.test_the_table_of_the_line",
    'the two chi-square routes answered `"independence": true` and `"random_sampling": true` under `assumptions_met` for every table, '
    "although nothing checks either.":
        "tests.test_an_assumption_that_nothing_checks_is_not_reported_as_met:NoEntryIsAConstantTest.test_every_entry_that_is_true_or_false_is_computed",
    "a p-value of Fisher's exact test below one in a million came out too large on `POST /api/v1/categorical/fishers/`.":
        "TheFishersRouteSectionTest.test_a_p_value_below_one_in_a_million",
    "the confidence interval of Cohen's d (`effect_size_ci` in the answer of `POST /api/v1/stats/ttest/`) was wrong in every case.":
        "TheIntervalOfCohensDTest.test_the_interval_of_the_line",
    "the engine tested one column against 0 whatever `mu0` the request held.": "TheEngineTestsAgainstTheNullValueTest.test_the_ten_values",
    "`POST /api/v1/nonparametric/friedman/` read conditions that were sent as `groups` as subjects.":
        "TheFriedmanRouteSectionTest.test_the_conditions_sent_as_groups",
    "the Friedman test of `/modules/nonparametric-real` left out a subject with a value of 0.":
        "tests.test_the_friedman_page_keeps_a_value_of_zero:TheFriedmanPageKeepsAValueOfZeroTest.test_the_two_answers_that_the_release_notes_quote",
    "in the analysis hub, a group coded 0 was counted with the rows whose group cell is empty.":
        "tests.test_the_hub_reads_a_zero_as_a_value:TheHubReadsAZeroAsAValueTest.test_the_two_examples_of_the_release_notes",
    "the p-value of the F test of a regression was 0 when it lay below about 1e-16.": "TheFTestOfARegressionTest.test_the_twelve_rows",
    "Guardian's check of normality for a regression tested a column, not the residuals.":
        "tests.test_the_checks_of_a_regression_beside_r:TheTextsSayWhatWasRunTest.test_the_release_notes_give_the_numbers_of_mtcars",
    "the manuscript check recomputed Student's t-test for a sentence that reports Welch's or a paired t-test with whole degrees of freedom.":
        "TheTTestOfASentenceSectionTest.test_the_sentence_that_names_welchs_t_test",
}


def local(name):
    return override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                             CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": f"notes-{name}"}})


def flat(text):
    return " ".join(text.split())


def part(heading):
    """One part of the notes, from its heading to the next heading of its rank, on one line."""
    text = NOTES.read_text(encoding="utf-8")
    mark = "#" * (2 if heading in HEADINGS else 3)
    start = text.index(f"\n{mark} {heading}\n")
    following = [text.find(f"\n{'#' * rank} ", start + 1) for rank in range(2, len(mark) + 1)]
    return flat(text[start:min([at for at in following if at >= 0] or [len(text)])])


class Posts(TestCase):
    def setUp(self):
        self.fixed, self.defaults, self.left, self.caller = (part(heading) for heading in HEADINGS)

    def post(self, url, body, status=200):
        response = self.client.post(url, json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, status, (url, response.content[:300]))
        return response.json()

    def route(self, url, **body):
        return self.post(url, body)["high_precision_result"]

    def engine(self, test, data, **declared):
        return self.post(ENGINE, dict(test=test, data=data, outcome_type="continuous", **declared))["result"]


class TheFormOfTheNotesTest(TestCase):
    def setUp(self):
        self.text = NOTES.read_text(encoding="utf-8")

    def test_the_four_parts(self):
        self.assertEqual(re.findall(r"^## (.+)$", self.text, re.M), HEADINGS)
        self.assertEqual(re.findall(r"^### (.+)$", self.text, re.M),
                         ["The tests that the profile of an upload suggests", "The unit of analysis", "The columns of a regression",
                          "Routes that ask Guardian before they compute", 'Answers that say "not assessed by Guardian"',
                          "The two tools for manuscripts", "The checks of the assumptions in the answer of four routes",
                          "Texts of answers that were written again", "The Python client"])

    def test_every_line_of_the_first_part_is_a_number_that_was_wrong_and_a_test_computes_it(self):
        start = self.text.index("\n## Fixed\n")
        lines = [flat(line) for line in ("\n" + self.text[start:self.text.index("\n## ", start + 1)]).split("\n- ")[1:]]
        self.assertEqual(len(lines), len(FIXED))
        for line, (first_words, held_by) in zip(lines, FIXED.items()):
            self.assertTrue(line.startswith("Fixed: " + first_words), line[:90])
            module, _, name = held_by.rpartition(":")
            case, method = name.split(".")
            holder = getattr(importlib.import_module(module), case) if module else globals()[case]
            self.assertTrue(callable(getattr(holder, method)), held_by)

    def test_the_words_it_does_not_use(self):
        self.assertNotIn(chr(8212), self.text)                # no em dash
        for word in ("reviewer", "journal", "revision", "this branch", "audit"):
            self.assertNotIn(word, self.text.lower(), word)
        self.assertLessEqual(len(self.text.splitlines()), 272)            # 260 until the part on the checks of four routes; 270 until the field "precision" and the receipt


@local("rank-tests")
class TheRankTestsSectionTest(Posts):
    def both(self, first, second):
        """The p-value and the method of a signed-rank test, from the route and from the engine."""
        route = self.route(SIGNED, x=first, y=second)
        engine = self.engine("wilcoxon_signed_rank", {"a": first, "b": second}, matched=True)
        return (float(route["p_value"]), route["p_value_method"]), (engine["p_value"], engine["additional"]["method"])

    def test_the_seven_pairs(self):
        self.assertIn("(before 5.1, 6.3, 7.2, 4.4, 8.0, 5.5, 6.1; after 5.4, 6.0, 7.5, 4.7, 8.3, 5.2, 6.4)", self.fixed)
        for scale in (1, 10):
            first, second = [round(v * scale, 6) for v in BEFORE], [round(v * scale, 6) for v in AFTER]
            for p, method in self.both(first, second):
                self.assertEqual(method, "exact, given the ties")
                self.assertIn(f"got p = 0.15625 from the route and 0.171875 from the engine; both return {p} in every unit.", self.fixed)

    def test_pairs_that_do_not_differ(self):
        nine = self.route(SIGNED, x=[3] * 9 + [1, 2, 3, 4, 5], y=[3] * 9 + [2, 4, 6, 8, 10])
        self.assertEqual(nine["p_value_method"], "exact")
        self.assertIn(f"Nine pairs that do not differ and five that rise got p = 0.000122 and get {float(nine['p_value'])}.", self.fixed)

    def test_six_positive_and_fifteen_negative_differences(self):
        from tests import rank_counts

        differences = [1.5] * 6 + [-1.5] * 15
        base = [20.0 + 2.0 * i for i in range(21)]
        first = [b + d for b, d in zip(base, differences)]
        # what the two did in version 1.2.0: the engine took SciPy's normal approximation; the route read the statistic, 66,
        # from the distribution of 21 untied ranks (here: the ranks 1 to 11 positive, which sum to 66)
        approximate = float(stats.wilcoxon(differences, method="approx").pvalue)
        lower, _ = rank_counts.signed_rank_tails([float(r) if r <= 11 else -float(r) for r in range(1, 22)])
        for p, method in self.both(first, base):
            self.assertEqual(method, "exact, given the ties")
            self.assertIn(f"Six positive and fifteen negative differences of one size got p = {float(2 * lower):.4f} from the route and "
                          f"{approximate:.4f} from the engine; both return {p:.4f} now.", self.fixed)
            self.assertGreater(p, 0.05)
        self.assertLess(approximate, 0.05)

    def test_the_two_mann_whitney_examples(self):
        tied = self.route(INDEPENDENT, group1=[1, 1, 2], group2=[3, 3, 3, 4])
        self.assertEqual(tied["p_value_method"], "exact, given the ties")
        self.assertIn(f"[1, 1, 2] against [3, 3, 3, 4] got 0.0416 from the Mann-Whitney route and gets {float(tied['p_value']):.4f}.", self.fixed)
        x, y = [float(i) for i in range(1, 11)], [float(i) + 0.5 for i in range(11, 21)]
        route = self.route(INDEPENDENT, group1=x, group2=y)
        engine = self.engine("mann_whitney_u", {"a": x, "b": y}, declared_independent=True)
        self.assertEqual((route["p_value_method"], engine["additional"]["method"]), ("exact", "exact"))
        self.assertEqual(float(route["p_value"]), engine["p_value"])
        # what the engine of version 1.2.0 returned: SciPy's own choice for two untied groups of ten, the normal approximation
        before = float(stats.mannwhitneyu(x, y, alternative="two-sided", method="asymptotic").pvalue)
        self.assertIn(f"Ten values against ten without overlap and without ties got {before:.5f}; they get {engine['p_value']:.6f}, as "
                      "from the route.", self.fixed)

    def test_a_one_sided_request(self):
        low = [10.1, 11.4, 9.8, 12.3, 10.9, 11.7, 9.5, 12.8, 10.4, 11.1]
        high = [11.2, 12.7, 11.3, 14.0, 12.8, 13.8, 11.8, 15.3, 13.1, 14.0]
        greater = self.route(SIGNED, x=high, y=low, alternative="greater")
        self.assertEqual(float(greater["p_value"]), 1 / 2 ** 10)
        self.assertIn(f'"greater" returned p = 1; it returns {float(greater["p_value"]):.5f}.', self.fixed)

    def test_values_that_are_equal_on_paper(self):
        from tests import test_values_as_on_paper_whole_numbers_and_linearity as paper

        self.assertNotEqual(0.1 + 0.2, 0.3)
        # version 1.2.0 ranked the doubles: the test of SciPy on the values as they were computed is what it answered
        before = stats.kruskal(*paper.COMPUTED)
        for groups in (paper.COMPUTED, paper.TENTHS):
            now = self.post(KRUSKAL, {"groups": groups})["results"]
            self.assertIn("The groups 0.3 (as 0.1 + 0.2), 0.5, 0.9, 1.3, 1.7; 0.3, 0.7, 1.1, 1.5, 1.9; and 0.2, 0.6, 1.0, 1.4, 2.5 got "
                          f"H = {before.statistic:.2f} (p = {before.pvalue:.3f}) from the Kruskal-Wallis test and get "
                          f"H = {float(now['test_statistic']):.3f} (p = {float(now['p_value']):.3f}).", self.fixed)
        before = stats.mannwhitneyu(paper.COMPUTED[0], paper.COMPUTED[1])
        for groups in (paper.COMPUTED, paper.TENTHS):
            now = self.post(INDEPENDENT, {"group1": groups[0], "group2": groups[1]})["results"]
            self.assertIn(f"The first two of them got U = {before.statistic:g} (p = {before.pvalue:.3f}) from the Mann-Whitney route and get "
                          f"U = {float(now['test_statistic']):g} (p = {float(now['p_value']):.3f}).", self.fixed)

    def test_the_sizes_of_the_exact_p_values(self):
        self.assertEqual((router.SIGNED_RANK_EXACT_UP_TO, router.MANN_WHITNEY_EXACT_BOTH_UP_TO, router.MANN_WHITNEY_EXACT_SMALLER_UP_TO,
                          router.MANN_WHITNEY_EXACT_LARGER_UP_TO), (500, 50, 8, 1000))
        self.assertIn("reports an exact p-value for up to 500 non-zero differences, and the Mann-Whitney test when both groups have at "
                      "most 50 values, or the smaller at most 8 and the larger at most 1,000.", self.defaults)
        self.assertIn("Every answer names its method (`p_value_method`, or `additional.method` in an answer of the engine).", self.defaults)

    def test_the_options_that_are_refused(self):
        self.assertIn('`zero_method` "pratt" or "zsplit", `correction` true and `use_continuity` false on the two rank-test routes;',
                      self.left)
        for url, body in ((SIGNED, dict(x=BEFORE, y=AFTER, zero_method="pratt")), (SIGNED, dict(x=BEFORE, y=AFTER, zero_method="zsplit")),
                          (SIGNED, dict(x=BEFORE, y=AFTER, correction=True)),
                          (INDEPENDENT, dict(group1=[1, 1, 2], group2=[3, 3, 3, 4], use_continuity=False))):
            self.post(url, body, status=400)


@local("rank-correlations")
class TheRankCorrelationsTest(Posts):
    def of(self, method, x, y):
        result = self.post(CORRELATION, {"x": x, "y": y, "method": method})["high_precision_result"]
        return float(result["correlation_coefficient"]), float(result["p_value"]), result["p_value_method"]

    def test_few_pairs_and_rows_in_perfect_order(self):
        four = self.of("spearman", [1, 2, 3, 4], [2.1, 3.9, 6.2, 8.1])
        x, y = [1.0, 2.0, 3.0, 4.0, 5.0], [2.0, 1.0, 3.0, 4.0, 5.0]
        five = self.of("spearman", x, y)
        self.assertEqual((four[2], five[2], f"{five[0]:.1f}"), ("exact", "exact", "0.9"))
        # version 1.2.0 took SciPy's p-value, from the t distribution at every size
        self.assertEqual(float(stats.spearmanr([1, 2, 3, 4], [2.1, 3.9, 6.2, 8.1]).pvalue), 0.0)
        self.assertIn(f"Four pairs in perfect order got p = 0 and get {four[1]:.4f}; five pairs with rho = 0.9 (x 1 to 5; y 2, 1, 3, 4, 5) "
                      f"got {float(stats.spearmanr(x, y).pvalue):.4f} and get {five[1]:.4f}.", self.fixed)
        self.assertIn("Both rank correlations are counted for 3 to 9 pairs.", self.defaults)

    def test_nine_pairs_with_tied_values(self):
        x, y = [1, 2, 2, 4, 5, 6, 7, 8, 9], [2, 1, 4, 3, 6, 6, 9, 7, 8]
        spearman, kendall = self.of("spearman", x, y), self.of("kendall", x, y)
        self.assertEqual((spearman[2], kendall[2]), ("exact, given the ties", "exact, given the ties"))
        self.assertIn(f"Nine pairs (x 1, 2, 2, 4, 5, 6, 7, 8, 9; y 2, 1, 4, 3, 6, 6, 9, 7, 8) got {float(stats.spearmanr(x, y).pvalue):.5f} "
                      f"from Spearman's test and {float(stats.kendalltau(x, y).pvalue):.5f} from Kendall's; they get {spearman[1]:.5f} and "
                      f"{kendall[1]:.5f}.", self.fixed)

    def test_pairs_that_are_tied_in_both_variables(self):
        ten = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
        tau, p, method = self.of("kendall", ten, ten)
        self.assertEqual((tau, method, float(stats.kendalltau(ten, ten)[0])), (1.0, "exact, given the ties", 1.0))
        # version 1.2.0 divided by all 45 pairs of rows, where 20 of them are tied in both variables
        self.assertIn(f"Ten pairs of two values each, five and five, in full agreement got tau = {25 / 45:.2f}; tau-b is 1, and the route "
                      f"returns 1 (p = {p:.4f}).", self.fixed)


@local("chi-square")
class TheChiSquareTestOfATwoByTwoTableTest(Posts):
    TABLE = [[30, 20], [25, 35]]

    def test_the_table_of_the_line(self):
        engine = self.post(ENGINE, {"test": "chi_square_independence", "data": {"observed": self.TABLE}, "declared_independent": True})["result"]
        route = self.post(CHI_SQUARE, {"contingency_table": self.TABLE})["results"]
        self.assertEqual(f"{engine['p_value']:.4f}", f"{float(route['p_value']):.4f}")
        # what the engine of version 1.2.0 answered: SciPy's test, which applies the correction unless it is told not to
        corrected = float(stats.chi2_contingency(self.TABLE)[1])
        self.assertIn(f"For the table [[30, 20], [25, 35]] the engine answered p = {corrected:.4f}; it answers {engine['p_value']:.4f}, as "
                      "`POST /api/v1/categorical/chi-square/independence/` does.", self.fixed)
        self.assertEqual({engine["additional"]["method"], route["method"]}, {"Pearson's chi-square, no continuity correction"})
        asked = self.post(CHI_SQUARE, {"contingency_table": self.TABLE, "yates_correction": True})["results"]
        self.assertEqual(f"{float(asked['p_value']):.4f}", f"{corrected:.4f}")


@local("fishers")
class TheFishersRouteSectionTest(Posts):
    def test_a_p_value_below_one_in_a_million(self):
        from tests import test_fishers_route_asks_guardian_first as route

        far = [[30, 2], [3, 40]]
        now = self.post(FISHERS, {"table": far})["results"]["p_value"]
        self.assertEqual(f"{float(now):.1e}", f"{float(route.counted_as_a_fraction(far)):.1e}")
        self.assertEqual(len(Decimal(now).as_tuple().digits), 50)
        self.assertIn(f"The table [[30, 2], [3, 40]] got p = {float(route.as_version_1_2_0_computed(far)):.1e} and gets {float(now):.1e}.",
                      self.fixed)


class TheIntervalOfCohensDTest(Posts):
    def test_the_interval_of_the_line(self):
        from core.effect_sizes import EffectSizeCalculator
        from tests.test_the_interval_of_cohens_d import by_bisection

        low, high = EffectSizeCalculator()._noncentral_t_ci(0.511, 100, 100, 0.95)
        self.assertIn(f"For d = 0.511 and two groups of 100 it was -0.205 to 0.552; it is {low:.3f} to {high:.3f}.", self.fixed)
        # the interval of the noncentral t distribution, by a search of its own on SciPy's distribution function
        for ours, searched in zip((low, high), by_bisection(0.511, 100, 100)):
            self.assertAlmostEqual(ours, searched, places=7)


@local("null-value")
class TheEngineTestsAgainstTheNullValueTest(Posts):
    COLUMN = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.6]

    def test_the_ten_values(self):
        answer = self.post(ENGINE, {"test": "one_sample_t", "data": [self.COLUMN], "mu0": 5})
        against_zero, against_five = stats.ttest_1samp(self.COLUMN, 0.0), stats.ttest_1samp(self.COLUMN, 5.0)
        self.assertAlmostEqual(answer["result"]["statistic"], float(against_five.statistic), places=9)
        self.assertEqual(answer["null_value"], 5.0)
        self.assertIn('The ten values 5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.6 with `"test": "one_sample_t"` and `"mu0": 5` got '
                      f"t = {against_zero.statistic:.2f}; they get t = {answer['result']['statistic']:.3f}, "
                      f"p = {answer['result']['p_value']:.4f}, and `null_value` says what was tested against.", self.fixed)


@local("friedman")
class TheFriedmanRouteSectionTest(Posts):
    def test_the_conditions_sent_as_groups(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        said = lambda statistic, p: f"chi-square = {statistic:.2f}, p = {p:.4f}"                    # noqa: E731
        self.assertEqual((len(route.CONDITIONS), len(route.SUBJECTS)), (3, 6))
        # version 1.2.0 read every matrix as one row per subject: the test of the conditions read the other way
        the_other_way = said(*route.friedman_of_rows(route.CONDITIONS))
        for body in ({"groups": route.CONDITIONS}, {"measurements": route.SUBJECTS}):
            results = self.post(FRIEDMAN, body)["results"]
            now = said(float(results["test_statistic"]), float(results["p_value"]))
            self.assertIn(f"Three conditions on six subjects got {the_other_way}, the test of six conditions on three subjects; they get "
                          f"{now}.", self.fixed)

    def test_the_two_fields_and_the_one_that_is_refused(self):
        from tests import test_the_friedman_route_asks_guardian_first as route

        self.assertIn("The Friedman route reads `measurements` as one row per subject and `groups` as one list per condition, and `read` "
                      "in the answer says how the request was read.", self.caller)
        self.assertEqual(self.post(FRIEDMAN, {"groups": route.CONDITIONS})["read"], {"field": "groups", "conditions": 3, "subjects": 6})
        self.assertEqual(self.post(FRIEDMAN, {"measurements": route.SUBJECTS})["read"]["field"], "measurements")
        self.assertIn("and the field `data` on the Friedman route.", self.left)
        self.post(FRIEDMAN, {"data": route.SUBJECTS}, status=400)
        self.post(FRIEDMAN, {"measurements": route.SUBJECTS, "groups": route.CONDITIONS}, status=400)


@local("regression")
class TheFTestOfARegressionTest(Posts):
    X = list(range(1, 13))
    Y = [2.1, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1, 18.0, 20.2, 22.1, 23.9]

    def test_the_twelve_rows(self):
        from scipy import special

        answer = self.post(REGRESSION, {"type": "simple_linear", "X": self.X, "y": self.Y})
        f, p_value = float(answer["statistics"]["f_statistic"]), float(answer["statistics"]["f_p_value"])
        self.assertIn("For x = 1, 2, ..., 12 and y = " + ", ".join(str(v) for v in self.Y) + f" the answer gave F = {f:.1f} on 1 and 10 "
                      f"degrees of freedom with `f_p_value` 0. It gives {p_value:.1e} now.", self.fixed)
        # with one predictor it is the p-value of the slope
        self.assertAlmostEqual(p_value, float(answer["p_values"]["X1"]), delta=1e-12 * p_value)
        # what the line says the answer gave: one minus the distribution function, in double precision
        self.assertEqual(1 - special.betainc(0.5, 5.0, f / (f + 10)), 0.0)


class TheTTestOfASentenceSectionTest(Posts):
    def test_the_sentence_that_names_welchs_t_test(self):
        from core.manuscript.verify_pipeline import verify_manuscript
        from tests import test_the_words_of_the_sentence_decide_the_t_test as rule

        degrees, statistic = f"{rule.WELCH.df:.0f}", f"{rule.WELCH.statistic:.2f}"
        then, recomputed, reproduced = rule.as_version_120_recomputed(degrees, statistic, rule.CONTROL, rule.TREATED)
        self.assertEqual((then, reproduced, len(rule.CONTROL), len(rule.TREATED)), ("Student's t-test", False, 8, 14))
        self.assertIn(f'For two groups of 8 and 14 values, "Welch\'s t-test" and "t({degrees}) = {statistic}" were compared with '
                      f"t = {recomputed:.2f} and called DISCREPANT; the verdict is VERIFIED.", self.fixed)
        sentence = f"Welch's t-test showed that the score differed by group, t({degrees}) = {statistic}, p < .001."
        (verdict,) = verify_manuscript(sentence, dataframe=rule.UNEQUAL).claim_verdicts
        self.assertEqual((verdict.verdict.name, verdict.recomputed_test, verdict.test_determined_by), ("VERIFIED", "welch_t", "words"))
        # and a paired t-test is recomputed as a paired t-test
        paired = f"A paired t-test showed that the score differed by time, {rule.printed(rule.PAIR)}."
        (verdict,) = verify_manuscript(paired, dataframe=rule.PAIRED).claim_verdicts
        self.assertEqual((verdict.verdict.name, verdict.recomputed_test), ("VERIFIED", "paired_t"))


@local("defaults")
class ChangesOfADefaultSectionTest(Posts):
    """The part on the changes of a default. What version 1.3.0 answers is computed here through the routes. Version
    1.2.0 answered a request that named no test with the test that pools the variances; that test is computed here by
    SciPy."""

    FIRST = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0]
    BETWEEN = [5.6, 5.9, 6.4, 5.2, 6.1, 5.8, 6.6, 5.4]
    LAST = [7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0]
    CONDITIONS = [[12.1, 9.4, 14.2, 11.0, 13.3, 10.2, 12.8, 9.9], [13.0, 10.1, 14.9, 11.8, 14.4, 10.9, 13.1, 10.8],
                  [19.5, 9.0, 22.4, 11.2, 25.1, 10.4, 16.0, 8.1]]

    def _t(self, **more):
        answer = self.post(T_TEST, dict({"test_type": "two_sample", "data1": self.FIRST, "data2": self.LAST}, **more))
        return answer["test_name"], float(answer["high_precision_result"]["df"]), float(answer["high_precision_result"]["p_value"])

    def _f(self, **more):
        answer = self.post(ANOVA, dict({"groups": [self.FIRST, self.BETWEEN, self.LAST]}, **more))
        result = answer["high_precision_result"]
        return answer["test_name"], f"F({result['df_between']}, {float(result['df_within']):.2f}) = {float(result['f_statistic']):.2f}", float(result["p_value"])

    def test_the_t_test_route(self):
        name, df, p = self._t()
        self.assertEqual((name, self._t(equal_var=False)), ("Welch's t-test", (name, df, p)))
        pooled = stats.ttest_ind(self.FIRST, self.LAST, equal_var=True)
        self.assertIn("Two samples of eight values (5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0 and 7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0) got "
                      f"p = {pooled.pvalue:.7f} with {pooled.df:.0f} degrees of freedom and get p = {p:.6f} with {df:.2f}.", self.defaults)
        # Student's t-test is computed when the request asks for equal variances
        self.assertIn('unless it is asked for equal variances** (`"equal_var": true`)', self.defaults)
        name, df, p = self._t(equal_var=True)
        self.assertEqual((name, df), ("Student's t-test (equal variances)", 14.0))
        self.assertAlmostEqual(p, float(pooled.pvalue), places=12)

    def test_the_anova_route(self):
        asked = ({}, {"anova_type": "one_way"}, {"anova_type": "welch_anova"}, {"anova_type": "one_way_anova"})
        shown = {sent.get("anova_type"): self._f(**sent) for sent in asked}
        self.assertEqual({key: value[0] for key, value in shown.items()},
                         {None: "Welch's ANOVA", "one_way": "Welch's ANOVA", "welch_anova": "Welch's ANOVA",
                          "one_way_anova": "One-way ANOVA (equal variances)"})
        self.assertEqual((shown[None], shown["welch_anova"]), (shown["one_way"], shown["one_way"]))
        self.assertIn('`"anova_type": "one_way_anova"` for the classical one-way F test, `"welch_anova"` for Welch\'s.', self.defaults)
        # the classical test by SciPy: what version 1.2.0 answered a one-way request, and each of the two names
        pooled = stats.f_oneway(self.FIRST, self.BETWEEN, self.LAST)
        _name, welch, p = shown["one_way"]
        self.assertIn(f"got F(2, 21) = {pooled.statistic:.2f}, p = {pooled.pvalue:.7f} and gets {welch}, p = {p:.5f}.", self.defaults)
        self.assertEqual(shown["one_way_anova"][1], f"F(2, 21.00) = {pooled.statistic:.2f}")
        # a post-hoc test runs only when the request names one
        self.assertIn("A post-hoc test runs only when the request names one.", self.defaults)
        groups = [self.FIRST, self.BETWEEN, self.LAST]
        self.assertFalse(self.post(ANOVA, {"groups": groups}).get("post_hoc_results"))
        self.assertTrue(self.post(ANOVA, {"groups": groups, "post_hoc": "games_howell"})["post_hoc_results"])

    def test_the_repeated_measures_anova(self):
        for unit in (1, 0.01, 100):
            answer = self.post(ANOVA, {"anova_type": "repeated_measures", "groups": [[v * unit for v in c] for c in self.CONDITIONS]})
            result = answer["high_precision_result"]
            self.assertEqual(result["p_value_method"], "Greenhouse-Geisser corrected")
            self.assertIn("(12.1, 9.4, 14.2, 11.0, 13.3, 10.2, 12.8, 9.9; then 13.0, 10.1, 14.9, 11.8, 14.4, 10.9, 13.1, 10.8; then 19.5, 9.0, "
                          f"22.4, 11.2, 25.1, 10.4, 16.0, 8.1) got `p_value` {result['p_value_without_correction']:.4f} and get "
                          f"{result['p_value']:.4f}.", self.defaults)
        # what left the answer, and the key that has another name
        self.assertIn("Gone from the answer: `sphericity`, `recommended_p_value` and `recommended_p_basis`. The key "
                      "`partial_eta_squared` held the generalized eta-squared, and is called `generalized_eta_squared` now.", self.left)
        for gone in ("sphericity", "recommended_p_value", "recommended_p_basis", "partial_eta_squared"):
            self.assertNotIn(gone, result)
        self.assertIn("generalized_eta_squared", result)

    def test_a_value_that_lies_far_from_the_others(self):
        import numpy as np

        from tests import test_a_value_that_lies_far_from_the_others_is_a_warning as far

        self.assertIn("**A value that lies far from the others is a warning, and stops no test.** In version 1.2.0 one such value in a "
                      "group of fewer than 10 values stopped Guardian's check.", self.defaults)
        answer = self.post(CHECK, {"test_type": "welch_t", "data": [far.FAR_1, far.FAR_2], "declared_independent": True})
        self.assertTrue(answer["can_proceed"])
        self.assertIn("One value lies far from the others in group 1: 9.8", json.dumps(answer))
        # the rule of version 1.2.0, which the code still holds for another route: one value of six is more than 10%
        graded = far.OutlierDetector().validate([np.array(far.FAR_1)])
        self.assertEqual((graded["severity"], len(far.FAR_1)), ("critical", 6))


class TheRoutesThatAreGoneTest(Posts):
    """The part "What left": each address it names has no route, and each it says stays has one."""

    def gone(self, address):
        with self.assertRaises(Resolver404):
            resolve(address)

    def test_the_question_route(self):
        from api.v1.autonomous_views import THE_QUESTION_IS_NOT_READ

        self.assertIn("`POST /api/v1/autonomous/query/` reads no question: every request is answered with status 501 and one sentence",
                      self.left)
        answer = self.post("/api/v1/autonomous/query/", {"query": "Is there a difference?", "data": [{"a": 1.0}, {"a": 2.0}]}, status=501)
        self.assertEqual(answer, {"error": THE_QUESTION_IS_NOT_READ})

    def test_the_test_for_every_gene(self):
        self.assertIn("`POST /api/v1/genomics/differential-expression/` and `POST /api/v1/genomics/volcano-plot/` are gone.", self.left)
        for address in ("/api/v1/genomics/differential-expression/", "/api/v1/genomics/volcano-plot/"):
            self.gone(address)
            self.assertEqual(self.client.post(address, "{}", content_type="application/json").status_code, 404)
        from core.services.genomics import count_models

        self.assertIn("`POST /api/v1/genomics/count-models/`, which fits edgeR, DESeq2 or limma-voom.", self.left)
        resolve("/api/v1/genomics/count-models/")
        self.assertEqual(sorted(count_models.ENGINES), ["deseq2", "edger_ql", "limma_voom"])

    def test_the_six_sets_of_routes_of_quality_control(self):
        for name in ("control-charts", "process-capability", "acceptance-sampling", "msa", "economic-design", "spc-implementation"):
            self.assertIn(f"`/api/v1/sqc-analysis/{name}/`", self.left)
            for address in (f"/api/v1/sqc-analysis/{name}/", f"/api/v1/sqc-analysis/{name}/1/"):
                self.gone(address)
        for action in ("economic-design/calculate_roi/", "economic-design/compare_alternatives/",
                       "economic-design/cost_of_quality/", "spc-implementation/industry_recommendations/"):
            self.assertIn(f"`{action}`", self.left)
            self.gone("/api/v1/sqc-analysis/" + action)
        self.assertIn("A caller of one of those four has no replacement.", self.left)
        for stays in ("quick-control-chart/", "quick-capability/", "quick-sampling/", "quick-msa/", "simulation/", "demo/"):
            self.assertIn(f"`{stays}`", self.left)
            resolve("/api/v1/sqc-analysis/" + stays)

    def test_the_routes_that_recommended_a_test(self):
        for address in ("/api/v1/stats/recommend/", "/api/test-recommender/recommend/", "/api/test-recommender/check-assumptions/",
                        "/api/test-recommender/run-test/", "/api/test-recommender/upload-data/"):
            self.assertIn(f"`POST {address}`", self.left)
            self.gone(address)
        self.assertIn('Such a request is answered 400 now: "This route does not choose a correlation method from the data."', self.left)
        answer = self.post(CORRELATION, {"x": [1, 2, 3, 4, 5], "y": [2, 1, 4, 3, 5], "options": {"auto_select": True}}, status=400)
        self.assertIn("This route does not choose a correlation method from the data.", json.dumps(answer))

    def test_the_names_that_are_refused(self):
        groups = [ChangesOfADefaultSectionTest.FIRST, ChangesOfADefaultSectionTest.BETWEEN, ChangesOfADefaultSectionTest.LAST]
        self.assertIn("the post-hoc tests `dunnett`, `sidak`, `holm` and `lsd`; an `anova_type` that the route does not know;", self.left)
        for name in ("dunnett", "sidak", "holm", "lsd"):
            self.post(ANOVA, {"groups": groups, "post_hoc": name}, status=400)
        self.post(ANOVA, {"groups": groups, "anova_type": "welch"}, status=400)

    def test_the_advice_to_run_another_test(self):
        self.assertIn("`recommendations` in the answers of the t-test route and the ANOVA route no longer tells a caller to run another "
                      "test after a check of normality, of equal variances or for outliers.", self.left)
        views = (ROOT / "backend/api/v1/views.py").read_text(encoding="utf-8")
        for sentence in ("Data may not be normally distributed. Consider the Mann-Whitney U test.",
                         "Normality assumption violated. Consider the Kruskal-Wallis test.",
                         "Homogeneity of variances violated. Consider Welch's ANOVA.", "Variances appear unequal. Welch's t-test is recommended.",
                         "Outliers detected. Consider robust alternatives or a transformation."):
            self.assertNotIn(sentence, views)
        skewed = [0.4, 0.5, 0.7, 0.9, 1.1, 1.4, 1.8, 2.6, 4.1, 7.5, 15.0, 41.0]
        even = [3.6, 3.9, 4.1, 4.2, 4.4, 4.5, 4.7, 4.8, 5.0, 5.3, 5.6, 6.0]
        check = {"options": {"check_assumptions": True}}
        self.assertEqual(self.post(T_TEST, dict(check, test_type="two_sample", data1=skewed, data2=even))["recommendations"], [])
        self.assertEqual(self.post(ANOVA, dict(check, groups=[skewed, even, [v + 1 for v in skewed]]))["recommendations"], [])


@local("units")
class TheUnitOfAnalysisSectionTest(Posts):
    """The part on the unit of analysis: what the check and the engine's route answer for what a request declares."""

    A = [5.1, 4.8, 6.0, 5.5, 4.9, 5.7]
    B = [5.9, 5.6, 6.9, 6.1, 5.8, 6.6]
    SIX = ["m1", "m2", "m3", "m4", "m5", "m6"]

    def setUp(self):
        super().setUp()
        self.section = part("The unit of analysis")

    def _check(self, test, status=200, **declared):
        return self.post(CHECK, dict({"test_type": test, "data": [self.A, self.B]}, **declared), status=status)

    def test_the_four_fields(self):
        from core.guardian.views import YES_NO_FIELDS

        self.assertIn("`POST /api/guardian/check/`, its two exports and `POST /api/v1/autonomous/cascade/` read four fields:", self.section)
        for field in ("unit_ids", "matched", "declared_independent", "outcome_type"):
            self.assertIn(f"- `{field}`:", self.section)
        self.assertTrue({"matched", "declared_independent"} <= set(YES_NO_FIELDS))

    def test_a_request_that_is_stopped_is_answered(self):
        self.assertIn("A test whose design the request contradicts does not run: Welch's t-test on columns that are declared `matched`, "
                      "for one.", self.section)
        self.assertIn('The check answers with `"status": "blocked"`, and the engine\'s route with `"result": null`; `notes` gives the '
                      "reason.", self.section)
        stopped = self._check("welch_t", matched=True)
        self.assertEqual((stopped["status"], stopped["selected"], bool(stopped["notes"])), ("blocked", None, True))
        self.assertEqual(self._check("paired_t", matched=True)["selected"], "paired_t")
        self.assertIsNone(self.post(ENGINE, {"test": "welch_t", "data": [self.A, self.B], "matched": True})["result"])
        # the same identifiers in both columns stop it as well, and the identifiers decide the pairs of a paired test
        self.assertEqual(self._check("welch_t", unit_ids=[self.SIX, self.SIX])["status"], "blocked")
        body = {"test": "paired_t", "outcome_type": "continuous"}
        turned = self.post(ENGINE, dict(body, data=[self.A, self.B[::-1]], unit_ids=[self.SIX, self.SIX[::-1]]))["result"]
        self.assertAlmostEqual(turned["statistic"], float(stats.ttest_rel(self.A, self.B).statistic), places=9)

    def test_a_yes_or_a_no_is_true_or_false(self):
        self.assertIn("`matched` and `declared_independent` hold `true` or `false`, and anything else is answered 400.", self.section)
        for field in ("matched", "declared_independent"):
            for value in ("no", "true", 1, None, [True]):
                self._check("welch_t", status=400, **{field: value})
        self._check("welch_t", status=400, matched=True, declared_independent=True)
        self.assertIn("Identifiers are compared as written (`KNOWN_ISSUES.md`).", self.section)
        self.assertIn("### Identifiers are compared as written", KNOWN.read_text(encoding="utf-8"))


@local("mann-whitney")
class TheMannWhitneyRouteSectionTest(Posts):
    """What the part on the routes that ask Guardian first says, on the Mann-Whitney route."""

    def test_what_the_answer_holds_and_a_request_that_is_stopped(self):
        from tests import test_the_mann_whitney_route_asks_guardian_first as route

        section = part("Routes that ask Guardian before they compute")
        self.assertIn("The answer holds what it held, and with it `procedure`, `test_name` and the decision under `guardian`.", section)
        answer = self.post(INDEPENDENT, {"group1": route.A, "group2": route.B})
        self.assertEqual((answer["procedure"], answer["test_name"]), ("mann_whitney_u", "Mann-Whitney U test"))
        self.assertEqual(answer["guardian"], self.post(CHECK, {"data": [route.A, route.B], "test_type": "mann_whitney_u"}))
        self.assertEqual(sorted(set(answer) - {"procedure", "test_name", "guardian"}),
                         ["high_precision_result", "metadata", "method", "precision", "results", "success"])
        self.assertIn("A request that the decision stops is answered with status 422: `error` holds the sentence of the decision, "
                      "`results` is null and `guardian` holds the decision. Two groups that are declared `matched` are stopped on the "
                      "Mann-Whitney route, for one.", section)
        stopped = self.post(INDEPENDENT, {"group1": route.A, "group2": route.B, "matched": True}, status=422)
        self.assertIn("Request the Wilcoxon signed-rank test, or remove the matched declaration.", stopped["error"])
        self.assertEqual((stopped["results"], stopped["guardian"]["status"]), (None, "blocked"))

    def test_a_missing_value_and_what_is_no_number(self):
        from tests import test_the_mann_whitney_route_asks_guardian_first as route

        section = part("Routes that ask Guardian before they compute")
        self.assertIn("A `null` among the values is a missing value: it is left out, and the decision says so. Anything else in the place "
                      "of a number is answered 400.", section)
        left_out = self.post(INDEPENDENT, {"group1": [route.A[0], None] + route.A[2:], "group2": route.B})
        self.assertEqual((left_out["results"]["sample_sizes"], left_out["guardian"]["notes"][0]),
                         ([5, 6], "1 missing value(s) were removed from group 1"))
        for value in ("9.9", True):
            self.post(INDEPENDENT, {"group1": [route.A[0], value] + route.A[2:], "group2": route.B}, status=400)


@local("kruskal-wallis")
class TheKruskalWallisRouteSectionTest(Posts):
    """The same part, on the five other routes that it names, and its sentence on the 12 significant digits."""

    def test_each_of_the_six_routes_returns_the_decision(self):
        from tests import test_the_kruskal_wallis_route_asks_guardian_first as route

        section = part("Routes that ask Guardian before they compute")
        a, b, c = route.A, route.B, route.C
        requests = {KRUSKAL: ({"groups": [a, b, c]}, "kruskal_wallis"), INDEPENDENT: ({"group1": a, "group2": b}, "mann_whitney_u"),
                    SIGNED: ({"x": a, "y": b}, "wilcoxon_signed_rank"), SIGN: ({"x": a, "y": b}, "sign_test"),
                    FRIEDMAN: ({"groups": [a, b, c]}, "friedman"), FISHERS: ({"table": [[3, 1], [1, 3]]}, "fisher_exact")}
        self.assertEqual(sorted(re.findall(r"`POST (/api/v1/[^`]+)`", section[:section.index("put each request to Guardian first")])),
                         sorted(requests))
        for url, (body, procedure) in requests.items():
            answer = self.post(url, body)
            self.assertEqual(answer["procedure"], procedure, url)
            self.assertIn("status", answer["guardian"], url)
        self.assertIn("(Fisher's route reads `declared_independent` and `alpha`)", section)
        declared = self.post(FISHERS, {"table": [[3, 1], [1, 3]], "declared_independent": True})["guardian"]["status"]
        self.assertEqual((declared, self.post(FISHERS, {"table": [[3, 1], [1, 3]]})["guardian"]["status"]), ("clear", "unverified"))
        # a missing value is left out on the Kruskal-Wallis route as well, and a declared matching stops it
        left_out = self.post(KRUSKAL, {"groups": [route.WITH_A_GAP, b, c]})
        self.assertEqual(left_out["guardian"]["notes"][0], "1 missing value(s) were removed from group 1")
        self.post(KRUSKAL, {"groups": [a, b, c], "matched": True}, status=422)

    def test_values_that_a_rank_test_reads_as_one_value(self):
        section = part("Routes that ask Guardian before they compute")
        self.assertIn("A rank test reads a value as it is written with 12 significant digits. Data that this leaves without variation "
                      "stop the test, with status 422 and a sentence that says so (`KNOWN_ISSUES.md`).", section)
        self.assertIn(f'is answered with status 422 and the sentence "{router.READ_AS_ONE_VALUE}"', flat(KNOWN.read_text(encoding="utf-8")))
        from tests import test_a_rank_test_counts_its_values_as_it_ranks_them as counted

        alike, other = list(counted.ONE_AS_RANKED), list(counted.OTHER)
        self.assertEqual(len(set(router.as_ranked(alike)[0].tolist())), 1)
        for method in ("spearman", "kendall"):
            answer = self.post(CORRELATION, {"x": alike, "y": other, "method": method}, status=422)
            self.assertIn(router.READ_AS_ONE_VALUE, answer["error"])
        answer = self.post(INDEPENDENT, {"group1": alike[:5], "group2": alike[5:]}, status=422)
        self.assertIn(router.READ_AS_ONE_VALUE, answer["error"])


class TheAnswersThatGainedTheStatementTest(Posts):
    """The part 'Answers that say "not assessed by Guardian"' against the list of every route."""

    def setUp(self):
        super().setUp()
        self.section = part('Answers that say "not assessed by Guardian"')

    def test_the_statement_and_the_number_of_procedures(self):
        marker = scope.not_assessed("lmm")["guardian"]
        self.assertIn(f'"guardian": {{"assessed": false, "status": "{marker["status"]}"}}', self.section)
        self.assertIn(f"Guardian has rules for {len(procedures_of_the_registry.REGISTRY)} procedures.", self.section)

    def test_the_analyses_it_names_are_marked(self):
        from tests.test_every_route_is_sorted import MARKED

        analyses = set(MARKED.values())
        for words, analysis in (("power and sample size", "power_analysis"), ("corrections for multiple testing", "multiplicity_correction"),
                                ("analysis of covariance", "ancova"), ("factor analysis", "factor_analysis"),
                                ("principal components", "principal_component_analysis"), ("the fit of a distribution", "distribution_fit"),
                                ("process capability", "process_capability"), ("four routes of quality control", "control_chart"),
                                ("a MANOVA", "manova")):
            self.assertIn(words, self.section)
            self.assertIn(analysis, analyses)
        self.assertEqual(MARKED["api/guardian/transformation/validate/"] is not None, True)
        self.assertIn("the tests of normality before and after a transformation", self.section)

    def test_the_check_answers_the_name_of_such_an_analysis_with_the_statement(self):
        from core.guardian.guardian_core import GuardianCore

        self.assertIn("`POST /api/guardian/check/` answers the name of such an analysis with the statement and nothing else.", self.section)
        names = GuardianCore().names_not_assessed()
        self.assertIn("chi_square_goodness_of_fit", names)
        for name in names:
            answer = self.post(CHECK, {"test_type": name, "data": [[1.0, 2.0, 4.0], [2.0, 5.0, 9.0]]})
            self.assertEqual(set(answer), {"test_type", "guardian"}, name)
            self.assertIs(answer["guardian"]["assessed"], False)


class ThePythonClientSectionTest(Posts):
    def test_the_two_fields_and_the_version_of_the_client_of_the_repository(self):
        section = part("The Python client")
        self.assertIn("`passed` is `true` only where the requested test runs, every one of its assumptions was assessed and none was "
                      "violated; `confidence` is `confidence_score` where the answer has a score.", section)
        a, b = TheUnitOfAnalysisSectionTest.A, TheUnitOfAnalysisSectionTest.B
        declared = self.post(CHECK, {"test_type": "welch_t", "data": [a, b], "declared_independent": True, "outcome_type": "continuous"})
        self.assertEqual((declared["passed"], declared["confidence"]), (True, declared["confidence_score"]))
        self.assertIs(self.post(CHECK, {"test_type": "welch_t", "data": [a, b], "matched": True})["passed"], False)
        self.assertIs(self.post(CHECK, {"test_type": "welch_t", "data": [a, b]})["passed"], False)       # independence was not assessed
        self.assertIn("The Python client of this repository (`sdk/python`) is version 1.3.0", section)
        self.assertIn('version = "1.3.0"', (ROOT / "sdk/python/pyproject.toml").read_text(encoding="utf-8"))
        self.assertNotIn("def query(", (ROOT / "sdk/python/src/stickforstats/autonomous.py").read_text(encoding="utf-8"))
