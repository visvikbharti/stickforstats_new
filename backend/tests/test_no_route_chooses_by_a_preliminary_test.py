"""
No route chooses the test that runs, or the p-value it reports first, from a preliminary test.

This holds for the 18 procedures of the Guardian registry (``core.guardian.procedures.REGISTRY``).
Each route below gets 500 random requests. Half of the requests carry values that satisfy what the
tests assume: normal values, equal variances, sphericity, expected counts of 5 or more. The other
half violate it: skewed values, unequal variances, a value far from the others, conditions far
from sphericity, sparse tables. In every answer the test that ran is the test the request named,
and the p-value reported first is that test's, computed here another way: from the formula where
the formula is short, by counting where the test is exact, by SciPy's distribution functions
otherwise.

Three things make the comparison mean something. Each test counts how often a preliminary test
(Shapiro-Wilk, Levene, the smallest expected count) rejects in each half, and the halves must
differ. It counts how often the p-value of the test a preliminary test would move to differs from
the one reported, so that an answer cannot pass by two tests agreeing. And a request that names no
test is not held to a test by name: whichever one the route computes, it is the same one in every
request.

THE ONE SUBSTITUTION. The engine (and Guardian's check, which decides for it) computes Fisher's
exact test when a chi-square test is requested on a 2 x 2 table with an expected count under 5: an
exact computation of the same hypothesis. ``TheEngineRouteTest`` holds that it happens there and
nowhere else. A chi-square request on a larger table with an expected count under 1 stops, with
the reason, and nothing is computed in its place.

THE ROUTES. The nineteen that compute a test themselves (the t-tests, the two ANOVA routes, the
correlations, the eight routes of the regression view, five rank tests, two tests on tables), the
engine's route with all 18 procedures, Guardian's check with its JSON export, the question route,
the route of the volcano plot and the three routes of the manuscript check. The
differential-expression route has its 500 requests in
``tests/test_genomics_one_test_for_every_gene.py``. ``EveryRouteOfTheTwoListsHasItsRequestsTest``
reads the two lists of ``tests/test_every_route_is_sorted.py`` and fails for a route that is in
neither table of this module.

THE MANUSCRIPT CHECK takes the test from the sentence of the manuscript. For a t statistic the
words of the sentence decide (Welch, paired, Student's and their like). A sentence without such a
word, as every sentence of this module is, leaves the test open: every t-test that the printed
degrees of freedom allow on the table is recomputed, and the one that reproduces the printed
statistic is named. When more than one reproduces it, the test is "not determined": the claim is
verified by its number and no test is named. No test of normality or of the variances has a part
in it.
"""

import inspect
import json
import math
import re
import sys
from functools import lru_cache
from itertools import combinations, permutations
from unittest import mock

import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import resolve
from scipy import stats

from core.guardian import procedures
from tests.test_repeated_measures_p_value import by_contrasts, not_spherical, spherical

REQUESTS = 500
LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "no-preliminary-test"}}
SETTINGS = dict(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False, CACHES=LOCAL_CACHE)


# ---- the two kinds of data -------------------------------------------------------------------

def kind_of(request):
    return "satisfying" if request % 2 == 0 else "violating"


def groups_of(rng, kind, k):
    """k independent groups of 6 to 15 values."""
    sizes = [int(n) for n in rng.integers(6, 16, k)]
    if kind == "satisfying":
        return [rng.normal(10 + rng.normal(0, 1), 2, n) for n in sizes]
    how = int(rng.integers(3))
    if how == 0:       # skewed
        return [rng.lognormal(1 + 0.4 * i, 1.5, n) for i, n in enumerate(sizes)]
    if how == 1:       # unequal variances
        return [rng.normal(10, 0.1 if i % 2 == 0 else 9, n) for i, n in enumerate(sizes)]
    groups = [rng.normal(10, 1, n) for n in sizes]       # a far value
    groups[0][0] = 500.0
    return groups


def one_sample_of(rng, kind):
    """One column of 6 to 15 values."""
    n = int(rng.integers(6, 16))
    if kind == "satisfying":
        return rng.normal(10, 2, n)
    if rng.integers(2):  # skewed
        return rng.lognormal(1, 1.5, n)
    values = rng.normal(10, 1, n)                         # a far value
    values[0] = 500.0
    return values


def pairs_of(rng, kind):
    """Two columns measured on the same 6 to 15 subjects."""
    n = int(rng.integers(6, 16))
    first = rng.normal(10, 3, n)
    if kind == "satisfying":
        return first, first + rng.normal(0.5, 1, n)
    if rng.integers(2):  # skewed differences
        return first, first + rng.lognormal(0, 1.5, n) - 2.0
    second = first + rng.normal(0.5, 1, n)                # a far difference
    second[0] += 300.0
    return first, second


def conditions_of(rng, kind):
    """3 to 5 conditions measured on the same 6 to 15 subjects."""
    n, k = int(rng.integers(6, 16)), int(rng.integers(3, 6))
    if kind == "satisfying":
        return spherical(rng, n, k)
    if rng.integers(2):
        return not_spherical(rng, n, k)
    subject = rng.normal(0, 2, n)                         # skewed values
    return [subject + rng.lognormal(0.3 * c, 1.5, n) for c in range(k)]


def two_variables(rng, kind):
    """Two variables on 8 to 29 rows. Rows in perfect rank order are drawn again: Spearman's test
    has no finite statistic there, and that is another subject than this module's."""
    while True:
        n = int(rng.integers(8, 30))
        if kind == "satisfying":
            x = rng.normal(0, 1, n)
            y = 0.5 * x + rng.normal(0, 1, n)
        elif rng.integers(2):                             # skewed, and related by a curve
            x = rng.lognormal(0, 1.5, n)
            y = x ** 2 + rng.lognormal(0, 1.5, n)
        else:                                             # a far point
            x = rng.normal(0, 1, n)
            y = 0.5 * x + rng.normal(0, 1, n)
            x[0], y[0] = 40.0, -60.0
        if abs(pearson(ranks(x), ranks(y))[0]) < 1 - 1e-12:
            return x, y


def predictors_and_response(rng, kind, predictors):
    """A response and its predictors on 12 to 24 rows."""
    n = int(rng.integers(12, 25))
    x = rng.normal(0, 1, (n, predictors))
    signal = 1 + x @ rng.normal(0.5, 0.5, predictors)
    if kind == "satisfying":
        return x, signal + rng.normal(0, 1, n)
    how = int(rng.integers(3))
    if how == 0:       # the spread of the errors grows with the first predictor
        return x, signal + rng.normal(0, 1, n) * np.exp(2.0 * x[:, 0])
    if how == 1:       # skewed errors
        return x, signal + rng.lognormal(0, 2.0, n)
    y = signal + rng.normal(0, 1, n)                      # a far value
    y[0] += 80.0
    return x, y


def table_of(rng, kind, shape):
    """Counts: 8 to 39 a cell, or 1 to 4 a cell."""
    return rng.integers(8, 40, shape) if kind == "satisfying" else rng.integers(1, 5, shape)


# ---- what a preliminary test would say ---------------------------------------------------------

def normality_rejected(*columns):
    return any(stats.shapiro(c).pvalue < 0.05 for c in columns)


def variances_rejected(groups):
    return stats.levene(*groups).pvalue < 0.05


# Sphericity has no test in SciPy. The estimate of epsilon that the correction uses stands in for
# one: 1 under sphericity, 1 / (k - 1) at the other end.
FAR_FROM_SPHERICITY = 0.6


def smallest_expected_count(table):
    table = np.asarray(table, float)
    return float((np.outer(table.sum(axis=1), table.sum(axis=0)) / table.sum()).min())


# ---- the tests, computed another way -----------------------------------------------------------

def welch_t(a, b):
    """Statistic, Welch-Satterthwaite degrees of freedom, two-sided p-value: from the formula."""
    va, vb = a.var(ddof=1) / a.size, b.var(ddof=1) / b.size
    t = (a.mean() - b.mean()) / math.sqrt(va + vb)
    df = (va + vb) ** 2 / (va ** 2 / (a.size - 1) + vb ** 2 / (b.size - 1))
    return t, df, 2 * stats.t.sf(abs(t), df)


