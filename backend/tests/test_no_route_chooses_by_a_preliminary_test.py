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
engine's route with all 18 procedures, and Guardian's check with its JSON export. The
differential-expression route has its 500 requests in
``tests/test_genomics_one_test_for_every_gene.py``. NOT HERE YET: the question route, the route of
the volcano plot and the three routes of the manuscript verifier.
"""

import json
import math
from itertools import combinations
from unittest import mock

import numpy as np
from django.test import TestCase, override_settings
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


def spearman(x, y):
    """Pearson's formula on the ranks, with the t approximation."""
    return pearson(ranks(x), ranks(y))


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
    """Pearson's chi-square statistic of independence, and with Yates' continuity correction."""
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
            elif form == 3:
                a, b = pairs_of(rng, kind)
                body = {"test_type": "paired", "data1": a.tolist(), "data2": b.tolist()}
                expected, other = one_sample_t(a - b, 0.0), welch_t(a, b)
                rejected, rival = normality_rejected(a - b), signed_rank_exact(a - b)
            else:
                a = one_sample_of(rng, kind)
                body = {"test_type": "one_sample", "data1": a.tolist(), "mu": 9.0}
                expected, other = one_sample_t(a, 9.0), one_sample_t(a, 0.0)
                rejected, rival = normality_rejected(a), signed_rank_exact(a - 9.0)
            answer = self.post(self.URL, body)
            result = answer["high_precision_result"]
            self.assertEqual(answer["test_type"], body["test_type"])
            if expected is None:
                # Whichever of the two t-tests an unnamed request gets, it gets it whatever the data.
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
        self.assertEqual(len(unnamed), 1, unnamed)
        halves.check(self)


@override_settings(**SETTINGS)
class TheAnovaRoutesTest(Posts, TestCase):
    def test_five_hundred_random_requests_to_the_general_route(self):
        rng = np.random.default_rng(3902)
        halves = Halves()
        for request in range(REQUESTS):
            kind, form = kind_of(request), (request // 2) % 3
            if form == 2:
                conditions = conditions_of(rng, kind)
                answer = self.post("/api/v1/stats/anova/", {"anova_type": "repeated_measures", "groups": [c.tolist() for c in conditions]})
                self._repeated_measures(answer, conditions, kind, halves)
                continue
            groups = groups_of(rng, kind, int(rng.integers(3, 6)))
            body = {"groups": [g.tolist() for g in groups]}
            if form == 0:
                body["anova_type"] = "one_way"
            answer = self.post("/api/v1/stats/anova/", body)
            result = answer["high_precision_result"]
            _f, df1, df2, p = one_way_f(groups)
            self.assertEqual(answer["anova_type"], "one_way")
            self.assertTrue(close(result["p_value"], p), (kind, result["p_value"], p))
            self.assertEqual((result["df_between"], result["df_within"]), (df1, df2))
            rivals = (welch_f(groups)[3], kruskal_wallis(groups)[1])
            halves.add(kind, normality_rejected(*groups) or variances_rejected(groups),
                       not any(close(result["p_value"], rival) for rival in rivals))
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
    # On a 2 x 2 table the engine's chi-square test carries Yates' continuity correction.
    return {"observed": table.tolist()}, {"declared_independent": True}, chi_square(table, shape == (2, 2))[1], smallest_expected_count(table) < 5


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
