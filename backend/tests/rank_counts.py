"""The exact null distributions of the two rank tests, counted in whole numbers.

A helper for the tests, not a test. It shares no step with the router, not even the ranking: the
midranks are found by one pass over the sorted values, and one big integer holds a polynomial whose
coefficient of x ** s is the number of arrangements with rank sum s (in doubled midranks, which are
whole numbers). Nothing is rounded anywhere, so a tail is a fraction of two whole numbers.
"""
import math
from fractions import Fraction


def doubled_midranks(values):
    """Twice the midrank of every value, in the order given."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for i in order[start:end + 1]:
            out[i] = (start + 1) + (end + 1)          # twice the mean of the positions start + 1 .. end + 1
        start = end + 1
    return out


def _coefficients(poly, width, n_terms):
    raw = poly.to_bytes(width * n_terms + 8, "little")
    return [int.from_bytes(raw[i * width:(i + 1) * width], "little") for i in range(n_terms)]


def signed_rank_tails(differences):
    """For the non-zero differences: the share of the patterns of signs whose positive ranks sum to at
    most the observed sum, and to at least it. (lower, upper), as fractions."""
    d = [v for v in differences if v != 0]
    ranks = doubled_midranks([abs(v) for v in d])
    shared = math.gcd(*ranks)
    ranks = [r // shared for r in ranks]
    observed = sum(r for r, v in zip(ranks, d) if v > 0)
    width = (len(d) + 8) // 8 + 1                     # bytes for a count of up to 2 ** n patterns
    poly = 1
    for r in ranks:
        poly += poly << (8 * width * r)               # times (1 + x ** r)
    counts = _coefficients(poly, width, sum(ranks) + 1)
    assert sum(counts) == 2 ** len(d)
    return Fraction(sum(counts[:observed + 1]), 2 ** len(d)), Fraction(sum(counts[observed:]), 2 ** len(d))


def rank_sum_tails(x, y):
    """The share of the allocations of the pooled midranks in which the rank sum of x is at most the
    observed one, and at least it. (lower, upper), as fractions.

    The allocations are counted for the smaller of the two groups: the values that are not given to
    one group are given to the other.
    """
    ranks = doubled_midranks(list(x) + list(y))
    n1, n = len(x), len(x) + len(y)
    observed_x = sum(ranks[:n1])
    k = min(n1, n - n1)
    observed = observed_x if k == n1 else sum(ranks) - observed_x
    allocations = math.comb(n, k)
    width = (allocations.bit_length() + 7) // 8 + 1
    polys = [1] + [0] * k                             # polys[j]: the ways to choose j values, by their rank sum
    for r in ranks:
        for j in range(k, 0, -1):
            if polys[j - 1]:
                polys[j] += polys[j - 1] << (8 * width * r)
    counts = _coefficients(polys[k], width, sum(sorted(ranks)[n - k:]) + 1)
    assert sum(counts) == allocations
    lower, upper = Fraction(sum(counts[:observed + 1]), allocations), Fraction(sum(counts[observed:]), allocations)
    return (lower, upper) if k == n1 else (upper, lower)


def twice_the_smaller(lower, upper):
    return min(Fraction(1), 2 * min(lower, upper))


def u_of_the_first(x, y):
    """The Mann-Whitney statistic of x, as a fraction."""
    ranks = doubled_midranks(list(x) + list(y))
    return Fraction(sum(ranks[:len(x)]), 2) - Fraction(len(x) * (len(x) + 1), 2)