def student_t(a, b):
    df = a.size + b.size - 2
    pooled = ((a.size - 1) * a.var(ddof=1) + (b.size - 1) * b.var(ddof=1)) / df
    t = (a.mean() - b.mean()) / math.sqrt(pooled * (1 / a.size + 1 / b.size))
    return t, df, 2 * stats.t.sf(abs(t), df)


def one_sample_t(values, mu):
    t = (values.mean() - mu) / (values.std(ddof=1) / math.sqrt(values.size))
    return t, values.size - 1, 2 * stats.t.sf(abs(t), values.size - 1)


def one_way_f(groups):
    """The F test with one within-group variance for all groups."""
    everything = np.concatenate(groups)
    between = sum(g.size * (g.mean() - everything.mean()) ** 2 for g in groups)
    within = sum(((g - g.mean()) ** 2).sum() for g in groups)
    df1, df2 = len(groups) - 1, everything.size - len(groups)
    f = (between / df1) / (within / df2)
    return f, df1, df2, float(stats.f.sf(f, df1, df2))


def welch_f(groups):
    """Welch's ANOVA: each group weighted by its size over its own variance."""
    k = len(groups)
    weights = np.array([g.size / g.var(ddof=1) for g in groups])
    means = np.array([g.mean() for g in groups])
    centre = (weights * means).sum() / weights.sum()
    lam = sum((1 - w / weights.sum()) ** 2 / (g.size - 1) for w, g in zip(weights, groups))
    f = ((weights * (means - centre) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) * lam / (k ** 2 - 1))
    df2 = (k ** 2 - 1) / (3 * lam)
    return f, k - 1, df2, float(stats.f.sf(f, k - 1, df2))


def ranks(values):
    """Ranks of values that are all different."""
    order = np.argsort(values)
    out = np.empty(len(values))
    out[order] = np.arange(1, len(values) + 1)
    return out


def rank_sum_exact(a, b):
    """Two-sided exact p-value of the Mann-Whitney test for values that are all different: every
    way of choosing which ranks belong to the first group is counted."""
    n1, n2 = a.size, b.size
    u = float(ranks(np.concatenate([a, b]))[:n1].sum() - n1 * (n1 + 1) / 2)
    ways = [[0] * (n1 * n2 + 1) for _ in range(n1 + 1)]    # ways[i][s]: i ranks chosen, U equal to s
    ways[0][0] = 1
    for rank in range(1, n1 + n2 + 1):
        for i in range(min(rank, n1), 0, -1):
            add = rank - i                                  # what the i-th smallest chosen rank adds to U
            for s in range(n1 * n2, add - 1, -1):
                ways[i][s] += ways[i - 1][s - add]
    counts = ways[n1]
    low = min(u, n1 * n2 - u)
    return min(1.0, 2 * sum(counts[: int(round(low)) + 1]) / sum(counts))


def signed_rank_exact(differences):
    """Two-sided exact p-value of the Wilcoxon signed-rank test for differences that are all
    different in size and none of them zero: every assignment of signs is counted."""
    n = differences.size
    positive = float(ranks(np.abs(differences))[differences > 0].sum())
    total = n * (n + 1) // 2
    ways = [0] * (total + 1)
    ways[0] = 1
    for rank in range(1, n + 1):
        for s in range(total, rank - 1, -1):
            ways[s] += ways[s - rank]
    low = min(positive, total - positive)
    return min(1.0, 2 * sum(ways[: int(round(low)) + 1]) / 2 ** n)


def sign_exact(differences):
    """Two-sided binomial p-value of the sign test."""
    n, plus = int((differences != 0).sum()), int((differences > 0).sum())
    low = min(plus, n - plus)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(low + 1)) / 2 ** n)


def kruskal_wallis(groups):
    """H from the rank sums, for values that are all different."""
    r = ranks(np.concatenate(groups))
    n, start, total = r.size, 0, 0.0
    for g in groups:
        total += r[start:start + g.size].sum() ** 2 / g.size
        start += g.size
    h = 12 / (n * (n + 1)) * total - 3 * (n + 1)
    return h, float(stats.chi2.sf(h, len(groups) - 1))


def friedman(conditions):
    """The Friedman statistic from the ranks within each subject, for values without ties."""
    table = np.column_stack(conditions)
    n, k = table.shape
    column_sums = np.vstack([ranks(row) for row in table]).sum(axis=0)
    q = 12 / (n * k * (k + 1)) * (column_sums ** 2).sum() - 3 * n * (k + 1)
    return q, float(stats.chi2.sf(q, k - 1))


def pearson(x, y):
    r = float(((x - x.mean()) * (y - y.mean())).sum() / math.sqrt(((x - x.mean()) ** 2).sum() * ((y - y.mean()) ** 2).sum()))
    if 1 - r ** 2 <= 0:                                    # every point on one line: t is infinite
        return r, 0.0
    t = r * math.sqrt((x.size - 2) / (1 - r ** 2))
    return r, 2 * stats.t.sf(abs(t), x.size - 2)


@lru_cache(maxsize=None)
def squared_rank_differences_of_every_ordering(n):
    """For each of the n! orderings of n ranks, the sum of the squared differences to 1 .. n."""
    orderings = np.array(list(permutations(range(n))), dtype=np.int64)
    return ((orderings - np.arange(n)) ** 2).sum(axis=1)


def spearman(x, y):
    """Spearman's rho with its two-sided p-value, for values without ties. Up to 9 rows every
    ordering is counted: twice the smaller share of the orderings at least as far from no relation
    as this one, at most 1. Above that it is Pearson's formula on the ranks with the t
    approximation, and never below 2 / n!, the smallest value a count of n rows can give."""
    rho, p = pearson(ranks(x), ranks(y))
    n = x.size
    if n > 9:
        return rho, max(p, 2 / math.factorial(n))
    observed = int(round(float(((ranks(x) - ranks(y)) ** 2).sum())))
    every = squared_rank_differences_of_every_ordering(n)
    smaller_tail = min(int((every <= observed).sum()), int((every >= observed).sum()))
    return rho, min(1.0, 2 * smaller_tail / math.factorial(n))


def kendall_exact(x, y):
    """Two-sided exact p-value of Kendall's tau for values without ties: the number of orderings
    of n values with a given number of discordant pairs is counted."""
    n = x.size
    discordant = sum(1 for i, j in combinations(range(n), 2) if (x[i] - x[j]) * (y[i] - y[j]) < 0)
    pairs = n * (n - 1) // 2
    counts = [1]
    for m in range(2, n + 1):                              # insert the m-th value in each of m places
        new = [0] * (len(counts) + m - 1)
        for inversions, ways in enumerate(counts):
            for added in range(m):
                new[inversions + added] += ways
        counts = new
    low = min(discordant, pairs - discordant)
    if 2 * low == pairs:
        return 1.0
    return min(1.0, 2 * sum(counts[: low + 1]) / math.factorial(n))


def least_squares(x, y):
    """The F test of the model and the two-sided t-tests of the coefficients (intercept first),
    from the residuals of numpy's least-squares solution with the classical standard errors."""
    design = np.column_stack([np.ones(len(y)), x])
    beta = np.linalg.lstsq(design, y, rcond=None)[0]
    residual = y - design @ beta
    df1, df2 = design.shape[1] - 1, len(y) - design.shape[1]
    rss, tss = float(residual @ residual), float(((y - y.mean()) ** 2).sum())
    f = ((tss - rss) / df1) / (rss / df2)
    errors = np.sqrt(np.diag(np.linalg.inv(design.T @ design)) * rss / df2)
    return float(stats.f.sf(f, df1, df2)), [float(2 * stats.t.sf(abs(b / e), df2)) for b, e in zip(beta, errors)]


def chi_square(table, continuity=False):
    """Pearson's chi-square statistic of independence. With `continuity`, Yates' correction, which
    the chi-square route applies when a request asks for it and the engine never applies."""
    table = np.asarray(table, float)
    expected = np.outer(table.sum(axis=1), table.sum(axis=0)) / table.sum()
    distance = np.abs(table - expected)
    if continuity:
        distance = distance - np.minimum(0.5, distance)
    statistic = float((distance ** 2 / expected).sum())
    return statistic, float(stats.chi2.sf(statistic, (table.shape[0] - 1) * (table.shape[1] - 1)))


def fisher_exact(table):
    """Two-sided: the tables with the margins of this one that are no more probable than it."""
    (a, b), (c, d) = (tuple(int(v) for v in row) for row in table)
    first_row, first_column, n = a + b, a + c, a + b + c + d
    probability = [math.comb(first_column, i) * math.comb(n - first_column, first_row - i) / math.comb(n, first_row)
                   if 0 <= first_row - i <= n - first_column else 0.0 for i in range(first_column + 1)]
    return min(1.0, sum(p for p in probability if p <= probability[a] * (1 + 1e-7)))


def benjamini_hochberg(p_values):
    """The adjusted p-values of Benjamini and Hochberg's rule, in the order given."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted, smallest = [0.0] * m, 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        smallest = min(smallest, p_values[i] * m / rank)
        adjusted[i] = smallest
    return adjusted


def close(reported, expected):
    """Equal as p-values of one test are: the platform computes some in 50 digits and some in
    double precision, and SciPy's tails are good to about 12 digits."""
    return reported is not None and abs(float(reported) - expected) <= 1e-8 * abs(expected) + 1e-300


class Halves:
    """Counts, for the two halves of the requests of one test, how often a preliminary test rejects
    and how often the reported p-value could be told from the test it would have moved to."""

    def __init__(self):
        self.requests = {"satisfying": 0, "violating": 0}
        self.rejected = {"satisfying": 0, "violating": 0}
        self.told_apart = 0

    def add(self, kind, rejected, told_apart=True):
        self.requests[kind] += 1
        self.rejected[kind] += bool(rejected)
        self.told_apart += bool(told_apart)

    def check(self, case, requests=REQUESTS, told_apart=0.9):
        case.assertEqual(self.requests, {"satisfying": requests // 2, "violating": requests - requests // 2})
        share = {kind: self.rejected[kind] / self.requests[kind] for kind in self.requests}
        # the two halves are different kinds of data
        case.assertLess(share["satisfying"], 0.45, share)
        case.assertGreater(share["violating"], 0.75, share)
        case.assertGreaterEqual(self.told_apart, told_apart * requests, self.told_apart)


class Posts:
    def post(self, url, body):
        response = self.client.post(url, data=json.dumps(body), content_type="application/json")
        self.assertEqual(response.status_code, 200, (url, response.content[:300]))
        return response.json()


# ---- the routes that compute a test themselves ------------------------------------------------

@override_settings(**SETTINGS)
class TheTTestRouteTest(Posts, TestCase):
    URL = "/api/v1/stats/ttest/"

    def test_five_hundred_random_requests(self):
        rng = np.random.default_rng(3901)
        halves, unnamed = Halves(), set()
        for request in range(REQUESTS):
            kind, form = kind_of(request), (request // 2) % 5
            if form in (0, 1, 2):                          # two groups
                a, b = groups_of(rng, kind, 2)
                body = {"test_type": "two_sample", "data1": a.tolist(), "data2": b.tolist()}
                welch, student = welch_t(a, b), student_t(a, b)
                rejected = normality_rejected(a, b) or variances_rejected([a, b])
                rival = stats.mannwhitneyu(a, b).pvalue
                if form == 0:
                    body["equal_var"], expected, other = False, welch, student
                elif form == 1:
                    body["equal_var"], expected, other = True, student, welch
                else:                                      # the request names neither
                    expected, other = None, None
                named = "independent_t" if form == 1 else "welch_t"
            elif form == 3:
                named = "paired_t"
                a, b = pairs_of(rng, kind)
                body = {"test_type": "paired", "data1": a.tolist(), "data2": b.tolist()}
                expected, other = one_sample_t(a - b, 0.0), welch_t(a, b)
                rejected, rival = normality_rejected(a - b), signed_rank_exact(a - b)
            else:
                named = "one_sample_t"
                a = one_sample_of(rng, kind)
                body = {"test_type": "one_sample", "data1": a.tolist(), "mu": 9.0}
                expected, other = one_sample_t(a, 9.0), one_sample_t(a, 0.0)
                rejected, rival = normality_rejected(a), signed_rank_exact(a - 9.0)
            answer = self.post(self.URL, body)
            result = answer["high_precision_result"]
            self.assertEqual(answer["test_type"], body["test_type"])
            # the answer names the test that ran, by its name in the registry
            self.assertEqual(answer["procedure"], named)
            if expected is None:
                # A request that names neither t-test gets Welch's, whatever the data.
                matches = {name for name, (_t, df, p) in (("welch", welch), ("student", student))
                           if close(result["p_value"], p) and abs(float(result["df"]) - df) <= 1e-8 * df}
                self.assertEqual(len(matches), 1, (matches, result["p_value"]))
                unnamed |= matches
                halves.add(kind, rejected, not close(result["p_value"], rival))
                continue
            _t, df, p = expected
            self.assertTrue(close(result["p_value"], p), (body["test_type"], kind, result["p_value"], p))
            self.assertAlmostEqual(float(result["df"]), df, delta=1e-8 * df)
            halves.add(kind, rejected, not close(result["p_value"], rival) and not close(result["p_value"], other[2]))
        self.assertEqual(unnamed, {"welch"})
        halves.check(self)


@override_settings(**SETTINGS)
class TheAnovaRoutesTest(Posts, TestCase):
    def test_five_hundred_random_requests_to_the_general_route(self):
        rng = np.random.default_rng(3902)
        halves = Halves()
        ran = {"welch_anova": 0, "one_way_anova": 0}
        for request in range(REQUESTS):
            kind, form = kind_of(request), (request // 2) % 5
            if form == 4:
                conditions = conditions_of(rng, kind)
                answer = self.post("/api/v1/stats/anova/", {"anova_type": "repeated_measures", "groups": [c.tolist() for c in conditions]})
                self._repeated_measures(answer, conditions, kind, halves)
                continue
            groups = groups_of(rng, kind, int(rng.integers(3, 6)))
            body = {"groups": [g.tolist() for g in groups]}
            # A one-way design, named or not, is Welch's ANOVA. Each name of the registry is its own test.
            sent = (None, "one_way", "welch_anova", "one_way_anova")[form]
            if sent is not None:
                body["anova_type"] = sent
            named = "one_way_anova" if sent == "one_way_anova" else "welch_anova"
            answer = self.post("/api/v1/stats/anova/", body)
            result = answer["high_precision_result"]
            classical, welch = one_way_f(groups), welch_f(groups)
            (_f, df1, df2, p), other = (classical, welch) if named == "one_way_anova" else (welch, classical)
            self.assertEqual((answer["anova_type"], answer["procedure"]), (sent or "one_way", named))
            self.assertTrue(close(result["p_value"], p), (named, kind, result["p_value"], p))
            self.assertEqual(result["df_between"], df1)
            self.assertAlmostEqual(result["df_within"], df2, delta=1e-9 * df2)
            rivals = (other[3], kruskal_wallis(groups)[1])
            halves.add(kind, normality_rejected(*groups) or variances_rejected(groups),
                       not any(close(result["p_value"], rival) for rival in rivals))
            ran[named] += 1
        self.assertEqual(ran, {"welch_anova": 300, "one_way_anova": 100})
        halves.check(self)

    def test_five_hundred_random_requests_to_the_route_of_repeated_measures(self):
        rng = np.random.default_rng(3903)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            conditions = conditions_of(rng, kind)
            answer = self.post("/api/v1/anova/repeated-measures/",
                               {"anova_type": "repeated_measures", "groups": [c.tolist() for c in conditions]})
            self._repeated_measures(answer, conditions, kind, halves)
        halves.check(self)

    def _repeated_measures(self, answer, conditions, kind, halves):
        result = answer["high_precision_result"]
        _f, epsilon, corrected, uncorrected = by_contrasts(conditions)
        self.assertEqual(answer["anova_type"], "repeated_measures")
        self.assertEqual(result["p_value_method"], "Greenhouse-Geisser corrected")
        self.assertTrue(close(result["p_value"], corrected), (kind, result["p_value"], corrected))
        halves.add(kind, epsilon < FAR_FROM_SPHERICITY or normality_rejected(*conditions),
                   not close(result["p_value"], uncorrected) and not close(result["p_value"], friedman(conditions)[1]))


@override_settings(**SETTINGS)
class TheCorrelationRouteTest(Posts, TestCase):
    URL = "/api/v1/stats/correlation/"
    NAMES = {"pearson": "Pearson", "spearman": "Spearman", "kendall": "Kendall's Tau"}

    def test_five_hundred_random_requests(self):
        rng = np.random.default_rng(3904)
        halves, unnamed = Halves(), set()
        for request in range(REQUESTS):
            kind, form = kind_of(request), (request // 2) % 4
            x, y = two_variables(rng, kind)
            p_values = {"pearson": pearson(x, y)[1], "spearman": spearman(x, y)[1], "kendall": kendall_exact(x, y)}
            body = {"x": x.tolist(), "y": y.tolist()}
            method = ("pearson", "spearman", "kendall", None)[form]
            if method is not None:
                body["method"] = method
            answer = self.post(self.URL, body)
            result = answer["high_precision_result"]
            matches = {name for name, p in p_values.items() if close(result["p_value"], p)}
            if method is None:
                self.assertEqual(len(matches), 1, (matches, result["p_value"], p_values))
                unnamed |= matches
                self.assertEqual(result["correlation_type"], self.NAMES[next(iter(matches))])
            else:
                self.assertEqual(matches, {method}, (kind, result["p_value"], p_values))
                self.assertEqual((answer["method"], result["correlation_type"]), (method, self.NAMES[method]))
            halves.add(kind, normality_rejected(x, y), len(matches) == 1)
        self.assertEqual(len(unnamed), 1, unnamed)
        halves.check(self)


@override_settings(**SETTINGS)
class TheRegressionRoutesTest(Posts, TestCase):
    ROUTES = ("/api/v1/stats/regression/", "/api/v1/regression/", "/api/v1/regression/linear/", "/api/v1/regression/multiple/",
              "/api/v1/regression/polynomial/", "/api/v1/regression/logistic/", "/api/v1/regression/ridge/", "/api/v1/regression/lasso/")

    def _five_hundred(self, url, seed):
        """Ordinary least squares with one predictor and with two. Whether the errors have one
        spread and a normal shape or not, the p-values are those of the classical F and t tests:
        no other standard error and no other fit is taken."""
        rng = np.random.default_rng(seed)
        halves = Halves()
        for request in range(REQUESTS):
            kind, several = kind_of(request), (request // 2) % 2 == 1
            x, y = predictors_and_response(rng, kind, 2 if several else 1)
            body = {"type": "multiple_linear" if several else "simple_linear",
                    "X": x.tolist() if several else x[:, 0].tolist(), "y": y.tolist()}
            answer = self.post(url, body)
            of_the_model, of_the_coefficients = least_squares(x, y)
            self.assertEqual(answer["method"], "multiple" if several else "linear")
            self.assertTrue(close(answer["statistics"]["f_p_value"], of_the_model), (kind, answer["statistics"], of_the_model))
            reported = [answer["p_values"]["intercept"]] + [answer["p_values"][f"X{i + 1}"] for i in range(x.shape[1])]
            for got, expected in zip(reported, of_the_coefficients):
                self.assertTrue(close(got, expected), (kind, got, expected))
            residual = y - np.column_stack([np.ones(len(y)), x]) @ np.linalg.lstsq(np.column_stack([np.ones(len(y)), x]), y, rcond=None)[0]
            uneven = stats.spearmanr(np.abs(residual), x[:, 0]).pvalue < 0.05
            halves.add(kind, normality_rejected(residual) or uneven,
                       not close(answer["statistics"]["f_p_value"], stats.spearmanr(x[:, 0], y).pvalue))
        halves.check(self)

    def test_the_first_route(self):
        self._five_hundred(self.ROUTES[0], 3910)

    def test_the_second_route(self):
        self._five_hundred(self.ROUTES[1], 3911)

    def test_the_route_named_linear(self):
        self._five_hundred(self.ROUTES[2], 3912)

    def test_the_route_named_multiple(self):
        self._five_hundred(self.ROUTES[3], 3913)

    def test_the_route_named_polynomial(self):
        self._five_hundred(self.ROUTES[4], 3914)

    def test_the_route_named_logistic(self):
        self._five_hundred(self.ROUTES[5], 3915)

    def test_the_route_named_ridge(self):
        self._five_hundred(self.ROUTES[6], 3916)

    def test_the_route_named_lasso(self):
        self._five_hundred(self.ROUTES[7], 3917)


@override_settings(**SETTINGS)
class TheRankTestRoutesTest(Posts, TestCase):
    """The rank tests assume neither normal values nor equal variances. What is held here is the
    other direction: a request for one of them is not answered with a t-test or an F test when the
    values happen to look normal."""

    def test_mann_whitney(self):
        rng = np.random.default_rng(3920)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            a, b = groups_of(rng, kind, 2)
            answer = self.post("/api/v1/nonparametric/mann-whitney/", {"group1": a.tolist(), "group2": b.tolist()})
            result = answer["high_precision_result"]
            self.assertEqual((answer["method"], result["test_name"], result["p_value_method"]),
                             ("mann_whitney_u", "Mann-Whitney U Test", "exact"))
            self.assertTrue(close(result["p_value"], rank_sum_exact(a, b)), (kind, result["p_value"]))
            halves.add(kind, normality_rejected(a, b) or variances_rejected([a, b]),
                       not close(result["p_value"], welch_t(a, b)[2]) and not close(result["p_value"], student_t(a, b)[2]))
        halves.check(self)

    def test_wilcoxon(self):
        rng = np.random.default_rng(3921)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            a, b = pairs_of(rng, kind)
            answer = self.post("/api/v1/nonparametric/wilcoxon/", {"x": a.tolist(), "y": b.tolist()})
            result = answer["high_precision_result"]
            self.assertEqual((answer["method"], result["test_name"], result["p_value_method"]),
                             ("wilcoxon_signed_rank", "Wilcoxon Signed-Rank Test", "exact"))
            self.assertTrue(close(result["p_value"], signed_rank_exact(a - b)), (kind, result["p_value"]))
            halves.add(kind, normality_rejected(a - b), not close(result["p_value"], one_sample_t(a - b, 0.0)[2]))
        halves.check(self)

    def test_the_sign_test(self):
        rng = np.random.default_rng(3922)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            a, b = pairs_of(rng, kind)
            answer = self.post("/api/v1/nonparametric/sign/", {"x": a.tolist(), "y": b.tolist()})
            result = answer["results"]
            self.assertEqual((answer["method"], result["test_name"]), ("sign_test", "Sign Test"))
            self.assertTrue(close(result["p_value"], sign_exact(a - b)), (kind, result["p_value"]))
            halves.add(kind, normality_rejected(a - b), not close(result["p_value"], one_sample_t(a - b, 0.0)[2]))
        halves.check(self)

    def test_kruskal_wallis(self):
        rng = np.random.default_rng(3923)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            groups = groups_of(rng, kind, int(rng.integers(3, 6)))
            answer = self.post("/api/v1/nonparametric/kruskal-wallis/", {"groups": [g.tolist() for g in groups]})
            result = answer["high_precision_result"]
            self.assertEqual((answer["method"], result["test_name"]), ("kruskal_wallis", "Kruskal-Wallis H Test"))
            self.assertTrue(close(result["p_value"], kruskal_wallis(groups)[1]), (kind, result["p_value"]))
            halves.add(kind, normality_rejected(*groups) or variances_rejected(groups),
                       not close(result["p_value"], one_way_f(groups)[3]) and not close(result["p_value"], welch_f(groups)[3]))
        halves.check(self)

    def test_friedman(self):
        rng = np.random.default_rng(3924)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            conditions = conditions_of(rng, kind)
            # one row for each subject, one column for each condition
            answer = self.post("/api/v1/nonparametric/friedman/", {"measurements": np.column_stack(conditions).tolist()})
            result = answer["results"]
            self.assertEqual((answer["method"], result["test_name"]), ("friedman", "Friedman Test"))
            self.assertEqual(result["sample_sizes"], [len(conditions[0]), len(conditions)])
            self.assertTrue(close(result["p_value"], friedman(conditions)[1]), (kind, result["p_value"]))
            _f, epsilon, corrected, _uncorrected = by_contrasts(conditions)
            halves.add(kind, epsilon < FAR_FROM_SPHERICITY or normality_rejected(*conditions), not close(result["p_value"], corrected))
        halves.check(self)


@override_settings(**SETTINGS)
class TheTableRoutesTest(Posts, TestCase):
    """For a table of counts the preliminary check is the smallest expected count."""

    def test_the_chi_square_test_of_independence(self):
        rng = np.random.default_rng(3930)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            shape = (2, 2) if (request // 2) % 2 == 0 else (int(rng.integers(2, 4)), int(rng.integers(3, 5)))
            table = table_of(rng, kind, shape)
            answer = self.post("/api/v1/categorical/chi-square/independence/", {"contingency_table": table.tolist()})
            result = answer["results"]
            self.assertEqual((answer["method"], result["test_name"]), ("chi_square_independence", "Chi-square Test of Independence"))
            # without the continuity correction, which this route applies only when the request asks for it
            self.assertIs(result["yates_correction"], False)
            self.assertTrue(close(result["p_value"], chi_square(table)[1]), (kind, table.tolist(), result["p_value"]))
            told_apart = True
            if shape == (2, 2):
                told_apart = not close(result["p_value"], fisher_exact(table)) and not close(result["p_value"], chi_square(table, True)[1])
            halves.add(kind, smallest_expected_count(table) < 5, told_apart)
        halves.check(self, told_apart=0.85)

    def test_fishers_exact_test(self):
        rng = np.random.default_rng(3931)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            table = table_of(rng, kind, (2, 2))
            answer = self.post("/api/v1/categorical/fishers/", {"contingency_table": table.tolist()})
            result = answer["high_precision_result"]
            self.assertEqual((answer["method"], result["test_name"]), ("fishers_exact", "Fisher's Exact Test"))
            self.assertTrue(close(result["p_value"], fisher_exact(table)), (kind, table.tolist(), result["p_value"]))
            halves.add(kind, smallest_expected_count(table) < 5, not close(result["p_value"], chi_square(table)[1]))
        halves.check(self, told_apart=0.85)


# ---- the routes that ask Guardian --------------------------------------------------------------

INDEPENDENT = {"declared_independent": True, "outcome_type": "continuous"}
MATCHED = {"matched": True, "outcome_type": "continuous"}


def request_for(rng, name, kind):
    """Data for one procedure of the registry, what the request declares about them, the p-value of
    that procedure computed here, and what a preliminary test says about the data."""
    if name in ("welch_t", "independent_t", "mann_whitney_u"):
        a, b = groups_of(rng, kind, 2)
        p = {"welch_t": lambda: welch_t(a, b)[2], "independent_t": lambda: student_t(a, b)[2], "mann_whitney_u": lambda: rank_sum_exact(a, b)}
        return {"a": a.tolist(), "b": b.tolist()}, INDEPENDENT, p[name](), normality_rejected(a, b) or variances_rejected([a, b])
    if name in ("paired_t", "wilcoxon_signed_rank", "sign_test"):
        a, b = pairs_of(rng, kind)
        p = {"paired_t": lambda: one_sample_t(a - b, 0.0)[2], "wilcoxon_signed_rank": lambda: signed_rank_exact(a - b), "sign_test": lambda: sign_exact(a - b)}
        return {"a": a.tolist(), "b": b.tolist()}, MATCHED, p[name](), normality_rejected(a - b)
    if name == "one_sample_t":
        a = one_sample_of(rng, kind) - 9.0
        return {"a": a.tolist()}, INDEPENDENT, one_sample_t(a, 0.0)[2], normality_rejected(a)
    if name in ("welch_anova", "one_way_anova", "kruskal_wallis"):
        groups = groups_of(rng, kind, int(rng.integers(3, 6)))
        p = {"welch_anova": lambda: welch_f(groups)[3], "one_way_anova": lambda: one_way_f(groups)[3], "kruskal_wallis": lambda: kruskal_wallis(groups)[1]}
        return ({f"g{i}": g.tolist() for i, g in enumerate(groups)}, INDEPENDENT, p[name](),
                normality_rejected(*groups) or variances_rejected(groups))
    if name in ("friedman", "repeated_measures_anova"):
        conditions = conditions_of(rng, kind)
        _f, epsilon, corrected, _uncorrected = by_contrasts(conditions)
        p = corrected if name == "repeated_measures_anova" else friedman(conditions)[1]
        return ({f"c{i}": c.tolist() for i, c in enumerate(conditions)}, MATCHED, p,
                epsilon < FAR_FROM_SPHERICITY or normality_rejected(*conditions))
    if name in ("pearson", "spearman", "kendall", "linear_regression"):
        x, y = two_variables(rng, kind)
        p = {"pearson": lambda: pearson(x, y)[1], "spearman": lambda: spearman(x, y)[1], "kendall": lambda: kendall_exact(x, y),
             "linear_regression": lambda: least_squares(x.reshape(-1, 1), y)[1][1]}
        return {"x": x.tolist(), "y": y.tolist()}, {"declared_independent": True}, p[name](), normality_rejected(x, y)
    if name == "fisher_exact":
        table = table_of(rng, kind, (2, 2))
        return {"observed": table.tolist()}, {"declared_independent": True}, fisher_exact(table), smallest_expected_count(table) < 5
    assert name == "chi_square_independence", name
    shape = (2, 2) if rng.integers(2) else (int(rng.integers(2, 4)), int(rng.integers(3, 5)))
    table = table_of(rng, kind, shape)
    # The engine's chi-square test has no continuity correction, on a 2 x 2 table as on a larger one.
    return {"observed": table.tolist()}, {"declared_independent": True}, chi_square(table)[1], smallest_expected_count(table) < 5


def what_runs(name, data):
    """The procedure that runs for a request, by the router's rule for tables of counts: the
    requested one, except that a chi-square test on a 2 x 2 table with an expected count under 5
    is computed as Fisher's exact test, and that a chi-square test on a larger table with an
    expected count under 1 does not run. Returns the name, or None for a request that stops."""
    if name != "chi_square_independence":
        return name
    table = np.asarray(data["observed"])
    smallest = smallest_expected_count(table)
    if table.shape == (2, 2):
        return "fisher_exact" if smallest < 5 else name
    return None if smallest < 1 else name


@override_settings(**SETTINGS)
class TheEngineRouteTest(Posts, TestCase):
    URL = "/api/v1/autonomous/cascade/"

    def test_five_hundred_random_requests_over_the_eighteen_procedures(self):
        rng = np.random.default_rng(3940)
        names = sorted(procedures.REGISTRY)
        self.assertEqual(len(names), 18)
        halves, ran, substituted, stopped = Halves(), {name: 0 for name in names}, 0, 0
        for request in range(REQUESTS):
            kind, name = kind_of(request), names[(request // 2) % len(names)]
            data, declared, p, rejected = request_for(rng, name, kind)
            answer = self.post(self.URL, {"test": name, "data": data, **declared})
            report, runs = answer["guardian_report"], what_runs(name, data)
            halves.add(kind, rejected)
            self.assertEqual((answer["original_test"], report["requested"]), (name, name))
            if runs is None:
                # the request stops and says why; nothing is computed in its place
                self.assertEqual((answer["result"], report["selected"], report["status"]), (None, None, "blocked"))
                self.assertIn("does not run: Smallest expected count", report["notes"][0])
                stopped += 1
                continue
            self.assertEqual((answer["final_test"], report["selected"]), (runs, runs), (name, kind, data))
            self.assertEqual((answer["n_cascades"], report["rerouted"]), (int(runs != name), runs != name))
            if runs != name:
                # THE ONE SUBSTITUTION
                self.assertEqual((name, runs, np.asarray(data["observed"]).shape), ("chi_square_independence", "fisher_exact", (2, 2)))
                p = fisher_exact(data["observed"])
                substituted += 1
            self.assertTrue(close(answer["result"]["p_value"], p), (name, kind, answer["result"]["p_value"], p))
            ran[runs] += 1
        halves.check(self, told_apart=0)
        self.assertTrue(all(count >= 10 for count in ran.values()), ran)
        self.assertGreater(substituted, 0)
        self.assertEqual(sum(ran.values()) + stopped, REQUESTS)


@override_settings(**SETTINGS)
class GuardiansCheckTest(Posts, TestCase):
    """The check runs no test: it decides which test runs. The decision is held here as the tests
    are above. Its two exports are the same decision: the JSON export gets the same requests, and
    ``tests/test_guardian_export_fixture.py`` holds the PDF to the check.

    The pictures that the check draws after it has decided take most of the time of a request, so
    they are not drawn here; the first requests are sent a second time with the pictures and must
    get the same decision."""

    DECISION = ("requested", "selected", "status", "rerouted", "can_proceed")

    def _five_hundred(self, url, decision_of, seed):
        from core.guardian.visualization_generator import VisualizationGenerator

        rng = np.random.default_rng(seed)
        names = sorted(procedures.REGISTRY)
        halves, selected = Halves(), {name: 0 for name in names}
        with mock.patch.object(VisualizationGenerator, "generate_all_diagnostics", return_value={}):
            for request in range(REQUESTS):
                kind, name = kind_of(request), names[(request // 2) % len(names)]
                data, declared, _p, rejected = request_for(rng, name, kind)
                body = {"test_type": name, "data": data, **declared}
                decision = decision_of(self.post(url, body))
                runs = what_runs(name, data)
                self.assertEqual((decision["requested"], decision["selected"]), (name, runs), (kind, data))
                self.assertEqual((decision["rerouted"], decision["status"] == "blocked"), (runs not in (name, None), runs is None))
                halves.add(kind, rejected)
                if runs is not None:
                    selected[runs] += 1
        halves.check(self, told_apart=0)
        self.assertTrue(all(count >= 10 for count in selected.values()), selected)

    def test_five_hundred_random_requests_to_the_check(self):
        self._five_hundred("/api/guardian/check/", lambda answer: answer, 3950)

    def test_five_hundred_random_requests_to_the_json_export(self):
        self._five_hundred("/api/guardian/export/json/", lambda answer: answer["decision"], 3951)

    def test_the_pictures_do_not_decide(self):
        from core.guardian.visualization_generator import VisualizationGenerator

        rng = np.random.default_rng(3952)
        names = sorted(procedures.REGISTRY)
        for request in range(2 * len(names)):
            name = names[(request // 2) % len(names)]
            data, declared, _p, _rejected = request_for(rng, name, kind_of(request))
            body = {"test_type": name, "data": data, **declared}
            with_pictures = self.post("/api/guardian/check/", body)
            with mock.patch.object(VisualizationGenerator, "generate_all_diagnostics", return_value={}):
                without = self.post("/api/guardian/check/", body)
            for field in self.DECISION + ("critical_findings", "notes", "assumptions_checked"):
                self.assertEqual(with_pictures[field], without[field], (name, field))


# ---- the routes that are given a table and decide what to compute on it ------------------------

@override_settings(**SETTINGS)
class TheQuestionRouteTest(Posts, TestCase):
    """The route is given a table and a question. It answers the first question the table can
    answer: two groups, three or more groups, or two columns of numbers. The test follows from
    that shape of the table and not from the values in it."""

    URL = "/api/v1/autonomous/query/"

    def test_five_hundred_random_requests(self):
        rng = np.random.default_rng(3960)
        halves, ran = Halves(), {}
        for request in range(REQUESTS):
            kind, form = kind_of(request), (request // 2) % 3
            if form == 0:
                a, b = groups_of(rng, kind, 2)
                rows = [{"group": label, "value": float(v)} for label, values in (("a", a), ("b", b)) for v in values]
                name, p = "welch_t", welch_t(a, b)[2]
                rejected = normality_rejected(a, b) or variances_rejected([a, b])
                rivals = (student_t(a, b)[2], stats.mannwhitneyu(a, b).pvalue)
            elif form == 1:
                groups = groups_of(rng, kind, int(rng.integers(3, 6)))
                rows = [{"group": f"g{i}", "value": float(v)} for i, values in enumerate(groups) for v in values]
                name, p = "welch_anova", welch_f(groups)[3]
                rejected = normality_rejected(*groups) or variances_rejected(groups)
                rivals = (one_way_f(groups)[3], kruskal_wallis(groups)[1])
            else:
                x, y = two_variables(rng, kind)
                rows = [{"x": float(u), "y": float(v)} for u, v in zip(x, y)]
                name, p = "pearson", pearson(x, y)[1]
                rejected, rivals = normality_rejected(x, y), (spearman(x, y)[1],)
            cascade = self.post(self.URL, {"query": "What do the data say?", "data": rows})["cascade_result"]
            self.assertEqual((cascade["original_test"], cascade["final_test"], cascade["n_cascades"]), (name, name, 0), kind)
            self.assertIs(cascade["guardian_report"]["rerouted"], False)
            reported = cascade["result"]["p_value"]
            self.assertTrue(close(reported, p), (name, kind, reported, p))
            halves.add(kind, rejected, not any(close(reported, rival) for rival in rivals))
            ran[name] = ran.get(name, 0) + 1
        halves.check(self)
        self.assertEqual(sorted(ran), ["pearson", "welch_anova", "welch_t"])
        self.assertGreaterEqual(min(ran.values()), REQUESTS // 3 - 1, ran)


@override_settings(**SETTINGS)
class TheVolcanoRouteTest(Posts, TestCase):
    """The route of the volcano plot reports the adjusted p-value of every gene on a logarithmic
    scale, to four decimals. It is the p-value of Welch's t-test, adjusted over the genes of the
    request by Benjamini and Hochberg's rule, whatever the values of a gene look like."""

    URL = "/api/v1/genomics/volcano-plot/"
    GENES = 3

    @staticmethod
    def _gene(rng, kind, n1, n2):
        if kind == "satisfying":
            return rng.normal(10, 2, n1), rng.normal(10 + rng.normal(0, 1), 2, n2)
        how = int(rng.integers(3))
        if how == 0:       # skewed
            return rng.lognormal(1, 1.5, n1), rng.lognormal(1.4, 1.5, n2)
        if how == 1:       # unequal variances
            return rng.normal(10, 0.1, n1), rng.normal(10, 3, n2)
        a, b = rng.normal(10, 1, n1), rng.normal(10, 1, n2)   # a far value
        a[0] = 500.0
        return a, b

    def test_five_hundred_random_requests(self):
        rng = np.random.default_rng(3961)
        halves = Halves()
        for request in range(REQUESTS):
            kind = kind_of(request)
            n1, n2 = (int(n) for n in rng.integers(6, 16, 2))
            genes = [self._gene(rng, kind, n1, n2) for _ in range(self.GENES)]
            body = {"expression_matrix": [np.r_[a, b].tolist() for a, b in genes], "sample_groups": ["a"] * n1 + ["b"] * n2,
                    "declared_independent": True, "input_scale": "linear"}
            answer = self.post(self.URL, body)
            self.assertEqual((answer["summary"]["test"], answer["guardian_summary"]["procedure_for_all_features"]), ("welch_t", "welch_t"))
            self.assertEqual((answer["summary"]["n_tested"], len(answer["volcano_data"])), (self.GENES, self.GENES))
            reported = [point["neg_log10_padj"] for point in answer["volcano_data"]]

            def on_the_scale_of_the_plot(test):
                return [-math.log10(p) for p in benjamini_hochberg([test(a, b) for a, b in genes])]

            for got, expected in zip(reported, on_the_scale_of_the_plot(lambda a, b: welch_t(a, b)[2])):
                self.assertAlmostEqual(got, expected, delta=6e-5, msg=kind)     # four decimals
            rivals = (on_the_scale_of_the_plot(lambda a, b: student_t(a, b)[2]),
                      on_the_scale_of_the_plot(lambda a, b: stats.mannwhitneyu(a, b).pvalue))
            a, b = genes[0]
            halves.add(kind, normality_rejected(a, b) or variances_rejected([a, b]),
                       all(any(abs(got - other) > 2e-4 for got, other in zip(reported, rival)) for rival in rivals))
        halves.check(self)


@override_settings(**SETTINGS)
class TheVerifierRoutesTest(Posts, TestCase):
    """The manuscript check recomputes a reported test on the table that came with the manuscript.
    Which test it recomputes follows from the sentence: r is Pearson's correlation and rho
    Spearman's. The sentences of this class name no t-test, so a t statistic is recomputed as each
    t-test that its printed degrees of freedom allow, and the one that reproduces it is named."""

    NOT_DETERMINED = "not determined"

    @staticmethod
    def _the_t_test_of(a, b, degrees, statistic):
        """The rule, written here: which t-tests of the two groups the printed degrees of freedom
        allow, which of them reproduce the printed statistic, and so which test is named, with its
        p-value. A statistic is reproduced within half a unit of its last printed digit, or within
        two per cent."""
        tests = {"independent_t": student_t(a, b), "welch_t": welch_t(a, b)}
        if a.size == b.size:            # the pairs are the rows of the two levels, in the order of the table
            tests["paired_t"] = one_sample_t(a - b, 0.0)
        half_a_digit = 0.5 * 10.0 ** -(len(degrees.split(".")[1]) if "." in degrees else 0)
        allowed = {name: test for name, test in tests.items() if abs(test[1] - float(degrees)) <= half_a_digit + 1e-9}
        printed = abs(float(statistic))
        within = 0.5 * 10.0 ** -len(statistic.split(".")[1])
        reproduce = [name for name, test in allowed.items()
                     if abs(abs(test[0]) - printed) <= within + 1e-12 or abs(abs(test[0]) - printed) <= 0.02 * max(printed, 1e-9)]
        if len(reproduce) == 1:
            return reproduce[0], tests[reproduce[0]][2]
        return TheVerifierRoutesTest.NOT_DETERMINED, None

    ANALYZE, BUNDLE, REPORT = "/api/v1/verify/analyze/", "/api/v1/verify/bundle/", "/api/v1/verify/report/"

    def setUp(self):
        from api.v1 import verify_views

        # Without a sign-in the three routes allow 30 requests an hour, and a test sends 500.
        for throttle in verify_views.VERIFY_THROTTLES:
            patcher = mock.patch.object(throttle, "allow_request", return_value=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def _printed(p):
        return "p < .001" if p < 0.001 else f"p = {p:.3f}"

    def _manuscript(self, rng, request):
        """The text of a manuscript with one result, the table the result was computed from, the
        test the sentence stands for with its p-value, what a preliminary test says about the
        table, and the p-values the result could be mistaken for."""
        kind, form = kind_of(request), (request // 2) % 4
        if form in (0, 1):
            a, b = groups_of(rng, kind, 2)
            table = "group,value\n" + "".join(f"control,{v!r}\n" for v in a.tolist()) + "".join(f"treated,{v!r}\n" for v in b.tolist())
            student, welch = student_t(a, b), welch_t(a, b)
            rejected = normality_rejected(a, b) or variances_rejected([a, b])
            if form == 0:       # a result of Student's t-test
                degrees, statistic, its_p = f"{round(student[1])}", f"{student[0]:.2f}", student[2]
            else:               # a result of Welch's t-test, its degrees of freedom printed to two decimals
                degrees, statistic, its_p = f"{welch[1]:.2f}", f"{welch[0]:.2f}", welch[2]
            sentence = f"t({degrees}) = {statistic}, {self._printed(its_p)}"
            name, p = self._the_t_test_of(a, b, degrees, statistic)
            rivals = tuple(test[2] for other, test in (("independent_t", student), ("welch_t", welch)) if other != name)
            text = f"Methods. Two groups were compared. Results. The treated group differed from the control group ({sentence})."
            return kind, text, table, name, p, rejected, rivals + (stats.mannwhitneyu(a, b).pvalue,)
        x, y = two_variables(rng, kind)
        table = "dose,response\n" + "".join(f"{u!r},{v!r}\n" for u, v in zip(x.tolist(), y.tolist()))
        (r, p_r), (rho, p_rho) = pearson(x, y), spearman(x, y)
        if form == 2:
            sentence, name, p, rivals = f"r({len(x) - 2}) = {r:.2f}, {self._printed(p_r)}", "pearson", p_r, (p_rho,)
        else:
            sentence, name, p, rivals = f"Spearman's rho = {rho:.2f}, {self._printed(p_rho)}", "spearman", p_rho, (p_r,)
        text = f"Methods. Dose and response were measured. Results. Dose and response were related ({sentence})."
        return kind, text, table, name, p, normality_rejected(x, y), rivals

    def _recomputed(self, response, name, p, kind):
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        self.assertEqual(len(answer["claims"]), 1, answer["claims"])
        claim = answer["claims"][0]
        self.assertIs(claim["test_failed"], False, claim["test_failure_reason"])
        if name == self.NOT_DETERMINED:
            # More than one t-test reproduces the printed statistic: no test is named, the claim is
            # verified by its number, and nothing is said of assumptions.
            self.assertEqual((claim["verdict"], claim["recomputed"]["test"], claim["recomputed"]["p_value"], claim["recomputed"]["determined_by"],
                              claim["assumptions"]["checked"], claim["assumptions"]["satisfied"]),
                             ("VERIFIED", None, None, name, False, None), (kind, claim["claim_text"]))
            return answer, claim["recomputed"]
        self.assertEqual(claim["recomputed"]["test"], name, (kind, claim["claim_text"]))
        self.assertTrue(close(claim["recomputed"]["p_value"], p), (name, kind, claim["recomputed"]["p_value"], p))
        if name in ("independent_t", "welch_t", "paired_t"):
            self.assertEqual(claim["recomputed"]["determined_by"], "reproduction", claim["claim_text"])
        return answer, claim["recomputed"]

    def test_five_hundred_random_requests_to_the_route_of_one_manuscript_and_to_the_stored_report(self):
        rng = np.random.default_rng(3962)
        halves, ran = Halves(), {}
        for request in range(REQUESTS):
            kind, text, table, name, p, rejected, rivals = self._manuscript(rng, request)
            response = self.client.post(self.ANALYZE, {"text": text, "data": SimpleUploadedFile("data.csv", table.encode(), content_type="text/csv")})
            answer, recomputed = self._recomputed(response, name, p, kind)
            # the report that was stored for the run says the same
            stored = self.client.get(f"{self.REPORT}{answer['run_id']}/", {"token": answer["report_token"]})
            self.assertEqual(stored.status_code, 200, stored.content[:300])
            self.assertEqual(stored.json()["claims"][0]["recomputed"], recomputed)
            halves.add(kind, rejected, name != self.NOT_DETERMINED and not any(close(recomputed["p_value"], rival) for rival in rivals))
            ran[name] = ran.get(name, 0) + 1
        self._every_outcome_occurred(halves, ran)

    def test_five_hundred_random_requests_to_the_route_of_a_bundle(self):
        rng = np.random.default_rng(3963)
        halves, ran = Halves(), {}
        for request in range(REQUESTS):
            kind, text, table, name, p, rejected, rivals = self._manuscript(rng, request)
            response = self.client.post(self.BUNDLE, {"files": [SimpleUploadedFile("paper.txt", text.encode(), content_type="text/plain"),
                                                                 SimpleUploadedFile("data.csv", table.encode(), content_type="text/csv")]})
            _answer, recomputed = self._recomputed(response, name, p, kind)
            halves.add(kind, rejected, name != self.NOT_DETERMINED and not any(close(recomputed["p_value"], rival) for rival in rivals))
            ran[name] = ran.get(name, 0) + 1
        self._every_outcome_occurred(halves, ran)

    def _every_outcome_occurred(self, halves, ran):
        """Each test was named for some request, and for some the test was not determined. A claim
        whose test is not determined has no p-value to tell from another test's, so the share of
        requests that could be told apart is asked of the others."""
        self.assertEqual(sorted(ran), ["independent_t", "not determined", "pearson", "spearman", "welch_t"])
        not_determined = ran[self.NOT_DETERMINED]
        self.assertGreater(not_determined, 0)
        self.assertLess(not_determined, REQUESTS // 4)
        halves.check(self, told_apart=0.9 * (REQUESTS - not_determined) / REQUESTS)


# ---- every route of the two lists ---------------------------------------------------------------

class EveryRouteOfTheTwoListsHasItsRequestsTest(SimpleTestCase):
    """``tests/test_every_route_is_sorted.py`` lists the routes that run a test of the registry:
    those that ask Guardian, and those that do not yet. Each of them is named here with the test
    that sends it its random requests, or with the reason why no test of the registry runs behind
    it. A route that joins one of the two lists and is not named here fails this test."""

    @staticmethod
    def _tables():
        from tests import test_genomics_one_test_for_every_gene as genomics

        regression = [(TheRegressionRoutesTest, name) for name in (
            "test_the_first_route", "test_the_second_route", "test_the_route_named_linear", "test_the_route_named_multiple",
            "test_the_route_named_polynomial", "test_the_route_named_logistic", "test_the_route_named_ridge", "test_the_route_named_lasso")]
        requests = {
            "/api/v1/stats/ttest/": (TheTTestRouteTest, "test_five_hundred_random_requests"),
            "/api/v1/stats/anova/": (TheAnovaRoutesTest, "test_five_hundred_random_requests_to_the_general_route"),
            "/api/v1/anova/repeated-measures/": (TheAnovaRoutesTest, "test_five_hundred_random_requests_to_the_route_of_repeated_measures"),
            "/api/v1/stats/correlation/": (TheCorrelationRouteTest, "test_five_hundred_random_requests"),
            **dict(zip(TheRegressionRoutesTest.ROUTES, regression)),
            "/api/v1/nonparametric/mann-whitney/": (TheRankTestRoutesTest, "test_mann_whitney"),
            "/api/v1/nonparametric/wilcoxon/": (TheRankTestRoutesTest, "test_wilcoxon"),
            "/api/v1/nonparametric/sign/": (TheRankTestRoutesTest, "test_the_sign_test"),
            "/api/v1/nonparametric/kruskal-wallis/": (TheRankTestRoutesTest, "test_kruskal_wallis"),
            "/api/v1/nonparametric/friedman/": (TheRankTestRoutesTest, "test_friedman"),
            "/api/v1/categorical/chi-square/independence/": (TheTableRoutesTest, "test_the_chi_square_test_of_independence"),
            "/api/v1/categorical/fishers/": (TheTableRoutesTest, "test_fishers_exact_test"),
            "/api/v1/autonomous/cascade/": (TheEngineRouteTest, "test_five_hundred_random_requests_over_the_eighteen_procedures"),
            "/api/guardian/check/": (GuardiansCheckTest, "test_five_hundred_random_requests_to_the_check"),
            "/api/guardian/export/json/": (GuardiansCheckTest, "test_five_hundred_random_requests_to_the_json_export"),
            "/api/v1/autonomous/query/": (TheQuestionRouteTest, "test_five_hundred_random_requests"),
            "/api/v1/genomics/volcano-plot/": (TheVolcanoRouteTest, "test_five_hundred_random_requests"),
            "/api/v1/genomics/differential-expression/": (genomics.TheTestAndItsPValueDoNotFollowTheDataTest, "test_the_route"),
            "/api/v1/verify/analyze/": (TheVerifierRoutesTest, "test_five_hundred_random_requests_to_the_route_of_one_manuscript_and_to_the_stored_report"),
            "/api/v1/verify/report/": (TheVerifierRoutesTest, "test_five_hundred_random_requests_to_the_route_of_one_manuscript_and_to_the_stored_report"),
            "/api/v1/verify/bundle/": (TheVerifierRoutesTest, "test_five_hundred_random_requests_to_the_route_of_a_bundle"),
        }
        no_test_of_the_registry_runs = {
            "/api/guardian/validate/normality/": "a normality check of one column; it names no test to run and runs none",
            "/api/guardian/detect/outliers/": "it marks the far values of a column; it runs no test and reports no p-value",
            "/api/guardian/export/pdf/": "the report of the check as a PDF: tests/test_guardian_export_fixture.py holds it to the "
                                         "check, and the JSON export of the same report has its 500 requests here",
        }
        return requests, no_test_of_the_registry_runs

    @staticmethod
    def _route(url):
        # the stored report is asked for by the identifier of a run
        return resolve(url + "00000000-0000-0000-0000-000000000000/" if url == TheVerifierRoutesTest.REPORT else url).route

    def test_every_route_of_the_two_lists_is_in_one_of_the_two_tables(self):
        from tests.test_every_route_is_sorted import ASKS_GUARDIAN, NOT_YET

        requests, no_test = self._tables()
        self.assertEqual(sorted(self._route(url) for url in requests), sorted((ASKS_GUARDIAN | NOT_YET) - {self._route(url) for url in no_test}))
        self.assertEqual({self._route(url) for url in no_test} - ASKS_GUARDIAN, set())
        self.assertEqual(len(requests) + len(no_test), len(ASKS_GUARDIAN | NOT_YET))

    @staticmethod
    def _addresses_in(case, name):
        """The addresses a test sends to, read in its source: written out, or held by its class
        (URL, ROUTES, ANALYZE, BUNDLE, REPORT) or by its module (URL)."""
        source = inspect.getsource(getattr(case, name))
        found = set(re.findall(r'"(/api/[^"{]*)"', source))
        found |= {getattr(case, held) for held in re.findall(r"self\.(URL|ANALYZE|BUNDLE|REPORT)\b", source)}
        found |= {case.ROUTES[int(index)] for index in re.findall(r"self\.ROUTES\[(\d+)\]", source)}
        if re.search(r"\bpost\(URL\b", source):
            found.add(sys.modules[case.__module__].URL)
        return found

    def test_the_test_that_is_named_for_a_route_exists_and_sends_to_it(self):
        requests, _no_test = self._tables()
        for url, (case, name) in requests.items():
            with self.subTest(url):
                self.assertTrue(callable(getattr(case, name, None)), (case.__name__, name))
                self.assertIn(url, self._addresses_in(case, name))
                self.assertIn("REQUESTS", inspect.getsource(case))

    @override_settings(**SETTINGS)
    def test_the_routes_behind_which_no_test_of_the_registry_runs(self):
        _requests, no_test = self._tables()
        column = [3.1, 4.7, 5.2, 5.9, 6.4, 7.7, 8.0, 9.6, 30.5]
        normality = self.client.post("/api/guardian/validate/normality/", data=json.dumps({"data": column}), content_type="application/json")
        outliers = self.client.post("/api/guardian/detect/outliers/", data=json.dumps({"data": column}), content_type="application/json")
        self.assertEqual((normality.status_code, outliers.status_code), (200, 200))
        # the name of a test of the registry stands nowhere in either answer, and the second holds no p-value
        for answer in (normality.json(), outliers.json()):
            written = json.dumps(answer)
            self.assertEqual([name for name in procedures.REGISTRY if f'"{name}"' in written], [])
            self.assertEqual([key for key in ("selected", "procedure", "final_test", "requested") if key in answer], [])
        self.assertNotIn("p_value", json.dumps(outliers.json()))
        self.assertEqual(sorted(no_test), ["/api/guardian/detect/outliers/", "/api/guardian/export/pdf/", "/api/guardian/validate/normality/"])

