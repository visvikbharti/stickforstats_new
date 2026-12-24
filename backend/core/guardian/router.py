"""
The router: whether the requested procedure runs, decided from the declared design and from the
procedure's own assumptions (v1.3.0).

`route(name, context)` returns a `Decision`. Three rules hold for every request:

* The test that runs is the test that was requested. Guardian stops a request and names the
  test that fits; it does not substitute one. The single exception is an exact computation of the
  same hypothesis in place of an approximation that failed: Fisher's exact test for a chi-square
  request on a sparse 2 x 2 table.
* What was declared is settled first: the unit of analysis, then the outcome type. Until it is,
  nothing is computed from the data, so an undeclared request gets the same answer whatever the
  data look like.
* Nothing is reported as clear, satisfied or scored unless every assumption of the procedure was
  assessed. A check that could not be made is handled like a violation of the same assumption:
  never as a pass, and never more strictly than the violation it stands in for.

A test is named only after a probe (`route(..., _probe=True)`) has shown that it would itself
run on the same input; a probe computes only what can stop a test.

The procedures and their assumptions are in procedures.py. The distributional checks that
already exist as validators in guardian_core.py are bound to the registry's names near the end
of this file. The tests themselves are run by the engine that calls `route()`. The last part is
the entry point for a matrix of features (many genes, two groups of samples): one decision for the
whole matrix, and no test chosen feature by feature.
"""
import datetime
import decimal
import fractions
import hashlib
import itertools
import json
import math
import numbers
import unicodedata
import warnings
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Callable, Dict, Hashable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from scipy import stats

from core.utils.normality_statistic import (
    ANDERSON_DARLING_SMALLEST_P,
    SHAPIRO_WILK_LARGEST_N,
    anderson_darling,
    normality_test_for,
)

from .guardian_core import (
    MIN_N_HOMOSCEDASTICITY,
    MIN_N_LAG1,
    GuardianInputError,
    SimilarShapesValidator,
)
from .outcomes import SEVERITIES, SEVERITY_CODE, CheckOutcome, Reason, Status, outcome_from_legacy
from .p_values import p_clause
from .procedures import (
    FAMILIES,
    MATCHED_FAMILIES,
    ONE_SAMPLE_FORM,
    REGISTRY,
    TWO_CONDITION_FORM,
    UNDEFINED_RULES,
    UNIT_OF_ANALYSIS,
    AssumptionSpec,
    ProcedureSpec,
    resolve,
)


# ---------------------------------------------------------------------------
# 1. Severity policy: every threshold in one object
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SeverityPolicy:
    """Every threshold in one place.

    The grading defaults reproduce NormalityValidator, VarianceHomogeneityValidator
    and ContextualSeverityAdjuster of guardian_core.py for non-degenerate data;
    tests/test_guardian_router.py compares the two on random data. A severity
    does not pick the test. It decides how loudly a violation is reported.
    """
    normality_critical_divisor: float = 10.0  # critical when p < alpha / divisor
    clt_min_n: int = 30                       # smallest group at or above this: downgrade one level
    variance_ratio_warning: float = 2.0
    variance_ratio_critical: float = 4.0
    anova_balance_ratio: float = 1.5          # k groups: max n / min n at or below this: critical -> warning
    borderline_p: float = 0.01                # any critical with p above this: critical -> warning
    min_n_normality: int = 3                  # Shapiro-Wilk is undefined below 3
    min_distinct_normality: int = 3           # below this W reflects the tie pattern, not the shape
    min_n_variance: int = 3                   # median-centred Levene is degenerate at n = 2
    require_declared_unit: bool = True        # strict: the unit of analysis must be declared, for every procedure
    min_n_far_value: int = 3                  # a studentized residual needs 2 degrees of freedom
    min_distinct_far_value: int = 3           # of two values, the one that stands alone is always "far"


DEFAULT_POLICY = SeverityPolicy()
# The alternative that was not adopted: an undeclared design is reported, and does not stop the
# analysis. Kept so that the switch stays tested. The cascade engine uses it until its callers can
# declare the unit of analysis; nothing else should.
SCOPED_POLICY = replace(DEFAULT_POLICY, require_declared_unit=False)


def normality_severity_code(p_min, n_min, alpha: float, policy: SeverityPolicy = DEFAULT_POLICY):
    """Severity code (0 none, 1 minor, 2 warning, 3 critical) for a normality p-value.
    Vectorised, so the simulation and the genomics summary call the same function."""
    p = np.asarray(p_min, dtype=float)
    n = np.asarray(n_min)
    code = np.where(p < alpha, np.where(p < alpha / policy.normality_critical_divisor, 3, 2), 0)
    code = np.where((n >= policy.clt_min_n) & (code > 0), code - 1, code)
    code = np.where((code == 3) & (p > policy.borderline_p), 2, code)
    return code if code.ndim else int(code)


def variance_severity_code(p, ratio, alpha: float, *, k_groups: int = 2, n_max=None, n_min=None,
                           policy: SeverityPolicy = DEFAULT_POLICY):
    """Severity code for a Brown-Forsythe p-value and a max/min variance ratio."""
    p = np.asarray(p, dtype=float)
    r = np.asarray(ratio, dtype=float)
    by_ratio = np.where(r > policy.variance_ratio_critical, 3, np.where(r > policy.variance_ratio_warning, 2, 1))
    code = np.where(p < alpha, by_ratio, 0)
    if k_groups > 2 and n_max is not None and n_min is not None:
        balanced = np.asarray(n_max) / np.asarray(n_min) <= policy.anova_balance_ratio
        code = np.where(balanced & (code == 3), 2, code)
    code = np.where((code == 3) & (p > policy.borderline_p), 2, code)
    return code if code.ndim else int(code)


# ---------------------------------------------------------------------------
# 2. Context and guarded diagnostics
# ---------------------------------------------------------------------------
class GuardianExecutionError(RuntimeError):
    """A selected procedure did not return a finite p-value."""


class UnboundDiagnosticError(RuntimeError):
    """A procedure needs a diagnostic that has not been bound to an existing validator."""


OUTCOME_TYPES = (None, "continuous", "ordinal", "count", "binary")


# Where a matched declaration came from, and what the outcome then says. "declared": the caller
# stated that row i is the same unit in every column. The other two: nobody stated it; it was read
# from the test, which is a paired or blocked one. A check of a manuscript reads it from the test
# the authors reported; the interface reads it from the test the user chose.
MATCHED_SOURCES = {
    "declared": ("declared", "Matching was declared by the user; it was not verified."),
    "reported_test": ("declared, read from the reported test, not verified",
                      "Matching was read from the reported test, which is a paired or blocked test. "
                      "It was not declared here and it was not verified."),
    "requested_test": ("declared, read from the requested test, not verified",
                       "Matching was read from the requested test, which is a paired or blocked test. "
                       "It was not declared separately and it was not verified."),
}
# Said when the rows a procedure analyses hold no variation in any group.
NOTHING_VARIES = "every group is constant in the rows analysed; there is no within-group variation to test."
# What a rank test says of values that it reads as one value and that differ by more than rounding.
# It reads 12 significant digits, which reach up to one part in
# 10 ** 11, and what is counted as rounding lies within one part in 10 ** 12.
# Between the two a variable is one value as it is ranked and several as its values are counted.
READ_AS_ONE_VALUE = ("Values that differ only beyond their first 12 significant digits are one value for a rank test: "
                     "it reads no more of a value. If those differences are real, measure the data from an origin that "
                     "shows them within 12 digits (times, for instance, from the first of them) and request the test again.")
NOTHING_VARIES_AS_RANKED = ("every group is constant in the rows analysed, as its values are counted or as a rank test "
                            "reads them; there is no within-group variation to test. " + READ_AS_ONE_VALUE)
# Rank tests. Within these sizes the p-value is exact, with ties given the ties; outside them it
# is the normal approximation with the correction for ties. The sizes are set by what the count
# costs, and they are the same with and without ties: a single tie must not move a sample from
# the exact method to an approximation that rejects too often (7.8% at a nominal 5% for 21
# differences of one size).
SIGNED_RANK_EXACT_UP_TO = 500             # non-zero differences
MANN_WHITNEY_EXACT_BOTH_UP_TO = 50        # both groups have at most this many values, or
MANN_WHITNEY_EXACT_SMALLER_UP_TO = 8      # the smaller group has at most this many
MANN_WHITNEY_EXACT_LARGER_UP_TO = 1_000   # and the larger group at most this many
# The two counts refuse a sample that would take more additions than this: a few seconds, and
# never more than a quarter of a gigabyte. The sizes above need less than a tenth of it. The limit
# is for a caller that reaches the two functions with other sizes: 600 against 600 without ties
# would ask for 2.6 GB of memory before the first addition, and for twice that during it.
EXACT_COUNT_ADDITIONS_AT_MOST = 2 ** 31
# The Mann-Whitney count holds numbers of allocations in double precision, and there are
# C(n1 + n2, n1) of them. The sizes above stay below 1e30. A thousand equal values against a
# thousand pass the limit on additions, because equal values share one rank, and have 2e600
# allocations: the count would overflow.
EXACT_COUNT_WAYS_AT_MOST = 2 ** 1000
TOO_LARGE_TO_COUNT = "this sample is too large for the exact count"
ALTERNATIVES = ("two-sided", "less", "greater")
# A rank correlation. With at most this many pairs every ordering of one variable
# against the other is counted, ties included: 9! = 362,880 orderings. R's cor.test is exact for
# Spearman's rho up to the same size.
RANK_CORRELATION_EXACT_UP_TO = 9
# Kendall's tau without ties is counted by the pairs that stand out of order, for fewer than 50
# pairs. That is where R's cor.test stops being exact by default.
KENDALL_EXACT_WITHOUT_TIES_UP_TO = 49
# With tied values, 10 to 49 pairs are counted exactly where the orderings of one variable against
# the other that give different data can be listed: n! divided by the orderings inside every group
# of equal values. 362,880 is 9!, what is listed for 9 pairs without ties. Ten pairs
# of two values each, five and five, have 252 such orderings; the t approximation gave them
# p = 0.00000055 where the count gives 0.0079.
RANK_CORRELATION_EXACT_WITH_TIES_UP_TO = 49
RANK_CORRELATION_ORDERINGS_AT_MOST = 362_880
# Where the orderings that differ number more than e ** 800, twice their inverse is below the
# smallest number double precision holds, and they are not counted.
ORDERINGS_NOT_COUNTED_ABOVE_LOG = 800.0
CHI_SQUARE_METHOD = "Pearson's chi-square, no continuity correction"
# Rules that change a result and no decision. Part of the fingerprint, like CODE_RULES.
RESULT_RULES = (
    "values that are equal up to rounding are ranked as ties",
    "a rank test is exact, given the ties, within the sizes this fingerprint lists",
    "the method of a rank test is chosen here and named in the result",
    "an exact two-sided p-value is twice the smaller tail",
    "the tails of an exact count are summed with correct rounding",
    "a feature of a matrix is graded on its own usable values",
    "an outcome type nobody declared is reported once for a matrix, from the values that are tested",
    "a chi-square test has no continuity correction, and the result names the method",
    "a rank correlation is exact, given the ties, within the sizes this fingerprint lists",
    "no approximate p-value of a rank correlation is below the smallest exact one, given the ties",
    "Spearman's rho is computed from the ranks, in whole numbers",
    "a value is ranked as it is written with 12 significant digits, never coarser than whole numbers",
    "the differences of whole numbers are taken as they are, at every size",
    "a statistic that is no number is an error of execution, never a result",
    "the Kruskal-Wallis and the Friedman statistic are computed from the ranks, in whole numbers",
    "a p-value that rounding put above 1 is 1; any other p-value outside 0 to 1 is an error of execution",
)
# Rules that can change a decision and live in the code, not in the registry or the policy. They
# are part of the fingerprint: a decision made before one of them existed carries another ruleset.
CODE_RULES = (
    "rows without variation stop the request in the router",
    "a variance statistic without a denominator is not evaluable",
    "a check that returns no outcome is not evaluable",
    "one column under a matched test is decided by the rule for one row per unit",
    "columns of pandas with unlike row labels are not paired by position",
    "a rank test counts its values as it ranks them",
    "ordinary least squares stops where it returns no test",
    "one comparison says whether values differ beyond rounding, wherever they are counted",
)

ROW_ALIGNED = ("matched", "blocked", "correlation", "regression")   # families whose columns share rows
# Two rows always give a correlation of exactly +1 or -1, and scipy returns no p-value for a rank
# correlation of two rows.
MIN_COMPLETE_ROWS = {"correlation": 3, "regression": 3}
RELATIVE_TOLERANCE = 1e-12
# Sums of fourth powers (the Greenhouse-Geisser epsilon) must neither overflow nor underflow.
# Values beyond these limits are refused at input, with the advice to use another unit.
MAGNITUDE_LIMITS = (1e-50, 1e50)
SMALLEST_SPREAD = 1e-150   # the square of anything smaller underflows, so its variance is exactly zero
LARGEST_EXACT_COUNT = 2.0 ** 53
# Fisher's exact test comes from SciPy, which sets no largest table. Above this total SciPy returns
# no p-value or a wrong one: for integer counts with a total of 1e10 SciPy 1.17.1 gave a negative
# odds ratio with p = 1, and SciPy 1.11.3 gave no p-value at 1e13. Up to this total the p-value is
# compared with exact rational arithmetic in the tests.
FISHER_LARGEST_TOTAL = 2 ** 31 - 1


def _flat(values: Any, scale: Optional[float] = None) -> bool:
    """No variation beyond rounding. The range is compared with the size of the numbers it came
    from, never with exactly zero: 10.1 - 0.1 and 20.1 - 10.1 differ in the last bit, and a paired
    t-test on such "differences" returned t = -4e15."""
    x = np.asarray(values, dtype=float)
    if x.size == 0:
        return True
    size = float(np.max(np.abs(x))) if scale is None else float(scale)
    with np.errstate(over="ignore"):      # two doubles of unlike sign can lie further apart than the largest double: that is variation, and no warning
        return float(np.ptp(x)) <= max(RELATIVE_TOLERANCE * size, SMALLEST_SPREAD)


def _pieces(x: np.ndarray, tolerance: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sorted values cut where a value lies beyond the tolerance of its neighbour: the first and
    the last index of every piece, and which pieces are wider than the tolerance. Beyond the
    tolerance is a difference above it, the comparison of `_flat`."""
    with np.errstate(over="ignore"):      # two doubles of unlike sign can lie further apart than the largest double: beyond any tolerance
        cuts = np.flatnonzero(x[1:] - x[:-1] > tolerance)
        first, last = np.concatenate(([0], cuts + 1)), np.concatenate((cuts, [x.size - 1]))
        return first, last, np.flatnonzero(x[last] - x[first] > tolerance)


def _next_beyond(x: np.ndarray, start: int, stop: int, tolerance: float) -> int:
    """The first index after `start`, up to `stop`, whose value lies beyond the tolerance of
    x[start]: its difference from x[start] is above the tolerance, the comparison of `_flat`.
    `stop + 1` if there is none. x is sorted, so the difference grows with the index, and
    bisection finds the place. A walk that looked for the first value above the rounded sum
    x[start] + tolerance counted one value where `_flat` saw two."""
    opener = float(x[start])
    low, high = start + 1, stop + 1
    while low < high:
        middle = (low + high) // 2
        if float(x[middle]) - opener > tolerance:
            high = middle
        else:
            low = middle + 1
    return low


def _as_one_value(values: Any, scale: float) -> np.ndarray:
    """The values, each replaced by the value that opened its cluster (the rule of `_distinct`), so
    that values which differ by rounding only come back equal. `scale` is the size of the numbers
    the values were computed from: the rounding noise of 5.4 - 5.1 has the size of 5.4, not of 0.3."""
    v = np.asarray(values, dtype=float).ravel()
    if v.size == 0:
        return v.copy()
    order = np.argsort(v, kind="stable")
    x = v[order]
    tolerance = max(RELATIVE_TOLERANCE * float(scale), SMALLEST_SPREAD)
    first, last, wide = _pieces(x, tolerance)
    opener = np.repeat(first, last - first + 1)        # for every value: where its piece begins
    for a, b in zip(first[wide], last[wide]):          # a chain is cut into clusters, as _distinct does
        start = int(a)
        while start <= b:
            stop = _next_beyond(x, start, int(b), tolerance)
            opener[start:stop] = start
            start = stop
    out = np.empty_like(x)
    out[order] = x[opener]
    return out


def _distinct(values: Any, stop_at: Optional[int] = None) -> int:
    """How many different values there are, where values that differ by rounding only are one
    value. 0.1 + 0.2 and 0.3 are one value. `_flat(x)` is `_distinct(x) <= 1`, for all finite
    values: both ask for a difference above the tolerance.

    A value belongs to the value that opened its cluster when it lies within the tolerance of it.
    With `stop_at` the answer is min(count, stop_at): a caller that asks "fewer than 3?" does not
    need the rest.

    The sorted values are cut where a value lies beyond the tolerance of its neighbour; such a
    value always opens a cluster. A piece no wider than the tolerance is one value. Only a wider
    piece (a chain of values, each within the tolerance of the next) is walked, by bisection from
    the first value of one cluster to the first value of the next. Data without such chains cost
    no step in Python."""
    x = np.sort(np.asarray(values, dtype=float).ravel())
    if x.size == 0:
        return 0
    tolerance = max(RELATIVE_TOLERANCE * float(np.max(np.abs(x))), SMALLEST_SPREAD)
    first, last, wide = _pieces(x, tolerance)
    count = int(first.size)
    for a, b in zip(first[wide], last[wide]):
        if stop_at is not None and count >= stop_at:
            break
        opened = _next_beyond(x, int(a), int(b), tolerance)
        while opened <= b:          # a piece ends at a cut, and the walk stays within it
            count += 1
            opened = _next_beyond(x, opened, int(b), tolerance)
    return count if stop_at is None else min(count, stop_at)


def _size_of(*arrays: np.ndarray) -> float:
    return max((float(np.max(np.abs(a))) for a in arrays if a.size), default=0.0)


def _has(value: Any, name: str) -> bool:
    try:
        return hasattr(value, name)
    except Exception:                     # an object that fails when it is asked what it has
        return False


def _says_what_it_holds(value: Any) -> bool:
    """An array or a number of numpy, or a column or a table of pandas."""
    return _has(value, "dtype") or _has(value, "dtypes")


def _plain(value: Any) -> Any:
    """A list or a tuple of a class of its own (a named tuple) as the list or the tuple it is built
    on. It is read by the methods of list and tuple themselves, which such a class cannot replace:
    what the class says of its own length or of its own items is not asked."""
    if isinstance(value, list) and type(value) is not list:
        return list(list.__iter__(value))
    if isinstance(value, tuple) and type(value) is not tuple:
        return tuple(tuple.__iter__(value))
    return value


def _can_be_walked(value: Any) -> bool:
    """By its own iterator, or item by item from 0: the two ways in which Python walks."""
    return _has(value, "__iter__") or _has(value, "__getitem__")


def _items(value: Any) -> Optional[List[Any]]:
    """The items of what is read as a list of one dimension, and None for everything else.

    What the gate walks through: a list, a tuple or a range of Python, and what says
    what it holds. Nothing else is walked. A generator can be read once only and need not end, a
    set has no order, and raw memory read byte by byte gives numbers that nobody sent."""
    value = _plain(value)
    if type(value) in (list, tuple, range):
        return list(value)
    if _says_what_it_holds(value):
        try:
            a = np.asarray(value)
        except Exception:                 # whatever numpy cannot lay out as an array
            return None
        return list(a) if a.ndim == 1 else None
    return None


def _text_of(value: Any) -> Optional[str]:
    """The text, for a text of Python or of numpy, and None for everything else. A class of its own
    that is built on str can answer every comparison with yes."""
    kind = type(value)
    return value if kind is str else str(value) if kind is np.str_ else None


def _yes_or_no(value: Any, name: str) -> bool:
    """A declaration is True or False. Python's own reading of anything else is a
    design that nobody declared: to Python "no", 2, [False] and NaN are all true."""
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    raise GuardianInputError(f"{name} must be True or False")


# What the input gate says of values it does not read as numbers. Left to numpy's own conversion,
# "1_000" was 1000 and "nan" a missing value, True was 1, a complex number lost its imaginary
# part, and a date became a count of nanoseconds.
NOT_NUMBERS = "the data hold values that are not numbers"
TABLE_NOT_COUNTS = ("a contingency table holds counts; these values are not whole numbers "
                    "(percentages and means cannot be tested this way)")
NOT_READ_AS_A_LIST = ("the data must come as a list, a tuple or an array of numbers; a generator, a set, a mapping "
                      "or another container is not read")
ROWS_OF_UNEQUAL_LENGTH = "the rows do not hold the same number of values; a table needs one length for every row"
TEXT_NOT_NUMBERS = "the data hold text, not numbers; send every value as a number"
BOOLEANS_NOT_NUMBERS = "the data hold True and False, not numbers; for a binary outcome send the table of counts"
COMPLEX_NOT_NUMBERS = "the data hold complex numbers; a test needs real numbers"
DATES_NOT_NUMBERS = "the data hold dates or times, not numbers; express them as numbers in one unit"
BEYOND_DOUBLE_PRECISION = ("the values are too large or too small in magnitude for double-precision "
                           "arithmetic; express them in another unit")
INFINITE_VALUES = "infinite values in the data; no assumption can be assessed"
WHOLE_NUMBERS_READ_AS_ONE = ("the data hold two different whole numbers that double precision reads as one "
                             "number: above 2**53 (9,007,199,254,740,992) it cannot tell neighbours apart")
CATEGORIES_NOT_NUMBERS = ("the data are categories of pandas, not numbers; a category has no size, whatever "
                          "its label looks like")
ROW_LABELS_DIFFER = ("the columns carry row labels of pandas that differ; values are paired by their position "
                     "here, so bring the rows of the columns into one order first")
GROUPS_NOT_A_LIST = ("groups must be a list with one list of numbers per group; a table, a text or a mapping "
                     "does not say which values form a group")
MATRIX_NOT_A_TABLE = "the matrix must be a table of numbers: one row per feature, one column per sample"
MATRIX_WITHOUT_FEATURES = "the matrix holds no feature: it has no row"
MATRIX_WITHOUT_SAMPLES = "the matrix holds no sample: its rows are empty"
NO_FEATURE_TO_TEST = ("no feature of the matrix can be tested: each has fewer than 2 usable values in a group, "
                      "values beyond double precision, or no variation in either group")
_DATES = (datetime.date, datetime.time, datetime.timedelta, np.datetime64, np.timedelta64)


def _only_numbers(values: Any, nested: bool = True) -> bool:
    """A list or a tuple, or one of lists or tuples, in which every value has the type of a number.
    True and False have the type bool, which Python counts among the whole numbers; here it is not
    one. numpy would turn [1.5, True] into [1.5, 1.0] before anyone could see the True."""
    if type(values) not in (list, tuple):
        return False
    kinds = set(map(type, values))
    if all(_plain_number(kind) for kind in kinds):
        return True
    return nested and all(_only_numbers(row, nested=False) for row in values)


def _plain_number(kind: type) -> bool:
    """A float or a whole number of Python, or a number of numpy that double precision holds as it
    is or rounds to its neighbour. Every other kind of number (a Fraction, a long double, a class
    of its own) is read value by value, so that one that falls outside double precision is seen."""
    if kind in (float, int):
        return True
    return issubclass(kind, (np.floating, np.integer)) and np.dtype(kind).itemsize <= 8


class _BelowEveryDouble(GuardianInputError):
    """A value that is not zero and would be read as zero. Its sentence is the one of every value
    beyond double precision; a table of counts says of such a cell that it is no whole number."""


def _refuse_beyond_a_double(value: Any, number: float) -> None:
    """`value` read as `number`: not zero and read as zero, or finite and read as infinite.
    Decimal("1e-400") and a small Fraction become 0.0, a long double of 1e400
    becomes infinity."""
    try:
        below = number == 0.0 and bool(value != 0)
        above = math.isinf(number) and not bool(value == math.inf or value == -math.inf)
    except Exception:                     # a number of a class of its own that cannot be compared
        raise GuardianInputError(NOT_NUMBERS) from None
    if below:
        raise _BelowEveryDouble(BEYOND_DOUBLE_PRECISION)
    if above:
        raise GuardianInputError(BEYOND_DOUBLE_PRECISION)


def _large_whole_numbers(values: Any, found: List[int]) -> None:
    """Adds to `found` every value of `values` that is a whole number of size 2**53 or more, as
    the whole number that was supplied: before double precision rounds it. A decimal number of
    that size is a whole number too. What is not a number is passed over; the gate has its own
    sentence for it."""
    values = _plain(values)
    if isinstance(values, np.ma.MaskedArray):
        values = values.compressed()
    if type(values) in (list, tuple, range):
        for value in values:
            _large_whole_numbers(value, found)
        return
    if _says_what_it_holds(values) and getattr(values, "ndim", 0):
        try:
            a = np.asarray(values)
        except Exception:
            return
        if a.dtype.kind in "iuf":
            a = a[np.isfinite(a)] if a.dtype.kind == "f" else a.ravel()
            with np.errstate(over="ignore"):
                large = a[np.abs(a.astype(float)) >= LARGEST_EXACT_COUNT]
            found.extend(int(value) for value in large.tolist())
        elif a.dtype.kind == "O":
            for value in a.ravel().tolist():
                _large_whole_numbers(value, found)
        return
    if isinstance(values, (bool, np.bool_)) or not isinstance(values, (numbers.Real, decimal.Decimal)):
        return
    try:
        if abs(values) >= 2 ** 53 and values == int(values):
            found.append(int(values))
    except Exception:                     # infinite, not a number, or of a class that cannot be compared
        return


def _refuse_whole_numbers_read_as_one(*columns: Any) -> None:
    """Two different whole numbers that become one double. 2**53 + 1 is read as
    2**53: in one column, or in two groups that are ranked together, two values that differ would
    be a tie. One large whole number alone is rounded like every other
    number, and is read."""
    found: List[int] = []
    for column in columns:
        _large_whole_numbers(column, found)
    read_as: Dict[float, int] = {}
    for whole in found:
        try:
            number = float(whole)
        except OverflowError:             # beyond 1.8e308: refused by its own sentence
            continue
        if read_as.setdefault(number, whole) != whole:
            raise GuardianInputError(WHOLE_NUMBERS_READ_AS_ONE)


def _is_categories(value: Any) -> bool:
    """A column of pandas of categories, or a table with one. numpy reads the labels
    of the categories, so categories labelled 1, 2 and 3 would pass for numbers."""
    try:
        if _has(value, "dtype"):
            kinds = [value.dtype]
        elif _has(value, "dtypes"):
            kinds = list(value.dtypes)
        else:
            return False
    except Exception:
        return False
    return any(type(kind).__name__ == "CategoricalDtype" for kind in kinds)


def _row_labels(value: Any) -> Optional[List[Any]]:
    """The row labels of a column of pandas, and None for everything else."""
    if isinstance(value, np.ndarray) or not (_has(value, "index") and _has(value, "dtype")
                                             and _has(value, "to_numpy")):
        return None
    try:
        return list(value.index)
    except Exception:
        return None


def _same_label(first: Any, second: Any) -> bool:
    """Is this one row label? A missing label (NaN, NaT) is not equal to itself, and two of them
    in the same place are the same label: the columns of one table share their index, and they
    were refused when that index held a missing label."""
    if isinstance(first, tuple) and isinstance(second, tuple):              # the labels of an index of several levels
        return len(first) == len(second) and all(map(_same_label, first, second))
    if first is second:
        return True
    equal = first == second
    if isinstance(equal, (bool, np.bool_)):
        if equal:
            return True
        missing = (first != first, second != second)
        return all(isinstance(m, (bool, np.bool_)) and bool(m) for m in missing)
    return False


def _labels_differ(columns: Sequence[Any]) -> bool:
    """Do two of the columns carry row labels of pandas that differ, in a label or in the order?
    pandas pairs two columns by their labels; here they are paired by position. With labels in
    opposite order a correlation of -1 was reported as +1."""
    labelled = [labels for labels in map(_row_labels, columns) if labels is not None]
    try:
        return any(len(labels) != len(labelled[0]) or not all(map(_same_label, labels, labelled[0]))
                   for labels in labelled[1:])
    except Exception:                     # labels that cannot be compared are not known to agree
        return True


def _refuse_rows_not_read(rows: Sequence[Any]) -> None:
    """Inside a list: a row is a list, a tuple, a range or an array. Any other
    container is refused before numpy walks through it; a text keeps its own sentence. Rows of
    different lengths are not a table."""
    lengths, single_values, not_read = set(), False, False
    for row in rows:
        if type(row) in (list, tuple, range):
            lengths.add(len(row))
        elif _says_what_it_holds(row):
            if getattr(row, "ndim", 0):   # an array or a column; a number of numpy is one value
                try:
                    lengths.add(len(row))
                except Exception:
                    raise GuardianInputError(NOT_NUMBERS) from None
            else:
                single_values = True
        elif _can_be_walked(row) and not isinstance(row, (str, bytes, bytearray)):
            not_read = True
        else:
            single_values = True
    if not_read:
        # Among single values it is a value that is not a number. In the place of a row it is a
        # row that is not read.
        raise GuardianInputError(NOT_NUMBERS if single_values else NOT_READ_AS_A_LIST)
    if len(lengths) > 1 and not single_values:
        raise GuardianInputError(ROWS_OF_UNEQUAL_LENGTH)


def _number_or_missing(value: Any) -> float:
    """One value that numpy did not read as a number. None and pandas' NA are missing values, a
    number is itself, and everything else is refused for what it is."""
    if value is None:
        return math.nan
    if isinstance(value, (bool, np.bool_)):
        raise GuardianInputError(BOOLEANS_NOT_NUMBERS)
    if isinstance(value, (numbers.Real, decimal.Decimal)):
        try:
            number = float(value)
        except OverflowError:             # a whole number beyond 1.8e308
            raise GuardianInputError(BEYOND_DOUBLE_PRECISION) from None
        except (TypeError, ValueError):   # a signalling NaN
            raise GuardianInputError(NOT_NUMBERS) from None
        _refuse_beyond_a_double(value, number)
        return number
    if isinstance(value, (str, bytes, bytearray)):
        raise GuardianInputError(TEXT_NOT_NUMBERS)
    if isinstance(value, numbers.Complex):
        raise GuardianInputError(COMPLEX_NOT_NUMBERS)
    if isinstance(value, _DATES):
        raise GuardianInputError(DATES_NOT_NUMBERS)
    if _has(value, "__len__"):            # a list inside a column: rows of unequal length, for one
        raise GuardianInputError(NOT_NUMBERS)
    try:
        missing = bool(value != value)
    except (TypeError, ValueError):       # pandas' NA: its comparison has no truth value
        missing = True
    except Exception:                     # a value that fails when it is compared
        missing = False
    if not missing:
        raise GuardianInputError(NOT_NUMBERS)
    return math.nan


def _reaches_two_to_the_53(read: np.ndarray) -> bool:
    """Does a value that was read reach 2**53 in size? Below it every whole number is a double."""
    finite = read[np.isfinite(read)]
    return bool(finite.size) and float(np.max(np.abs(finite))) >= LARGEST_EXACT_COUNT


def _as_numbers(values: Any) -> np.ndarray:
    """What was supplied, in double precision, with NaN where a value is missing (`_read_numbers`),
    unless two different whole numbers of it became one double."""
    read = _read_numbers(values)
    if _reaches_two_to_the_53(read):
        _refuse_whole_numbers_read_as_one(values)
    return read


def _read_numbers(values: Any) -> np.ndarray:
    """What was supplied, in double precision, with NaN where a value is missing.

    Read: the whole and the decimal numbers of Python and numpy, and None or pandas' NA for a
    missing value. A masked value is a missing value. Refused, each with its own sentence: text (a
    number written as text too), True and False, complex numbers, dates and time spans."""
    if _only_numbers(values):
        try:
            return np.asarray(values, dtype=float)
        except OverflowError:             # a whole number beyond 1.8e308
            raise GuardianInputError(BEYOND_DOUBLE_PRECISION) from None
        except (TypeError, ValueError):   # rows of unequal length
            _refuse_rows_not_read(values)
            raise GuardianInputError(NOT_NUMBERS) from None
    if isinstance(values, (list, tuple)):
        values = [_plain(row) for row in _plain(values)]
        if _only_numbers(values):         # rows that are named tuples of numbers
            return _read_numbers(values)
        if any(_is_categories(row) for row in values):
            raise GuardianInputError(CATEGORIES_NOT_NUMBERS)
        _refuse_rows_not_read(values)
    elif not (isinstance(values, range) or _says_what_it_holds(values)):
        # Not a list, a tuple, a range or an array: it is not walked through.
        if _can_be_walked(values) and not isinstance(values, (str, bytes, bytearray)):
            raise GuardianInputError(NOT_READ_AS_A_LIST)
        return np.array(_number_or_missing(values))    # one value, or the sentence for what it is
    mask = np.ma.getmaskarray(values) if isinstance(values, np.ma.MaskedArray) else None
    held = values if mask is None else np.ma.getdata(values)
    if _is_categories(held):
        raise GuardianInputError(CATEGORIES_NOT_NUMBERS)
    try:
        # An array, or a column or a table of pandas, says what it holds. Anything else is taken
        # value by value, so that numpy turns nothing into a number on the way.
        says_what_it_holds = hasattr(held, "dtype") or hasattr(held, "dtypes")
        a = np.asarray(held) if says_what_it_holds else np.asarray(held, dtype=object)
    except Exception:                     # whatever numpy cannot lay out as an array
        raise GuardianInputError(NOT_NUMBERS) from None
    kind = a.dtype.kind
    if kind in "US":
        raise GuardianInputError(TEXT_NOT_NUMBERS)
    if kind == "b":
        raise GuardianInputError(BOOLEANS_NOT_NUMBERS)
    if kind == "c":
        raise GuardianInputError(COMPLEX_NOT_NUMBERS)
    if kind in "Mm":
        raise GuardianInputError(DATES_NOT_NUMBERS)
    if kind == "O":
        a = np.array([_number_or_missing(v) for v in a.ravel().tolist()], dtype=float).reshape(a.shape)
    elif kind == "f" and a.dtype.itemsize > 8:
        # A long double can hold what no double holds. numpy would read it as
        # infinity, with a warning, or as zero, without one.
        with np.errstate(over="ignore", under="ignore"):
            as_double = a.astype(float)
        if ((as_double == 0.0) & (a != 0)).any():
            raise _BelowEveryDouble(BEYOND_DOUBLE_PRECISION)
        if (np.isinf(as_double) & np.isfinite(a)).any():
            raise GuardianInputError(BEYOND_DOUBLE_PRECISION)
        a = as_double
    elif kind in "iuf":
        a = a.astype(float)
    else:
        raise GuardianInputError(NOT_NUMBERS)
    return a if mask is None else np.where(mask, np.nan, a)


# In double precision 2**53 and 2**53 + 1 are one number. A whole number that arrives as a float of
# that size or more may stand for either, so it cannot tell two units apart.
FIRST_AMBIGUOUS_IDENTIFIER = 2.0 ** 53


def _seen(text: str) -> str:
    """A text as the eye sees it: a letter with its accent in one form, no character
    without a width or a shape of its own (the categories Cf and Cc of Unicode: a zero-width space,
    a byte order mark, a control character), every kind of space one space, and none at the ends."""
    kept = []
    for character in unicodedata.normalize("NFC", text):
        if character.isspace():
            kept.append(" ")
        elif unicodedata.category(character) not in ("Cf", "Cc"):
            kept.append(character)
    return " ".join("".join(kept).split())


def _identifier(value: Any) -> Tuple[Optional[Hashable], Optional[str]]:
    """The identifier and None, for a value that can be one: a text of Python or numpy with a
    character in it, as it is written, or a whole number (of Python or numpy, or written as a
    Fraction or a Decimal), as a whole number of Python. Otherwise
    None and the fault: "missing" for None, a text without a character, NaN, NaT and pandas' NA,
    and else what the value is, for the sentence that refuses it.

    Only these kinds are compared with each other. A class of its own that is built
    on str or on a number can answer every comparison with yes, or fail when it is compared. A
    number with decimals is not an identifier: 0.1 + 0.2 and 0.3 are two units to Python. A float
    is a whole number below 2**53 or no identifier."""
    if value is None:
        return None, "missing"
    kind = type(value)
    text = _text_of(value)
    if text is not None:
        return (text, None) if _seen(text) else (None, "missing")
    if kind in (bool, np.bool_):
        return None, "True or False"
    if kind is int or issubclass(kind, np.integer):
        return int(value), None
    if kind is float or issubclass(kind, np.floating):
        number = float(value)
        if number != number:
            return None, "missing"
        if math.isinf(number):
            return None, "an infinite number"
        if number != math.floor(number):
            return None, "a number with decimals"
        if abs(number) >= FIRST_AMBIGUOUS_IDENTIFIER:
            return None, "a number of 2**53 or more that was not sent as a whole number"
        return int(number), None
    if isinstance(value, str):            # a class of its own that is built on str
        return None, f"a value of the type {kind.__name__}"
    if kind is fractions.Fraction:
        return (int(value), None) if value.denominator == 1 else (None, "a number with decimals")
    if kind is decimal.Decimal:
        if value.is_nan():
            return None, "missing"
        if value.is_infinite():
            return None, "an infinite number"
        return (int(value), None) if value == value.to_integral_value() else (None, "a number with decimals")
    if isinstance(value, (bytes, bytearray)):
        return None, "bytes"
    if isinstance(value, Mapping):
        return None, "a mapping"
    if isinstance(value, _DATES):
        return None, "missing" if bool(value != value) else "a date or a time"   # NaT is not itself
    if isinstance(value, (numbers.Number, decimal.Decimal)):
        return None, "a complex number" if isinstance(value, numbers.Complex) and not isinstance(
            value, numbers.Real) else f"a number of the type {kind.__name__}"
    if _has(value, "__len__"):
        return None, "a list of values"
    try:
        missing = bool(value != value)
    except (TypeError, ValueError):       # pandas' NA: comparing it has no truth value
        missing = True
    except Exception:                     # an object that fails when it is compared
        missing = False
    return None, "missing" if missing else f"a value of the type {kind.__name__}"


def _usable_identifiers(ids: Sequence[Sequence[Any]]) -> List[Tuple[Hashable, ...]]:
    """One way of writing for every unit. The unit of analysis is read from
    the identifiers by comparing them, so two ways of writing one unit are two units: the design
    then looks independent, and the test that assumes independence is let through. Returned: the
    identifiers as they are compared, a text as it was written and a whole number as a whole number
    of Python."""
    read = [[_identifier(value) for value in u] for u in ids]
    for i, found in enumerate(read):
        other = [fault for _, fault in found if fault not in (None, "missing")]
        if other:
            raise GuardianInputError("every identifier in unit_ids must be a text or a whole number; "
                                     f"group {i + 1} holds {other[0]}")
    # A row without an identifier has no unit. Read as it stands, None is one unit that owns
    # every such row, and NaN is a new unit in each row: both are designs nobody declared.
    for i, found in enumerate(read):
        without = sum(1 for _, fault in found if fault == "missing")
        if without:
            raise GuardianInputError(f"group {i + 1} has {without} row(s) without an identifier; give "
                                     "every row an identifier, or declare the design instead")
    usable = [tuple(identifier for identifier, _ in found) for found in read]
    # 1 and "1" are two units to Python. A column of identifiers that was read as numbers in one
    # group and as text in the other would turn a paired design into an independent one.
    texts = {isinstance(value, str) for u in usable for value in u}
    if len(texts) == 2:
        raise GuardianInputError("unit_ids hold texts and numbers; 1 and '1' are two units as they stand. "
                                 "Write every identifier as a text, or every one as a number")
    if texts == {True}:
        written: Dict[str, str] = {}
        for u in usable:
            for value in u:
                first = written.setdefault(_seen(value), value)
                if first != value:
                    raise GuardianInputError(f"unit_ids hold {ascii(first)} and {ascii(value)}, which look the "
                                             "same and are two units as they stand; write each unit one way")
    return usable


@dataclass(frozen=True)
class CheckContext:
    """`groups` is what the diagnostics and the tests see: no missing value, no infinity.
    `raw` and `unit_ids` are the values and identifiers as supplied, row for row; an identifier that
    is a whole number is a whole number of Python. The unit of analysis is read from the
    identifiers as supplied; a missing value does not change the design.
    """
    groups: Tuple[np.ndarray, ...]
    alpha: float = 0.05
    policy: SeverityPolicy = DEFAULT_POLICY
    unit_ids: Optional[Tuple[Tuple[Hashable, ...], ...]] = None  # as supplied: one ID per row, per group
    raw: Tuple[np.ndarray, ...] = ()    # as supplied; () means `groups` are the values as supplied
    listwise: bool = False              # `groups` hold the rows that are complete in every column
    missing: Tuple[str, ...] = ()       # what was removed for missing values, for this view of the data
    matched: bool = False               # declared: position i in every group is the same unit
    matched_source: str = "declared"    # a key of MATCHED_SOURCES: who said so
    declared_independent: bool = False  # declared: every row is a different unit
    outcome_type: Optional[str] = None  # declared: continuous | ordinal | count | binary
    sequential: bool = False            # rows are in genuine time or sequence order
    mu0: float = 0.0                    # one-sample null value
    table: Optional[np.ndarray] = None  # contingency table for the categorical procedures
    check_assumptions: bool = True      # False: skip the distributional diagnostics only
    notes: Tuple[str, ...] = ()
    row_labels_differ: bool = False     # two columns of pandas came with unlike row labels

    @property
    def sizes(self) -> Tuple[int, ...]:
        return tuple(int(g.size) for g in self.groups)

    @property
    def as_supplied(self) -> Tuple[np.ndarray, ...]:
        return self.raw if self.raw else self.groups

    def differences(self) -> np.ndarray:
        if len(self.groups) == 1:
            return self.groups[0] - self.mu0
        return self.groups[0] - self.groups[1]


def make_context(groups: Sequence[Any] = (), *, alpha: float = 0.05, unit_ids=None, matched: bool = False,
                 declared_independent: bool = False, outcome_type: Optional[str] = None,
                 sequential: bool = False, mu0: float = 0.0, table=None, check_assumptions: bool = True,
                 policy: SeverityPolicy = DEFAULT_POLICY, matched_source: str = "declared") -> CheckContext:
    """Clean the input once, loudly. Diagnostics never see NaN or infinity.

    Missing values are removed group by group here, which is right for independent groups. Columns
    that share rows (a correlation, a regression, a paired or blocked design) are cleaned row by
    row instead: for a declared matched design here, otherwise by `_prepare`, once the procedure
    says which kind of data it has.

    What is refused here is refused for what was supplied: a group with fewer than 2 values of its
    own, or data in which no group varies. What the rows that remain allow, once incomplete rows
    are gone, is judged by the router, in one place for every way of conveying the design.
    """
    matched = _yes_or_no(matched, "matched")
    declared_independent = _yes_or_no(declared_independent, "declared_independent")
    sequential = _yes_or_no(sequential, "sequential")
    check_assumptions = _yes_or_no(check_assumptions, "check_assumptions")
    if outcome_type is not None:
        outcome_type = _text_of(outcome_type)
        if outcome_type not in OUTCOME_TYPES[1:]:
            raise GuardianInputError(f"outcome_type must be one of {OUTCOME_TYPES[1:]}")
    if matched and declared_independent:
        raise GuardianInputError("declare the design as matched or the rows as independent, not both")
    # numbers.Real: a Python or a numpy number. True is a number to Python and not to a reader
    # (numpy's own bool is not a Real, so it needs no clause).
    # Compared as it is: float(10 ** 400) is an OverflowError, and 10 ** 400 < 1.0 is simply False.
    # The number is used in double precision, so it is asked again as it is used:
    # a Fraction below the smallest double was an alpha of 0.0.
    if (isinstance(alpha, bool) or not isinstance(alpha, numbers.Real) or not 0.0 < alpha < 1.0
            or not 0.0 < float(alpha) < 1.0):
        raise GuardianInputError("alpha must be a number strictly between 0 and 1")
    try:
        usable_null = not isinstance(mu0, bool) and isinstance(mu0, numbers.Real) and math.isfinite(mu0)
    except OverflowError:                 # a whole number beyond 1.8e308
        usable_null = False
    if not usable_null:
        raise GuardianInputError("the null value (mu0) must be a finite number")
    _refuse_beyond_a_double(mu0, float(mu0))
    matched_source = _text_of(matched_source)
    if matched_source not in MATCHED_SOURCES:
        raise GuardianInputError(f"matched_source must be one of {tuple(MATCHED_SOURCES)}")
    # A table sent as the groups has rows and columns, and nothing says which of them are the
    # groups: a 6 x 2 array was read as six groups of two. What is not a list is not
    # walked through: an iterable without an end never came back.
    as_sent = _items(groups)
    if as_sent is None:
        raise GuardianInputError(GROUPS_NOT_A_LIST)
    arrays = [_as_numbers(g) for g in as_sent]
    if len(arrays) > 1 and any(_reaches_two_to_the_53(a) for a in arrays):
        _refuse_whole_numbers_read_as_one(*as_sent)   # across the groups: they may be ranked together
    row_labels_differ = _labels_differ(as_sent)
    if matched and row_labels_differ:
        # Declared matched: position i is the same unit in every column. Labels that say otherwise
        # are a second statement about the rows, and the two disagree.
        raise GuardianInputError(ROW_LABELS_DIFFER)
    for i, a in enumerate(arrays):
        if a.ndim != 1:   # a table sent as one group, or a single number
            raise GuardianInputError(f"group {i + 1} is not one column of numbers")
    raw = tuple(a.copy() for a in arrays)
    missing: List[str] = []
    ids = None
    if unit_ids is not None:
        # A text is a sequence too: "mouse1" for a group of six rows would be read as the six
        # units m, o, u, s, e and 1, and two groups labelled "mouse1" and "mouse2" as five units
        # measured twice. The keys of a mapping are not identifiers of rows either.
        # The same holds for a table of identifiers: nothing says which of its rows and columns
        # are the groups.
        supplied = _items(unit_ids)
        per_group = None if supplied is None else [_items(u) for u in supplied]
        if per_group is None or any(u is None for u in per_group):
            raise GuardianInputError("unit_ids must be one list of identifiers per group; a text, bytes "
                                     "or a mapping is not a list of identifiers")
        if len(per_group) != len(arrays) or any(len(u) != a.size for u, a in zip(per_group, arrays)):
            raise GuardianInputError("unit_ids must give exactly one identifier per observation in every group")
        ids = _usable_identifiers(per_group)
    if any(np.isinf(a).any() for a in arrays):
        raise GuardianInputError(INFINITE_VALUES)
    own = [a[np.isfinite(a)] for a in arrays]   # each group without its own missing values
    if matched:
        if len(arrays) < 2 or len({a.size for a in arrays}) != 1:
            raise GuardianInputError("a matched design needs two or more groups of equal length")
        keep = np.all([np.isfinite(a) for a in arrays], axis=0)
        if not keep.all():
            missing.append(f"{int((~keep).sum())} unit(s) with a missing value were removed")
            arrays = [a[keep] for a in arrays]
    else:
        for i, a in enumerate(arrays):
            keep = np.isfinite(a)
            if not keep.all():
                missing.append(f"{int((~keep).sum())} missing value(s) were removed from group {i + 1}")
                arrays[i] = a[keep]
    for i, a in enumerate(own):
        if a.size < 2:
            raise GuardianInputError(f"group {i + 1} has {a.size} usable observation(s); at least 2 are required")
    largest = _size_of(*own)
    if largest > MAGNITUDE_LIMITS[1] or 0.0 < largest < MAGNITUDE_LIMITS[0]:
        raise GuardianInputError(BEYOND_DOUBLE_PRECISION)
    # No variation anywhere in the data: nothing can be assessed. Refuse, as
    # GuardianCore._require_checkable_data already does for n < 2. (All 5s against all 7s used to
    # return can_proceed = True with a confidence score of 1.0.) Data that do vary are never refused here: whether a
    # statistic is defined on them is a question for the procedure (ProcedureSpec.undefined). Two
    # columns that differ by a constant stop a paired t-test and not a sign test, whichever way the
    # pairing was conveyed. The rule is applied to what was supplied; the router applies it again
    # to the rows a procedure analyses (NOTHING_VARIES), because removing an incomplete unit can
    # leave constant columns behind, and that must end the same way for a declared design and for
    # one read from identifiers.
    if own and all(_flat(a) for a in own):
        raise GuardianInputError("every group is constant; there is no within-group variation to test")
    tab = None
    if table is not None:
        try:
            tab = _as_numbers(table)
        except GuardianInputError as refusal:
            # A count beyond 1.8e308 gets the sentence of a count above 2**53, and a cell that is
            # not zero and below every double the sentence of a cell that is no whole number.
            # Everything else (words, True and False, dates, rows of unequal
            # length) is one thing to the caller.
            if isinstance(refusal, _BelowEveryDouble):
                raise GuardianInputError(TABLE_NOT_COUNTS) from None
            if str(refusal) in (BEYOND_DOUBLE_PRECISION, WHOLE_NUMBERS_READ_AS_ONE):
                raise GuardianInputError("a count above 2**53 cannot be held exactly in double precision") from None
            raise GuardianInputError("the table cannot be read as a rectangle of numbers") from None
        if tab.ndim != 2 or min(tab.shape) < 2 or not np.isfinite(tab).all() or (tab < 0).any():
            raise GuardianInputError("a contingency table must be 2-D, at least 2 x 2, finite and non-negative")
        if not np.array_equal(tab, np.round(tab)):
            raise GuardianInputError(TABLE_NOT_COUNTS)
        if float(tab.max()) > LARGEST_EXACT_COUNT:
            raise GuardianInputError("a count above 2**53 cannot be held exactly in double precision")
    if not arrays and tab is None:
        raise GuardianInputError("no data to validate")
    return CheckContext(groups=tuple(arrays), alpha=float(alpha), policy=policy,
                        unit_ids=None if ids is None else tuple(ids), raw=raw, listwise=bool(matched),
                        missing=tuple(missing), matched=matched, matched_source=matched_source,
                        declared_independent=declared_independent, outcome_type=outcome_type,
                        sequential=sequential, mu0=float(mu0), table=tab,
                        check_assumptions=check_assumptions, row_labels_differ=row_labels_differ)


def _p_text(p: float) -> str:
    """A p-value for a sentence, written as the platform writes every p-value (p_values.p_clause):
    three significant figures, and never "p = 0" for one whose tail has underflowed."""
    return p_clause(p)


def _not_evaluable(assumption: str, diagnostic: str, reason: Reason, message: str, **details) -> CheckOutcome:
    return CheckOutcome(assumption, diagnostic, Status.NOT_EVALUABLE, reason=reason, message=message, details=details)


def _normality_guard(x: np.ndarray, policy: SeverityPolicy) -> Optional[Tuple[Reason, str]]:
    """Guard the INPUT. Do not rely on what scipy returns for degenerate data:
    shapiro on a constant sample gives (1.0, 1.0) on scipy 1.17 and (nan, nan) on
    1.18, and W = 0.75 with p = 0 for a triplicate that contains one tie."""
    if x.size < policy.min_n_normality:
        return Reason.TOO_FEW_OBSERVATIONS, f"n = {x.size} is below {policy.min_n_normality}"
    if _flat(x):
        return Reason.ZERO_VARIANCE, "all values are identical"
    found = _distinct(x, stop_at=policy.min_distinct_normality)
    if found < policy.min_distinct_normality:
        return Reason.HEAVILY_TIED, f"only {found} distinct values"
    return None


def _shapiro(x: np.ndarray) -> Tuple[float, float]:
    """The normality statistic and its p-value, on the values after centring and scaling to a
    range of 1: Shapiro-Wilk up to 5,000 values, and the Anderson-Darling statistic above (SciPy
    documents that its Shapiro-Wilk p-value may not be accurate there).

    Neither statistic depends on the unit of measurement, but SciPy's Shapiro-Wilk code does: when
    the range of the data is below 1e-19, SciPy 1.11.3 and 1.17.1 return W = 1, p = 1, so a skewed
    sample in small units was reported as normal. The caller has already refused a sample without
    variation."""
    if x.size > SHAPIRO_WILK_LARGEST_N:
        result = anderson_darling(x)      # centres and scales, as below
        return result.statistic, result.pvalue
    z = (x - float(np.median(x))) / float(np.ptp(x))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        w, p = stats.shapiro(z)
    return float(w), float(p)


def _normality_test_for(n: int) -> Tuple[str, str]:
    """The test that _shapiro computes for a sample of n values, and the symbol of its statistic.
    An answer names the statistic it carries: an Anderson-Darling statistic was reported under
    the name "Shapiro-Wilk" and printed as "W = 122.8"."""
    return normality_test_for(n)


def _normality_p_text(test: str, p: float) -> str:
    """The p-value of a normality test for a sentence. The Anderson-Darling p-value comes from an
    approximation with a smallest value: there it is a bound, and is written as one."""
    if test == "Anderson-Darling" and p <= ANDERSON_DARLING_SMALLEST_P:
        return f"p < {ANDERSON_DARLING_SMALLEST_P:g}"
    return _p_text(p)


def _normality_outcome(assumption: str, samples: Sequence[np.ndarray], labels: Sequence[str],
                       ctx: CheckContext, n_for_grading: Optional[int] = None) -> CheckOutcome:
    diagnostic, symbol = _normality_test_for(0)
    computed: Dict[str, Tuple[str, str]] = {}    # per sample: the test for its size, and its symbol
    per_sample: Dict[str, Any] = {}
    evaluable: List[Tuple[float, float, str]] = []
    blocked: List[Tuple[Reason, str, str]] = []
    for x, label in zip(samples, labels):
        computed[label] = _normality_test_for(int(x.size))
        name = computed[label][0]
        guard = _normality_guard(x, ctx.policy)
        if guard is not None:
            blocked.append((guard[0], guard[1], label))
            per_sample[label] = {"status": "not_evaluable", "reason": guard[0].value}
            continue
        try:
            w, p = _shapiro(x)
        except Exception as exc:  # a diagnostic that raises has not passed
            blocked.append((Reason.DIAGNOSTIC_ERROR, f"{type(exc).__name__}: {exc}", label))
            per_sample[label] = {"status": "not_evaluable", "reason": Reason.DIAGNOSTIC_ERROR.value}
            continue
        if not (math.isfinite(w) and math.isfinite(p)):
            blocked.append((Reason.NON_FINITE_RESULT, f"{name} returned a non-finite value", label))
            per_sample[label] = {"status": "not_evaluable", "reason": Reason.NON_FINITE_RESULT.value}
            continue
        if not -1e-9 <= p <= 1.0 + 1e-9:
            # Not a probability, so not a result. (Rounding just past 0 or 1 is taken as 0 or 1.)
            blocked.append((Reason.NON_FINITE_RESULT, f"{name} returned p = {p:.6g}, which is not a probability",
                            label))
            per_sample[label] = {"status": "not_evaluable", "reason": Reason.NON_FINITE_RESULT.value}
            continue
        p = min(1.0, max(0.0, p))
        evaluable.append((p, w, label))
        per_sample[label] = {"status": "assessed", "test": name, "p_value": p, "statistic": w, "n": int(x.size)}
    # The n that decides the large-sample downgrade is the number of independent units, which is
    # not the length of the vector tested when that vector holds model residuals.
    n_min = min(int(x.size) for x in samples) if n_for_grading is None else int(n_for_grading)
    details = {"per_sample": per_sample, "n_min": n_min}
    code = 0
    if evaluable:
        p_min, w_at_min, worst = min(evaluable)
        diagnostic, symbol = computed[worst]
        code = normality_severity_code(p_min, n_min, ctx.alpha, ctx.policy)
    # Precedence: critical violation > not evaluable > lesser violation > satisfied.
    if code == 3 or (code > 0 and not blocked):
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity=SEVERITIES[code], p_value=p_min,
            statistic=w_at_min, details=details,
            message=(f"Normality rejected in {worst} ({symbol} = {w_at_min:.4f}, "
                     f"{_normality_p_text(diagnostic, p_min)}); smallest n = {n_min}."),
            recommendation="Consider a transformation, or a rank-based test if a rank-based question is acceptable.")
    if blocked:
        reason, why, label = blocked[0]
        return _not_evaluable(assumption, computed[label][0], reason,
                              f"Normality was not assessed for {label}: {why}.", **details)
    p_min, w_at_min, _ = min(evaluable)
    return CheckOutcome(assumption, diagnostic, Status.SATISFIED, p_value=p_min, statistic=w_at_min, details=details)


def diag_normality_per_group(ctx: CheckContext) -> CheckOutcome:
    labels = [f"group {i + 1}" for i in range(len(ctx.groups))]
    return _normality_outcome("normality", ctx.groups, labels, ctx)


def diag_normality_of_differences(ctx: CheckContext) -> CheckOutcome:
    return _normality_outcome("normality_of_differences", [ctx.differences()], ["the differences"], ctx)


def block_residuals(ctx: CheckContext) -> np.ndarray:
    """Residuals of the unit + condition model for a complete-block design (units x conditions)."""
    y = np.column_stack(ctx.groups)
    return y - y.mean(axis=1, keepdims=True) - y.mean(axis=0, keepdims=True) + y.mean()


def _no_residual_variation(ctx: CheckContext) -> bool:
    """The conditions differ by the same amount in every unit. The residuals are computed directly
    and compared with the size of the data, like every other "no variation" in this file."""
    return float(np.max(np.abs(block_residuals(ctx)))) <= RELATIVE_TOLERANCE * _size_of(*ctx.groups)


def diag_normality_of_block_residuals(ctx: CheckContext) -> CheckOutcome:
    """Repeated-measures ANOVA: normality is assessed on the residuals, not on the raw columns,
    and graded by the number of units."""
    if not ctx.groups or min(ctx.sizes) < 2:
        # A design declared matched can arrive here with no complete unit left.
        return _not_evaluable("normality_of_residuals", "Shapiro-Wilk", Reason.TOO_FEW_OBSERVATIONS,
                              "Normality of the residuals was not assessed: fewer than 2 complete units.")
    residuals = block_residuals(ctx).ravel()
    if _no_residual_variation(ctx):
        # Guard the input: Shapiro-Wilk on rounding noise returns a p-value that means nothing.
        return _not_evaluable("normality_of_residuals", "Shapiro-Wilk", Reason.ZERO_VARIANCE,
                              "Normality of the residuals was not assessed: the conditions differ by the same "
                              "amount in every unit, so there is no residual variation.")
    return _normality_outcome("normality_of_residuals", [residuals],
                              ["the residuals of the unit + condition model"], ctx,
                              n_for_grading=int(ctx.groups[0].size))


# One value that lies far from the others. The check that was bound here before this one
# (OutlierDetector: a value beyond 1.5 interquartile ranges, "critical" above 10%
# of a group) called one such value in a group of fewer than 10 "critical", and found one in 46% to
# 56% of two groups of 5 to 9 values drawn from one normal distribution. This one has a known share
# of alarms on such data: the level of the request (alpha) for the whole analysis, at every sample
# size. It is the level every other check of Guardian uses.
FAR_VALUE_CHECK = "Largest studentized residual (Grubbs' test)"
FAR_VALUE_ADVICE = ("Check that value against the record. If it is a real observation, keep it: report the "
                    "result with and without it, or use a rank-based test.")


def _within_one(values: np.ndarray) -> np.ndarray:
    """The values divided by a power of two that brings the largest below 1. A distance in standard
    deviations and an F statistic have no unit, so no bit of them changes, and no square or
    difference of two values leaves double precision."""
    largest = float(np.max(np.abs(values))) if values.size else 0.0
    return np.ldexp(values, -math.frexp(largest)[1]) if largest > 0.0 else values


FAR_VALUE_NEEDS = ("far_value needs a leverage from 0 up to, but not, 1, and the degrees of freedom that belong to it: the number of "
                   "residuals times 1 - leverage, and at least 2")


def far_value(residuals: Any, leverage: float, df: int) -> Tuple[int, float, float, float]:
    """The residual that lies farthest from zero, among residuals that all have the same leverage:
    its place, its distance in standard deviations, the same residual divided by its own standard
    error with the standard deviation estimated without it, and the two-sided p-value of a
    distance that large for the farthest of that many residuals of normal data.

    The standard deviation is estimated from the sum of the squared residuals over `df` degrees of
    freedom. A residual divided by its own standard error, with the standard deviation estimated
    without it, follows a t distribution with df - 1 degrees of freedom. The p-value of the
    farthest one is that of a single residual times the number of residuals, at most 1: an upper
    bound, and the exact value where it is small. For one group (residuals from the mean, leverage
    1 / n, n - 1 degrees of freedom) this is Grubbs' test.

    Residuals that all have the leverage h come from a fit that took h times their number from the
    degrees of freedom. So `df` is the number of residuals times 1 - h, and another value is
    refused: with two residuals of 1 and -1, a leverage of 0.5 and 2 degrees of freedom the
    answer was p = 0."""
    e = _as_numbers(residuals).ravel()
    largest = float(np.max(np.abs(e))) if e.size and bool(np.isfinite(e).all()) else 0.0
    if not largest > 0.0:
        raise GuardianInputError("far_value needs residuals that are numbers, none missing, and not all zero")
    if (not isinstance(df, (int, np.integer)) or not 2 <= df <= e.size or isinstance(leverage, (bool, np.bool_))
            or not isinstance(leverage, numbers.Real) or not abs(leverage) <= 1        # a whole number of any length is compared, never converted
            or not abs(int(df) - e.size * (1.0 - float(leverage))) <= 1e-6 * e.size):       # a leverage of 1 or more has none
        raise GuardianInputError(FAR_VALUE_NEEDS)
    leverage, df = float(leverage), int(df)
    e = _within_one(e)
    place = int(np.argmax(np.abs(e)))
    distance = abs(float(e[place])) / math.sqrt(float(e @ e) / df)
    squared = distance * distance / (1.0 - leverage)       # the studentized residual, squared
    if squared >= df:                                       # the one value holds all the variation
        return place, distance, math.inf, 0.0
    t = math.sqrt(squared * (df - 1) / (df - squared))
    return place, distance, t, min(1.0, 2.0 * int(e.size) * float(stats.t.sf(t, df - 1)))


def _far_value_guard(x: np.ndarray, policy: SeverityPolicy) -> Optional[Tuple[Reason, str]]:
    """Guard the input, as for normality. Of two different values the one that stands alone always
    holds all the variation: five readings of 10 and one of 11 are rounding, not an outlier."""
    if x.size < policy.min_n_far_value:
        return Reason.TOO_FEW_OBSERVATIONS, f"n = {x.size} is below {policy.min_n_far_value}"
    if _flat(x):
        return Reason.ZERO_VARIANCE, "all values are identical"
    found = _distinct(x, stop_at=policy.min_distinct_far_value)
    if found < policy.min_distinct_far_value:
        return Reason.HEAVILY_TIED, f"only {found} distinct values"
    return None


def _far_value_outcome(assumption: str, assessed: List[Tuple[float, float, str, str]],
                       blocked: List[Tuple[Reason, str, str]], per_sample: Dict[str, Any],
                       ctx: CheckContext) -> CheckOutcome:
    """One outcome for the samples of an analysis. `assessed`: for each sample its p-value, the
    distance of its farthest value, its name, and that value in words. The level of the request
    is shared out over the samples that were assessed, so that data without a far value give an
    alarm in that share of analyses, however many samples there are."""
    level = ctx.alpha
    details = {"per_sample": per_sample, "level": level, "samples_assessed": len(assessed)}
    if assessed:
        p, distance, label, which = min(assessed)
        p_all = min(1.0, p * len(assessed))
        if p_all < level:
            return CheckOutcome(
                assumption, FAR_VALUE_CHECK, Status.VIOLATED, severity="warning", p_value=p_all,
                statistic=distance, details=details, recommendation=FAR_VALUE_ADVICE,
                message=(f"One value lies far from the others in {label}: {which}. Normal data of this size "
                         f"hold a value that far in fewer than {100 * level:g}% of analyses "
                         f"({_p_text(p_all)})."))
    if blocked:
        reason, why, label = blocked[0]
        return _not_evaluable(assumption, FAR_VALUE_CHECK, reason,
                              f"A far value was not looked for in {label}: {why}.", **details)
    return CheckOutcome(assumption, FAR_VALUE_CHECK, Status.SATISFIED, p_value=p_all, statistic=distance,
                        details=details)


def _far_value_per_sample(assumption: str, samples: Sequence[np.ndarray], labels: Sequence[str],
                          ctx: CheckContext) -> CheckOutcome:
    """Each sample on its own: its residuals are its distances from its own mean."""
    per_sample: Dict[str, Any] = {}
    assessed: List[Tuple[float, float, str, str]] = []
    blocked: List[Tuple[Reason, str, str]] = []
    for x, label in zip(samples, labels):
        guard = _far_value_guard(x, ctx.policy)
        if guard is not None:
            blocked.append((guard[0], guard[1], label))
            per_sample[label] = {"status": "not_evaluable", "reason": guard[0].value}
            continue
        n = int(x.size)
        place, distance, _, p = far_value(x - float(np.mean(x)), 1.0 / n, n - 1)
        others = np.delete(x, place)
        spread = float(np.std(others, ddof=1))
        which = f"{float(x[place]):.6g} (value {place + 1} of {n})"
        if spread > 0.0:
            apart = abs(float(x[place]) - float(np.mean(others))) / spread
            which += f" lies {apart:.1f} standard deviations of the other values from their mean"
        assessed.append((p, distance, label, which))
        per_sample[label] = {"status": "assessed", "p_value": p, "distance_in_sd": distance,
                             "place": place + 1, "value": float(x[place]), "n": n}
    return _far_value_outcome(assumption, assessed, blocked, per_sample, ctx)


def diag_far_value_per_group(ctx: CheckContext) -> CheckOutcome:
    labels = [f"group {i + 1}" for i in range(len(ctx.groups))]
    return _far_value_per_sample("outliers", ctx.groups, labels, ctx)


def diag_far_value_of_differences(ctx: CheckContext) -> CheckOutcome:
    return _far_value_per_sample("outliers_of_differences", [ctx.differences()], ["the differences"], ctx)


def diag_far_value_of_block_residuals(ctx: CheckContext) -> CheckOutcome:
    """Repeated-measures ANOVA: one far value is looked for among the residuals of the unit +
    condition model. With n units and k conditions every residual has the leverage
    (n + k - 1) / (n k), and (n - 1) (k - 1) degrees of freedom are left."""
    assumption, label = "outliers_of_residuals", "the residuals of the unit + condition model"
    if not ctx.groups or min(ctx.sizes) < 2:
        return _not_evaluable(assumption, FAR_VALUE_CHECK, Reason.TOO_FEW_OBSERVATIONS,
                              f"A far value was not looked for in {label}: fewer than 2 complete units.")
    if _no_residual_variation(ctx):
        return _not_evaluable(assumption, FAR_VALUE_CHECK, Reason.ZERO_VARIANCE,
                              f"A far value was not looked for in {label}: the conditions differ by the same "
                              "amount in every unit, so there is no residual variation.")
    residuals = block_residuals(ctx)
    n, k = residuals.shape
    df = (n - 1) * (k - 1)
    guard = ((Reason.TOO_FEW_OBSERVATIONS, f"{df} degree(s) of freedom are left for the residuals, below 2")
             if df < 2 else _far_value_guard(residuals.ravel(), ctx.policy))
    if guard is not None:
        return _far_value_outcome(assumption, [], [(guard[0], guard[1], label)],
                                  {label: {"status": "not_evaluable", "reason": guard[0].value}}, ctx)
    place, distance, studentized, p = far_value(residuals, (n + k - 1) / (n * k), df)
    unit, condition = divmod(place, k)
    which = f"the residual of unit {unit + 1} under condition {condition + 1}"
    if math.isfinite(studentized):
        which += f" is {studentized:.1f} times its standard error"
    per_sample = {label: {"status": "assessed", "p_value": p, "distance_in_sd": distance, "unit": unit + 1,
                          "condition": condition + 1, "n": int(n * k)}}
    return _far_value_outcome(assumption, [(p, distance, label, which)], [], per_sample, ctx)


# Is a straight line enough? The check that was bound here before this one
# (LinearityValidator) reported a violation when a squared term raised R-squared by more than 0.05,
# without asking how much it rises by chance: for 5 pairs on a straight line with normal errors
# that was 57% of analyses, for 10 pairs 36%, for 20 pairs 19%. An F test of the same squared term
# gives an alarm in the share of the level, at every size.
LINEARITY_CHECK = "F test of a squared term"


def curvature_test(outcome: Any, predictors: Sequence[Any]) -> Optional[Tuple[float, int, int, float]]:
    """Does a squared term of any predictor improve the least-squares fit of `outcome` on the
    predictors? The F statistic, its two degrees of freedom, and its p-value. For a straight line
    (a plane) with normal errors the statistic follows the F distribution exactly.

    None where the test cannot be made: no predictor takes three different values (its square is
    then a straight line of it), or no degree of freedom is left for the error. The values of a
    predictor are counted up to rounding: one value moved by one unit in its last place is no third
    value. Every predictor is centred and divided by its range first, so the unit of measurement
    decides nothing."""
    y = _one_column(outcome, "the outcome")
    n = int(y.size)
    listed = _items(predictors)
    if not listed:
        raise GuardianInputError("the predictors must be a list with one column of numbers for each predictor")
    columns, squares = [], []
    for x in listed:
        x = _one_column(x, "each predictor")
        if x.size != n:
            raise GuardianInputError("the outcome and every predictor must hold one value per row each")
        x = _within_one(x)
        if _flat(x):                                   # no variation beyond rounding: it explains nothing
            continue
        z = (x - float(np.mean(x))) / float(np.ptp(x))
        columns.append(z)
        if _distinct(x, stop_at=3) >= 3:               # counted up to rounding, like every count of values here
            squares.append(z * z)
    line = np.column_stack([np.ones(n)] + columns)
    curve = np.column_stack([line] + squares)
    in_line, in_curve = int(np.linalg.matrix_rank(line)), int(np.linalg.matrix_rank(curve))
    added, left = in_curve - in_line, n - in_curve
    if added < 1 or left < 1:
        return None
    y = _within_one(y)
    centred = y - float(np.mean(y))
    total = float(centred @ centred)

    def unexplained(design: np.ndarray) -> float:
        rest = centred - design @ np.linalg.lstsq(design, centred, rcond=None)[0]
        return float(rest @ rest)
    by_line, by_curve = unexplained(line), unexplained(curve)
    gained = max(0.0, by_line - by_curve)
    nothing = RELATIVE_TOLERANCE ** 2 * total        # a sum of squares that is rounding and no more
    if by_curve <= nothing:                           # the curve passes through every point
        return (0.0, added, left, 1.0) if gained <= nothing else (math.inf, added, left, 0.0)
    f = (gained / added) / (by_curve / left)
    return f, added, left, min(1.0, max(0.0, float(stats.f.sf(f, added, left))))


def _linearity_outcome(assumption: str, f: float, added: int, left: int, p: float, said: str, advice: str,
                       details: Dict[str, Any], ctx: CheckContext) -> CheckOutcome:
    """Graded like normality without its allowance for large samples: critical below a tenth of the
    level (and below the borderline of the policy), a warning below the level."""
    statistic = f if math.isfinite(f) else None
    if p >= ctx.alpha:
        return CheckOutcome(assumption, LINEARITY_CHECK, Status.SATISFIED, p_value=p, statistic=statistic, details=details)
    critical = p < min(ctx.alpha / ctx.policy.normality_critical_divisor, ctx.policy.borderline_p)
    shown = f"F = {f:.2f} on {added} and {left} degrees of freedom" if statistic is not None else "the curve fits exactly"
    return CheckOutcome(assumption, LINEARITY_CHECK, Status.VIOLATED, severity="critical" if critical else "warning",
                        p_value=p, statistic=statistic, details=details, recommendation=advice,
                        message=f"{said} ({shown}, {_p_text(p)}).")


def diag_linearity_of_two_variables(ctx: CheckContext) -> CheckOutcome:
    """Pearson's r: each variable is fitted on the other, and the level is shared by the two tests,
    so the answer does not depend on which variable is named first."""
    assumption = "linearity"
    x, y = ctx.groups[0], ctx.groups[1]
    ways = [(curvature_test(y, [x]), "variable 2", "variable 1"), (curvature_test(x, [y]), "variable 1", "variable 2")]
    if any(result is None for result, _, _ in ways):
        if int(x.size) < 4:
            return _not_evaluable(assumption, LINEARITY_CHECK, Reason.TOO_FEW_OBSERVATIONS,
                                  f"Linearity was not assessed: {int(x.size)} rows leave no degree of freedom "
                                  "for a squared term.")
        return _not_evaluable(assumption, LINEARITY_CHECK, Reason.HEAVILY_TIED,
                              "Linearity was not assessed: a variable takes fewer than 3 different values, so a "
                              "curve cannot be told from a straight line.")
    details = {f"{fitted} on {on}": {"f": result[0] if math.isfinite(result[0]) else None, "df": [result[1], result[2]],
                                     "p_value": result[3]} for result, fitted, on in ways}
    (f, added, left, p), fitted, on = min(ways, key=lambda way: way[0][3])
    return _linearity_outcome(
        assumption, f, added, left, min(1.0, 2.0 * p),
        f"The relation between the two variables is not a straight line: a squared term of {on} improves the "
        f"fit of {fitted}",
        "Look at the scatter plot. If the relation rises or falls throughout, Spearman's correlation "
        "measures it without assuming a straight line.", details, ctx)


def diag_linearity_of_regression(ctx: CheckContext) -> CheckOutcome:
    """Ordinary least squares: the first column is the outcome, the others are the predictors."""
    assumption = "linearity"
    result = curvature_test(ctx.groups[0], ctx.groups[1:])
    if result is None:
        n, predictors = int(ctx.groups[0].size), len(ctx.groups) - 1
        if n < 2 * predictors + 2:
            return _not_evaluable(assumption, LINEARITY_CHECK, Reason.TOO_FEW_OBSERVATIONS,
                                  f"Linearity was not assessed: {n} rows leave no degree of freedom for the "
                                  f"squared terms of {predictors} predictor(s).")
        return _not_evaluable(assumption, LINEARITY_CHECK, Reason.HEAVILY_TIED,
                              "Linearity was not assessed: no predictor takes 3 different values, so a curve "
                              "cannot be told from a straight line.")
    f, added, left, p = result
    return _linearity_outcome(
        assumption, f, added, left, p,
        "A straight line is not enough: squared terms of the predictors improve the fit",
        "Add the curvature to the model (a squared term or a transformation), or report the straight line as "
        "an approximation.", {"f": f if math.isfinite(f) else None, "df": [added, left], "p_value": p}, ctx)


BREUSCH_PAGAN_CHECK = "Breusch-Pagan Test"


def _fit_named(ctx: CheckContext) -> str:
    """The least-squares fit on which the checks of a regression are made, for a sentence: the first
    column of the request is the outcome and the others are the predictors."""
    predictors = len(ctx.groups) - 1
    return "column 1 (the outcome) on " + ("column 2" if predictors == 1 else f"columns 2 to {predictors + 1}")


def regression_residuals(outcome: Any, predictors: Sequence[Any]
                         ) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, int]]:
    """Ordinary least squares of `outcome` on the predictors, with an intercept: the residuals, the
    fitted values less their mean, the design (a column of ones and the predictors that vary), and
    the degrees of freedom that are left for the error.

    None where no degree of freedom is left, or where nothing is left of the outcome but rounding
    (it is a line of the predictors). Every predictor is centred and divided by its range first and
    the outcome by a power of two, so the unit of measurement decides nothing; the residuals are in
    the unit of the outcome divided by that power of two, and every check that is made on them (the
    Shapiro-Wilk test, the Breusch-Pagan test, a ratio of two variances) has no unit."""
    y = _one_column(outcome, "the outcome")
    n = int(y.size)
    listed = _items(predictors)
    if not listed:
        raise GuardianInputError("the predictors must be a list with one column of numbers for each predictor")
    columns = []
    for x in listed:
        x = _one_column(x, "each predictor")
        if x.size != n:
            raise GuardianInputError("the outcome and every predictor must hold one value per row each")
        x = _within_one(x)
        if _flat(x):                                   # no variation beyond rounding: it explains nothing
            continue
        columns.append((x - float(np.mean(x))) / float(np.ptp(x)))
    design = np.column_stack([np.ones(n)] + columns)
    left = n - int(np.linalg.matrix_rank(design))
    if left < 1:
        return None
    y = _within_one(y)
    centred = y - float(np.mean(y))
    fitted = design @ np.linalg.lstsq(design, centred, rcond=None)[0]
    residuals = centred - fitted
    if float(residuals @ residuals) <= RELATIVE_TOLERANCE ** 2 * float(centred @ centred):
        return None
    return residuals, fitted, design, left


def _no_fit(assumption: str, diagnostic: str, ctx: CheckContext, what: str) -> CheckOutcome:
    """The answer of a check on the residuals of a regression that has no residuals to look at."""
    n, in_design = int(ctx.groups[0].size), len(ctx.groups)
    if n <= in_design:
        return _not_evaluable(assumption, diagnostic, Reason.TOO_FEW_OBSERVATIONS,
                              f"{what} was not assessed: {n} rows leave no degree of freedom for the residuals "
                              f"of the fit of {_fit_named(ctx)}.")
    return _not_evaluable(assumption, diagnostic, Reason.ZERO_VARIANCE,
                          f"{what} was not assessed: the fit of {_fit_named(ctx)} leaves no residual variation.")


def diag_normality_of_regression_residuals(ctx: CheckContext) -> CheckOutcome:
    """Ordinary least squares: normality is an assumption about the errors, so it is assessed on the
    residuals of the fit of the first column (the outcome) on the others (the predictors), and not
    on a column. The distribution of the outcome or of a predictor is no assumption of the model."""
    assumption = "residual_normality"
    fit = regression_residuals(ctx.groups[0], ctx.groups[1:])
    if fit is None:
        return _no_fit(assumption, _normality_test_for(int(ctx.groups[0].size))[0], ctx, "Normality of the residuals")
    named = _fit_named(ctx)
    outcome = _normality_outcome(assumption, [fit[0]], [f"the residuals of the least-squares fit of {named}"], ctx)
    return replace(outcome, details=dict(outcome.details, fit=named, residual_df=fit[3]),
                   message=outcome.message or f"Assessed on the residuals of the least-squares fit of {named}.")


def diag_homoscedasticity_of_regression(ctx: CheckContext) -> CheckOutcome:
    """Ordinary least squares: the Breusch-Pagan test in Koenker's form, on the fit of the first
    column (the outcome) on the others (the predictors). The squared residuals are regressed on the
    predictors; the number of rows times the R-squared of that fit is compared with the chi-square
    distribution with one degree of freedom for each predictor.

    A finding is graded by the ratio of the variance of the residuals in the upper half of the
    fitted values to that in the lower half: critical beyond 4 or below 1/4, a warning beyond 2 or
    below 1/2, minor otherwise; and a critical finding whose p-value is above the borderline of the
    policy is a warning, as for every check."""
    assumption = "homoscedasticity"
    n = int(ctx.groups[0].size)
    if n < MIN_N_HOMOSCEDASTICITY:
        return _not_evaluable(assumption, BREUSCH_PAGAN_CHECK, Reason.TOO_FEW_OBSERVATIONS,
                              f"Constant variance of the residuals was not assessed: n = {n} is below "
                              f"{MIN_N_HOMOSCEDASTICITY}.")
    fit = regression_residuals(ctx.groups[0], ctx.groups[1:])
    if fit is None:
        return _no_fit(assumption, BREUSCH_PAGAN_CHECK, ctx, "Constant variance of the residuals")
    residuals, fitted, design, _left = fit
    named = _fit_named(ctx)
    df = int(np.linalg.matrix_rank(design)) - 1
    if df < 1:
        return _not_evaluable(assumption, BREUSCH_PAGAN_CHECK, Reason.ZERO_VARIANCE,
                              "Constant variance of the residuals was not assessed: no predictor varies.")
    squared = residuals * residuals
    about_mean = squared - float(np.mean(squared))
    total = float(about_mean @ about_mean)
    if total <= RELATIVE_TOLERANCE ** 2 * float(squared @ squared):
        statistic = 0.0                                # every residual has the same size
    else:
        rest = about_mean - design @ np.linalg.lstsq(design, about_mean, rcond=None)[0]
        statistic = n * min(1.0, max(0.0, 1.0 - float(rest @ rest) / total))
    p = min(1.0, max(0.0, float(stats.chi2.sf(statistic, df))))
    details: Dict[str, Any] = {"fit": named, "df": df, "n": n}
    if p >= ctx.alpha:
        return CheckOutcome(assumption, BREUSCH_PAGAN_CHECK, Status.SATISFIED, p_value=p, statistic=statistic,
                            details=details,
                            message=f"Assessed on the residuals of the least-squares fit of {named}.")
    order = np.argsort(fitted, kind="stable")
    lower, upper = residuals[order[: n // 2]], residuals[order[n // 2:]]
    var_lower, var_upper = float(np.var(lower, ddof=1)), float(np.var(upper, ddof=1))
    ratio = var_upper / var_lower if var_lower > 0.0 else None
    details["variance_ratio"] = ratio
    if ratio is None:
        # One half of the fitted range has no residual variance. The test has rejected constant
        # variance; the ratio that grades the finding cannot be formed, so it is not graded critical.
        severity, shown = "warning", "the ratio of the two variances is not formed: the lower half of the fitted values has no residual variance"
    else:
        severity = ("critical" if ratio > 4.0 or ratio < 0.25 else "warning" if ratio > 2.0 or ratio < 0.5 else "minor")
        shown = (f"the variance of the residuals in the upper half of the fitted values is {ratio:.2f} times that "
                 "in the lower half")
    if severity == "critical" and p > ctx.policy.borderline_p:
        severity = "warning"
    return CheckOutcome(
        assumption, BREUSCH_PAGAN_CHECK, Status.VIOLATED, severity=severity, p_value=p, statistic=statistic,
        details=details, recommendation="Consider weighted least squares, robust regression, or transformation",
        message=(f"The variance of the residuals of the least-squares fit of {named} is not constant "
                 f"(Breusch-Pagan statistic = {statistic:.2f} on {df} degree{'s' if df != 1 else ''} of freedom, "
                 f"{_p_text(p)}; {shown})."))


LAG_1_CHECK = "Lag-1 Autocorrelation (Pearson)"


def diag_serial_independence(ctx: CheckContext) -> CheckOutcome:
    """Ordinary least squares, and only for rows declared to be in time or sequence order: the
    correlation of each residual with the residual of the row before it, on the fit of the first
    column (the outcome) on the others (the predictors), tested against zero by the t distribution of
    a correlation. It is made on the residuals and not on a column: an outcome or a predictor that
    rises with time is no dependence of the errors.

    A finding needs a p-value below the level and a correlation beyond 0.3 (a warning) or beyond 0.5
    (critical); a critical finding whose p-value is above the borderline of the policy is a warning."""
    assumption = "serial_independence"
    if not ctx.sequential:
        return CheckOutcome(assumption, LAG_1_CHECK, Status.NOT_APPLICABLE,
                            message="The row order was not declared sequential, so the lag-1 check does not apply.")
    n = int(ctx.groups[0].size)
    if n < MIN_N_LAG1:
        return _not_evaluable(assumption, LAG_1_CHECK, Reason.TOO_FEW_OBSERVATIONS,
                              f"The lag-1 check was not made: it needs at least {MIN_N_LAG1} observations in sequence.")
    fit = regression_residuals(ctx.groups[0], ctx.groups[1:])
    if fit is None:
        return _no_fit(assumption, LAG_1_CHECK, ctx, "Serial independence of the residuals")
    residuals, named = fit[0], _fit_named(ctx)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            r, p = (float(value) for value in stats.pearsonr(residuals[:-1], residuals[1:]))
    except Exception as exc:  # a diagnostic that raises has not passed
        return _not_evaluable(assumption, LAG_1_CHECK, Reason.DIAGNOSTIC_ERROR, f"{type(exc).__name__}: {exc}")
    if not (math.isfinite(r) and math.isfinite(p)):
        return _not_evaluable(assumption, LAG_1_CHECK, Reason.NON_FINITE_RESULT,
                              f"The lag-1 check was not made: the correlation of the residuals of the fit of {named} "
                              "with the residuals of the row before is not a finite number.")
    p = min(1.0, max(0.0, p))
    details: Dict[str, Any] = {"fit": named, "n": n}
    if p < ctx.alpha and abs(r) > 0.3:
        severity = "critical" if abs(r) > 0.5 and p <= ctx.policy.borderline_p else "warning"
        return CheckOutcome(
            assumption, LAG_1_CHECK, Status.VIOLATED, severity=severity, p_value=p, statistic=r, details=details,
            recommendation="Model the dependence between successive rows (a time-series model or generalised least "
                           "squares), or report it as a limit of the analysis.",
            message=(f"The residuals of the least-squares fit of {named} are correlated with the residuals of the row "
                     f"before (lag-1 r = {r:.3f}, {_p_text(p)}). The rows were declared to be in time or sequence order."))
    return CheckOutcome(assumption, LAG_1_CHECK, Status.SATISFIED, p_value=p, statistic=r, details=details,
                        message=f"Assessed on the residuals of the least-squares fit of {named}.")


def diag_equal_variance(ctx: CheckContext) -> CheckOutcome:
    assumption, diagnostic = "equal_variance", "Brown-Forsythe (median-centred Levene)"
    groups, sizes = ctx.groups, ctx.sizes
    if len(groups) < 2:
        return CheckOutcome(assumption, diagnostic, Status.NOT_APPLICABLE, message="Fewer than two groups.")
    if min(sizes) < ctx.policy.min_n_variance:
        # At n = 2 the absolute deviations from the median are equal within a group, so the
        # statistic is infinite and p = 0 whenever the two spreads differ at all.
        return _not_evaluable(assumption, diagnostic, Reason.TOO_FEW_OBSERVATIONS,
                              f"Equality of variances was not assessed: smallest group has n = {min(sizes)}.")
    # A group without variation has variance zero. np.var does not say so: the six values 0.1
    # have a computed variance of 2.3e-34, and that noise was compared with the other variances.
    flat = [_flat(g) for g in groups]
    variances = [0.0 if is_flat else float(np.var(g, ddof=1)) for g, is_flat in zip(groups, flat)]
    tested = [np.full(g.size, float(np.median(g))) if is_flat else g for g, is_flat in zip(groups, flat)]
    # The statistic compares the distances from the group medians between groups with their
    # variation within groups. When those distances do not vary within any group ([1, 1, 3, 3]: all
    # at distance 1), the denominator is zero. scipy then returns infinity, or 4e33 and p = 1e-99
    # once one value moves in its last place. Neither is a result. Each group's distances are
    # judged against the size of that group, where their rounding noise comes from.
    if all(_flat(np.abs(g - float(np.median(g))), _size_of(g)) for g in tested):
        return _not_evaluable(assumption, diagnostic, Reason.NON_FINITE_RESULT,
                              "Equality of variances was not assessed: within every group the values lie at "
                              "one distance from the group median, so the statistic has no denominator.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            f, p = stats.levene(*tested, center="median")
        f, p = float(f), float(p)
    except Exception as exc:
        return _not_evaluable(assumption, diagnostic, Reason.DIAGNOSTIC_ERROR, f"{type(exc).__name__}: {exc}")
    if not (math.isfinite(f) and math.isfinite(p)):
        return _not_evaluable(assumption, diagnostic, Reason.NON_FINITE_RESULT,
                              "The variance test returned a non-finite value.")
    ratio = math.inf if min(variances) == 0 else max(variances) / min(variances)
    code = variance_severity_code(p, ratio, ctx.alpha, k_groups=len(groups), n_max=max(sizes),
                                  n_min=min(sizes), policy=ctx.policy)
    details = {"variance_ratio": None if math.isinf(ratio) else ratio,
               "a_group_is_constant": math.isinf(ratio), "variances": variances, "sizes": list(sizes)}
    if code == 0:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, p_value=p, statistic=f, details=details)
    shown = "infinite (one group is constant)" if math.isinf(ratio) else f"{ratio:.2f}"
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity=SEVERITIES[code], p_value=p,
                        statistic=f, details=details, message=f"Variances differ (ratio {shown}, {_p_text(p)}).")


def unit_structure(unit_ids: Sequence[Sequence[Hashable]]) -> Dict[str, Any]:
    """Describe how observations map onto units. Pure bookkeeping, no statistics."""
    per_group = [dict() for _ in unit_ids]
    for g, ids in enumerate(unit_ids):
        for u in ids:
            per_group[g][u] = per_group[g].get(u, 0) + 1
    all_units = set().union(*[set(d) for d in per_group]) if per_group else set()
    repeated_within = [u for u in all_units if any(d.get(u, 0) > 1 for d in per_group)]
    in_several = [u for u in all_units if sum(u in d for d in per_group) > 1]
    totals = {u: sum(d.get(u, 0) for d in per_group) for u in all_units}
    return {
        "n_observations": int(sum(len(i) for i in unit_ids)),
        "n_units": len(all_units),
        "n_units_with_several_observations": int(sum(1 for v in totals.values() if v > 1)),
        "max_observations_per_unit": int(max(totals.values())) if totals else 0,
        "n_units_repeated_within_a_group": len(repeated_within),
        "n_units_in_several_groups": len(in_several),
        "complete_blocks": (len(unit_ids) >= 2 and not repeated_within
                            and all(set(d) == set(per_group[0]) for d in per_group)),
        "aggregation_possible": bool(repeated_within) and not in_several,
    }


def _design_conflict(ctx: CheckContext, assumption: str, diagnostic: str) -> Optional[CheckOutcome]:
    """A declaration and the identifiers that disagree, for a comparison of groups.

    The description of the design contradicts itself, so no test fits it and none is named:
    Guardian does not choose which of the two statements to believe. The user corrects the
    description, and the request is then judged against a design that says one thing.
    """
    if ctx.unit_ids is None or len(ctx.groups) < 2:
        return None
    s = unit_structure(ctx.unit_ids)
    if ctx.declared_independent and s["n_units_with_several_observations"]:
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity="critical", details={**s, "conflict": True},
            message=(f"The rows were declared independent, but {s['n_units_with_several_observations']} of the "
                     f"{s['n_units']} units in the identifiers appear more than once."),
            recommendation="If the same units were measured more than once, remove the declaration. If the "
                           "identifiers were reused for different units, give every unit its own identifier or "
                           "leave the identifiers out.")
    first = tuple(ctx.unit_ids[0])
    if ctx.matched and (len(set(first)) != len(first) or any(tuple(g) != first for g in ctx.unit_ids)):
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity="critical", details={**s, "conflict": True},
            message="The design was declared as matched, but the identifiers do not line up row by row across "
                    "the groups.",
            recommendation="Remove the declaration to have the rows aligned by identifier, or correct the "
                           "identifiers.")
    return None


def diag_unit_independence(ctx: CheckContext) -> CheckOutcome:
    """Independence of observations, from the declared design.

    Dependence cannot be read off the numbers. Without a declaration the
    outcome is NOT_EVALUABLE, never 'not applicable': the report says that
    independence was not assessed. Whether that stops the analysis is decision
    SeverityPolicy.require_declared_unit (strict by default).
    """
    assumption, diagnostic = "unit_independence", "Unit of analysis (declared design)"
    conflict = _design_conflict(ctx, assumption, diagnostic)
    if conflict is not None:
        return conflict
    if ctx.matched:
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={"redirect": "blocked", "basis": "declared"},
                            message="The design was declared as matched, and this test assumes independent groups.")
    if ctx.unit_ids is None:
        if ctx.declared_independent:
            return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "declared"},
                                message="Independence was declared by the user; it was not verified.")
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              "Independence was not assessed: no subject or sample identifier was supplied "
                              "and the rows were not declared independent.")
    s = unit_structure(ctx.unit_ids)
    if s["n_units_with_several_observations"] == 0:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={**s, "basis": "identifiers"},
                            message=f"{s['n_observations']} observations from {s['n_units']} distinct units.")
    summary = (f"{s['n_observations']} observations come from {s['n_units']} units; "
               f"{s['n_units_with_several_observations']} units contribute more than one "
               f"(maximum {s['max_observations_per_unit']}); "
               f"{s['n_units_in_several_groups']} appear in more than one group.")
    if s["complete_blocks"]:
        # The test asked for assumes independent groups, and the identifiers pair the groups up.
        # Identifiers that repeat between groups may be the same units, or labels that were reused
        # ("replicate 1" in each condition). Guardian cannot know which, so nothing runs and both
        # ways out are named.
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={**s, "redirect": "blocked", "basis": "identifiers"},
                            message=summary + " Every unit appears exactly once in each group.",
                            recommendation="If the identifiers only repeat between groups and the units are "
                                           "different, give every unit its own identifier, or leave the "
                                           "identifiers out and declare the rows independent.")
    advice = ("Reduce the data to one value per unit (aggregate_by_unit) and say what that discards, or use "
              "a model with the unit as a random or blocking factor." if s["aggregation_possible"] else
              "Use a model with the unit as a random or blocking factor; some units appear in more than one "
              "group, so per-unit averaging does not remove the dependence.")
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                        details={**s, "basis": "identifiers"},
                        message=summary + " Observations are not independent.", recommendation=advice)


def diag_row_independence(ctx: CheckContext) -> CheckOutcome:
    """Independence of the rows, for procedures in which one row is one unit:
    one-sample tests, correlation, regression and contingency tables.

    Settled by the same two inputs as the group comparisons: one identifier per
    row, or a declaration. A contingency table carries no identifiers, so it can
    only be declared. Without either the outcome is NOT_EVALUABLE, and under the
    strict policy the analysis does not run.
    """
    assumption, diagnostic = "independence", "Unit of analysis (declared design)"
    if ctx.unit_ids:
        rows = tuple(ctx.unit_ids[0])
        if any(tuple(g) != rows for g in ctx.unit_ids[1:]):
            return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                                message="The identifiers of the variables do not line up row by row.",
                                recommendation="Give one identifier per row, the same for every variable.")
        counts: Dict[Hashable, int] = {}
        for u in rows:
            counts[u] = counts.get(u, 0) + 1
        repeated = sum(1 for c in counts.values() if c > 1)
        details = {"n_observations": len(rows), "n_units": len(counts),
                   "n_units_with_several_observations": repeated,
                   "max_observations_per_unit": max(counts.values())}
        if repeated == 0:
            return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={**details, "basis": "identifiers"},
                                message=f"{len(rows)} rows from {len(counts)} distinct units.")
        also = " The rows were also declared independent; the identifiers contradict that." \
            if ctx.declared_independent else ""
        return CheckOutcome(
            assumption, diagnostic, Status.VIOLATED, severity="critical", details={**details, "basis": "identifiers"},
            message=(f"{len(rows)} rows come from {len(counts)} units; {repeated} units contribute more than "
                     f"one row (maximum {max(counts.values())}). Rows are not independent." + also),
            recommendation="Reduce the data to one row per unit and say what that discards, or use a model "
                           "with the unit as a random factor.")
    if ctx.declared_independent:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "declared"},
                            message="Independence was declared by the user; it was not verified.")
    return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                          "Independence was not assessed: no subject or sample identifier was supplied "
                          "and the rows were not declared independent.")


ONE_ROW_PER_UNIT = "one row per unit"


def diag_matching_complete(ctx: CheckContext) -> CheckOutcome:
    """The unit of analysis of a paired or blocked test: the same units under every condition.

    Settled by a declaration (row i is the same unit in every group) or by identifiers that form
    complete blocks (the router aligns the rows by identifier). Rows declared independent, or
    identifiers that never repeat, describe independent groups: the test stops and the
    independent-groups test is named, the mirror image of diag_unit_independence.
    """
    assumption, diagnostic = "matching_complete", "Matching (declared design)"
    if len(ctx.groups) == 1:
        # One-sample use of a matched-family test (signed-rank or sign test on one column): there is
        # nothing to match, and the unit of analysis is settled by the one-row-per-unit rule. The
        # outcome says which rule it is, so that it is decided as that rule is decided everywhere
        # else.
        asked = diag_row_independence(ctx)
        return replace(asked, details={**asked.details, "rule": ONE_ROW_PER_UNIT})
    conflict = _design_conflict(ctx, assumption, diagnostic)
    if conflict is not None:
        return conflict
    if ctx.matched:
        if ctx.unit_ids is None:
            basis, said = MATCHED_SOURCES[ctx.matched_source]
            return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": basis}, message=said)
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "identifiers"},
                            message=f"{ctx.sizes[0]} complete units.")
    if ctx.unit_ids is None:
        if ctx.declared_independent:
            return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                                details={"redirect": "independent", "basis": "declared"},
                                message="The rows were declared independent, and this test compares the "
                                        "same units under every condition.")
        # Nothing declared and nothing supplied: a missing declaration, not an observed violation.
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              "Matching was not assessed: the design was not declared as matched and no "
                              "identifiers were supplied.")
    s = unit_structure(ctx.unit_ids)
    if s["n_units_with_several_observations"] == 0:
        # Every identifier appears once. Either the groups hold different units, or the rows were
        # labelled per sample ("S1_before", "S1_after") instead of per unit. Guardian cannot know.
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={**s, "redirect": "independent", "basis": "identifiers"},
                            message=(f"{s['n_observations']} observations come from {s['n_units']} units: "
                                     "no unit appears in more than one group, and this test compares the "
                                     "same units under every condition."),
                            recommendation="If the same units were measured in every group, give each unit "
                                           "the same identifier in every group, or leave the identifiers "
                                           "out and declare the design as matched.")
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                        details={**s, "basis": "identifiers"},
                        message="A paired or blocked test was requested, but the identifiers do not form "
                                "complete blocks: the same units do not appear exactly once in every group.",
                        recommendation="Use a model with the unit as a random or blocking factor.")


def _two_values_only(values: np.ndarray) -> bool:
    """The values of one variable take two values only, where values that differ by rounding only
    are one value. The tolerance belongs to one variable: never pool two variables for it."""
    return _distinct(values, stop_at=3) == 2


def _looks_like_counts(values: np.ndarray) -> bool:
    """Every value is a non-negative whole number that a double can tell from its neighbours.
    Above 2**53 every double is a whole number, so data in a very large unit would all pass for
    counts."""
    return bool(np.all(values >= 0) and np.all(values == np.round(values)) and np.all(values <= LARGEST_EXACT_COUNT))


def _undeclared_outcome_note(two_values_only: bool, like_counts: bool, subject: str = "The data take") -> str:
    """What is said of an outcome type that nobody declared: that it is treated as continuous, and
    a hint when the values look like a binary outcome or like counts. Nothing acts on the hint,
    and it is not a guess of the type. One wording serves a single test and a matrix of features."""
    hint = ""
    if two_values_only:
        hint = f" {subject} two values only; if the outcome is binary, declare it."
    elif like_counts:
        hint = " All values are non-negative whole numbers; if they are counts, declare it."
    return "The outcome type was not declared; it is treated as continuous." + hint


def diag_outcome_type(ctx: CheckContext) -> CheckOutcome:
    """Declared outcome type. A declaration, not a test of the data. A declared type that
    contradicts a test of means stops it; for an ordinal outcome the rank test is named."""
    assumption, diagnostic = "outcome_type", "Outcome type (declared)"
    kind = ctx.outcome_type
    if kind is None:
        pooled = np.concatenate(ctx.groups)
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              _undeclared_outcome_note(_two_values_only(pooled), _looks_like_counts(pooled)))
    if kind == "continuous":
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, details={"basis": "declared"})
    if kind == "ordinal":
        return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                            details={"redirect": "rank"},
                            message="The outcome was declared ordinal, and a test of means needs an "
                                    "interval scale.")
    advice = {"count": "Use a count model (for sequencing counts a negative binomial model such as edgeR or "
                       "DESeq2; otherwise Poisson or negative binomial regression).",
              "binary": "Use a test for proportions (chi-square or Fisher's exact test on the 2 x 2 table)."}
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                        message=f"The outcome was declared as {kind}; a test of means does not apply.",
                        recommendation=advice[kind])


def min_attainable_p_mann_whitney(n1: int, n2: int) -> float:
    """Smallest two-sided exact p-value a Mann-Whitney test can return. With ties the exact
    p-value cannot go below it either: one allocation of n1 + n2 midranks is one in C(n1 + n2, n1)."""
    return min(1.0, 2 / math.comb(n1 + n2, n1))   # whole numbers: 2.0 / comb(1030, 515) raises OverflowError


def min_attainable_p_signed_rank(n_nonzero: int) -> float:
    """Smallest two-sided exact p-value of the Wilcoxon signed-rank and sign tests."""
    return min(1.0, 2 / 2 ** n_nonzero) if n_nonzero > 0 else 1.0   # 2.0 / 2 ** 1024 raises OverflowError


def _resolution_outcome(p_floor: float, alpha: float, what: str) -> CheckOutcome:
    assumption, diagnostic = "rank_resolution", "Smallest attainable exact p-value"
    if p_floor <= alpha:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, statistic=p_floor)
    return CheckOutcome(
        assumption, diagnostic, Status.VIOLATED, severity="critical", statistic=p_floor,
        message=(f"With {what} the smallest p-value this test can return is {p_floor:.3g}, above "
                 f"alpha = {alpha:g}. It cannot reject at this sample size."))


def diag_rank_resolution_two_sample(ctx: CheckContext) -> CheckOutcome:
    n1, n2 = ctx.sizes[:2]
    return _resolution_outcome(min_attainable_p_mann_whitney(n1, n2), ctx.alpha, f"n = {n1} and {n2}")


def _all_whole(*columns: Any) -> bool:
    """Are these all whole numbers? Double precision holds a whole number as it is, and the
    difference of two of them as it is wherever one double holds that difference: always when
    it is below 2 ** 53 in size. A larger difference is the nearest double, and no difference
    of two numbers that differ is zero. With a largest size of 2 ** 52, a signed test took a
    difference of up to 4,500 for none from there on."""
    for column in columns:
        column = np.asarray(column, dtype=float)
        if column.size and not bool(np.all(column == np.floor(column))):
            return False
    return True


def signed_differences(ctx: CheckContext) -> np.ndarray:
    """The differences a signed test ranks or counts, as they are on paper.

    One that is zero up to rounding is zero: (5.9 + 0.1) - 0.1 is not 5.9 in the last bit, and that
    is not a positive difference. Two that are equal up to rounding are equal: 5.4 - 5.1 is
    0.3000000000000007 and 6.3 - 6.0 is 0.2999999999999998, and the signed-rank test ranks sizes.
    Left as computed, seven pairs that all differ by 0.3 get p = 0.17 from SciPy 1.17.1, and
    p = 0.45 once the same data are written in tenths. Both rules use one tolerance, taken
    against the size of the data the differences were computed from.

    Whole numbers are exact, and so are their differences: no tolerance stands between two of
    them, at any size. With the tolerance, paired times in milliseconds
    (13 digits) that differ by 1 had no difference at all, and differences of 2 and 3 were tied."""
    d = ctx.differences()
    if _all_whole(*ctx.groups, *([ctx.mu0] if len(ctx.groups) == 1 else [])):
        return d                          # whole numbers are exact on paper, and so are their differences
    size = _size_of(*ctx.groups)
    d = np.where(np.abs(d) <= RELATIVE_TOLERANCE * size, 0.0, d)
    return np.sign(d) * _as_one_value(np.abs(d), size)


def diag_rank_resolution_paired(ctx: CheckContext) -> CheckOutcome:
    n = int(np.count_nonzero(signed_differences(ctx)))
    return _resolution_outcome(min_attainable_p_signed_rank(n), ctx.alpha, f"{n} non-zero difference(s)")


def diag_expected_frequencies(ctx: CheckContext) -> CheckOutcome:
    """Cochran's rule: an accuracy condition of the chi-square APPROXIMATION only."""
    assumption, diagnostic = "expected_frequencies", "Cochran's expected-frequency rule"
    if ctx.table is None:
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED,
                              "No contingency table was declared, so expected counts were not computed.")
    if ctx.table.sum() <= 0:
        return _not_evaluable(assumption, diagnostic, Reason.ZERO_VARIANCE, "The table is empty.")
    t = ctx.table
    expected = t.sum(axis=1, keepdims=True) @ t.sum(axis=0, keepdims=True) / t.sum()
    smallest, share_below_5 = float(expected.min()), float((expected < 5).mean())
    details = {"min_expected": smallest, "share_below_5": share_below_5}
    if smallest < 1 or (t.shape == (2, 2) and smallest < 5):
        severity = "critical"
    elif share_below_5 > 0.20:
        severity = "warning"
    else:
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED, statistic=smallest, details=details)
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity=severity, statistic=smallest,
                        details=details, message=f"Smallest expected count is {smallest:.2f}.",
                        recommendation="Collapse sparse categories, or use an exact or Monte Carlo test.")


def diag_table_is_2x2(ctx: CheckContext) -> CheckOutcome:
    assumption, diagnostic = "table_is_2x2", "Table shape"
    if ctx.table is None:
        return _not_evaluable(assumption, diagnostic, Reason.DESIGN_NOT_DECLARED, "No table was declared.")
    if ctx.table.shape == (2, 2):
        return CheckOutcome(assumption, diagnostic, Status.SATISFIED)
    return CheckOutcome(assumption, diagnostic, Status.VIOLATED, severity="critical",
                        message=f"Fisher's exact test is implemented for 2 x 2 tables; this one is "
                                f"{ctx.table.shape[0]} x {ctx.table.shape[1]}.",
                        recommendation="Collapse sparse categories, or use an exact or Monte Carlo test.")


DIAGNOSTICS: Dict[str, Callable[[CheckContext], CheckOutcome]] = {
    "unit_independence": diag_unit_independence,
    "row_independence": diag_row_independence,
    "matching_complete": diag_matching_complete,
    "outcome_type": diag_outcome_type,
    "normality_per_group": diag_normality_per_group,
    "normality_of_differences": diag_normality_of_differences,
    "normality_of_block_residuals": diag_normality_of_block_residuals,
    "equal_variance": diag_equal_variance,
    "rank_resolution_two_sample": diag_rank_resolution_two_sample,
    "rank_resolution_paired": diag_rank_resolution_paired,
    "expected_frequencies": diag_expected_frequencies,
    "table_is_2x2": diag_table_is_2x2,
    "outliers": diag_far_value_per_group,
    "outliers_of_differences": diag_far_value_of_differences,
    "outliers_of_residuals": diag_far_value_of_block_residuals,
    "linearity": diag_linearity_of_two_variables,
    "linearity_of_regression": diag_linearity_of_regression,
    "homoscedasticity": diag_homoscedasticity_of_regression,
    "residual_normality": diag_normality_of_regression_residuals,
    "serial_independence": diag_serial_independence,
}

# Checks that already exist as validators in guardian_core.py. The registry
# names them; bind them at start-up with bridge_legacy_validator. The three outlier checks, the
# check of linearity and the three checks on the residuals of a regression (constant variance,
# normality and the lag-1 correlation) were among them, and are the router's own now: the validators
# took the columns of a regression the other way round than the check of linearity, and tested the
# normality and the lag-1 correlation of each column and not of the residuals.
EXTERNAL_DIAGNOSTICS: Dict[str, str] = {
    "similar_shapes": "SimilarShapesValidator",
}


def bridge_legacy_validator(assumption: str, validator: Any, *, on_differences: bool = False,
                            on_block_residuals: bool = False,
                            not_applicable_reason: Optional[Reason] = None,
                            ) -> Callable[[CheckContext], CheckOutcome]:
    """Turn an existing validator object into a registry diagnostic."""
    def run(ctx: CheckContext) -> CheckOutcome:
        arrays = ([ctx.differences()] if on_differences else
                  [block_residuals(ctx).ravel()] if on_block_residuals else list(ctx.groups))
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = validator.validate(arrays, ctx.alpha)
        except Exception as exc:
            return _not_evaluable(assumption, type(validator).__name__, Reason.DIAGNOSTIC_ERROR,
                                  f"{type(exc).__name__}: {exc}")
        return outcome_from_legacy(assumption, result, not_applicable_reason=not_applicable_reason)
    return run


def aggregate_by_unit(ctx: CheckContext) -> CheckContext:
    """One mean per unit per group. Offered, never applied silently: it discards
    the within-unit replication. Refused when a unit sits in more than one group."""
    if ctx.unit_ids is None or not unit_structure(ctx.unit_ids)["aggregation_possible"]:
        raise GuardianInputError("per-unit aggregation applies only to units repeated within a single group")
    groups, ids = [], []
    for values, units in zip(ctx.as_supplied, ctx.unit_ids):   # identifiers pair with the values as supplied
        means, kept = [], []
        for k in dict.fromkeys(units):
            v = values[np.array([u == k for u in units])]
            v = v[np.isfinite(v)]
            if v.size:
                means.append(float(v.mean()))
                kept.append(k)
        groups.append(np.array(means))
        ids.append(tuple(kept))
    note = f"{sum(ctx.sizes)} observations were averaged to {sum(g.size for g in groups)} per-unit means"
    return replace(ctx, groups=tuple(groups), raw=tuple(groups), unit_ids=tuple(ids), listwise=False,
                   notes=ctx.notes + ctx.missing + (note,), missing=())


# ---------------------------------------------------------------------------
# 3. Data on which a statistic is not defined
# ---------------------------------------------------------------------------
def _undefined_correlation(c: CheckContext) -> Optional[str]:
    for i, g in enumerate(c.groups):
        if _flat(g):
            return f"variable {i + 1} takes a single value in the rows analysed, so the correlation is not defined."
    return None


def _undefined_rank_correlation(c: CheckContext) -> Optional[str]:
    """A rank correlation needs two variables that vary as it ranks them. Asked only whether a
    variable varies as its values are counted, and ranked as its values are written, nine values
    between 1.000000000001 and 1.000000000004 got rho = -1 with p = 1."""
    reason = _undefined_correlation(c)
    if reason is not None:
        return reason
    for i, g in enumerate(c.groups):
        if _one_value_as_ranked(g):
            return (f"variable {i + 1} takes a single value in the rows analysed as a rank test reads it, so the "
                    f"correlation is not defined. {READ_AS_ONE_VALUE}")
    return None


def _undefined_ranked_groups(c: CheckContext) -> Optional[str]:
    """Groups that are ranked together, each of them one value as the test ranks it. The same
    data written as their ranks are refused by the gate: every group is constant."""
    if all(_nothing_to_rank(g) for g in c.groups):
        return NOTHING_VARIES_AS_RANKED
    return None


def _undefined_welch_anova(c: CheckContext) -> Optional[str]:
    for i, g in enumerate(c.groups):
        if _flat(g):
            return (f"group {i + 1} has no variation, and Welch's ANOVA weights every group by the inverse of "
                    "its variance.")
    return None


def _undefined_paired_t(c: CheckContext) -> Optional[str]:
    if _flat(c.differences(), _size_of(*c.groups)):
        return "every within-pair difference is identical; there is no variation to test."
    return None


def _undefined_signed(c: CheckContext) -> Optional[str]:
    if not np.any(signed_differences(c)):
        return "every difference is zero; there is nothing to rank or count."
    return None


def _undefined_rm_anova(c: CheckContext) -> Optional[str]:
    if _no_residual_variation(c):
        return ("the conditions differ by the same amount in every unit, so there is no residual variation and "
                "the F statistic is not defined.")
    return None


def _undefined_table(c: CheckContext) -> Optional[str]:
    if c.table is None:
        return None   # the input-shape rule reports a missing table
    for axis, name in ((1, "row"), (0, "column")):
        empty = np.flatnonzero(c.table.sum(axis=axis) == 0)
        if empty.size:
            return (f"{name} {int(empty[0]) + 1} of the table holds no observations, so the expected counts are "
                    "not defined. Remove the empty category.")
    return None


def _undefined_fisher(c: CheckContext) -> Optional[str]:
    reason = _undefined_table(c)
    if reason is None and c.table is not None and float(c.table.sum()) > FISHER_LARGEST_TOTAL:
        return (f"the table holds {int(c.table.sum()):,} observations, and Fisher's exact test is computed here "
                f"for at most {FISHER_LARGEST_TOTAL:,}. Above that the exact computation returns no p-value, a "
                "wrong one, or does not finish.")
    return reason


def _undefined_friedman(c: CheckContext) -> Optional[str]:
    y = np.column_stack(c.groups)
    if all(_flat(row) for row in y):
        return "every unit has the same value under all conditions; there is nothing to rank."
    if all(_nothing_to_rank(row) for row in y):          # one value in every unit, as the test ranks it
        return ("every unit has the same value under all conditions, as its values are counted or as a rank test "
                "reads them; there is nothing to "
                f"rank. {READ_AS_ONE_VALUE}")
    return _undefined_ranked_groups(c)


def _a_line_of(target: np.ndarray, others: Sequence[np.ndarray]) -> bool:
    """Is `target` a constant plus multiples of the `others`, up to rounding?

    A column is known to one part in 10 ** 12 of its size, and what is left of
    the target after the least-squares fit is compared with what that much can add up to: in
    the target itself, and in each of the others times its coefficient. So the answer does not
    change with the unit of a column, nor when a value moves in its last place; and values near
    1,000,000 that vary in their ninth digit are a line of each other when they are one, although
    rounding leaves more of them unexplained than of values that vary freely. No column of the
    `others` is flat."""
    columns, moves = [], []
    for x in others:
        spread = float(np.ptp(x))
        columns.append((x - float(np.mean(x))) / spread)
        moves.append(float(np.max(np.abs(x))) / spread)        # its size, in the units of the column that is fitted
    design = np.column_stack([np.ones(target.size)] + columns)
    fitted = np.linalg.lstsq(design, target, rcond=None)[0]
    left = float(np.max(np.abs(target - design @ fitted)))
    return left <= RELATIVE_TOLERANCE * (float(np.max(np.abs(target))) + float(np.abs(fitted[1:]) @ np.asarray(moves)))


def _undefined_regression(c: CheckContext) -> Optional[str]:
    """Data on which ordinary least squares returns no test. The first column is
    the outcome, the others are the predictors."""
    outcome, predictors = c.groups[0], list(c.groups[1:])
    if _flat(outcome):
        return ("the outcome takes a single value in the rows analysed, so there is nothing for a predictor to "
                "explain: R-squared and the F statistic are not defined.")
    for i, x in enumerate(predictors):
        if _flat(x):
            return (f"predictor {i + 1} takes a single value in the rows analysed, so its coefficient cannot be told "
                    "from the intercept.")
    # Columns are linearly dependent exactly when one of them is a constant plus multiples of those before it.
    if any(_a_line_of(x, predictors[:i]) for i, x in enumerate(predictors) if i):
        return ("the predictors are linearly dependent in the rows analysed: one of them is a constant plus "
                "multiples of the others, so their coefficients are not determined. Remove one of them.")
    if _a_line_of(outcome, predictors):
        return ("the outcome is an exact linear function of the predictors in the rows analysed, up to the rounding of "
                "the data: no residual variation is left, so the standard errors and the t and F statistics are not "
                "defined.")
    return None


# The rules by the names the registry uses (procedures.UNDEFINED_RULES).
NOT_DEFINED_WHEN: Dict[str, Callable[[CheckContext], Optional[str]]] = {
    "variable_without_variation": _undefined_correlation,
    "group_without_variation": _undefined_welch_anova,
    "identical_differences": _undefined_paired_t,
    "no_nonzero_difference": _undefined_signed,
    "no_residual_variation": _undefined_rm_anova,
    "empty_row_or_column": _undefined_table,
    "units_without_variation": _undefined_friedman,
    "empty_or_too_large_table": _undefined_fisher,
    "variable_without_variation_as_ranked": _undefined_rank_correlation,
    "groups_without_variation_as_ranked": _undefined_ranked_groups,
    "no_test_from_least_squares": _undefined_regression,
}
assert set(NOT_DEFINED_WHEN) == UNDEFINED_RULES


# ---------------------------------------------------------------------------
# 4. What each design family is defined on
# ---------------------------------------------------------------------------
def _equal_length(c: CheckContext, at_least: int) -> bool:
    return len(c.groups) >= at_least and len(set(c.sizes)) == 1


# What each design family is defined on. A request that does not fit is refused before any
# assumption is assessed: nothing can be said about a chi-square test that was given no table.
INPUT_SHAPE: Dict[str, Tuple[Callable[[CheckContext], bool], str]] = {
    "two_independent": (lambda c: len(c.groups) == 2, "two groups of observations"),
    "k_independent": (lambda c: len(c.groups) >= 2, "two or more groups of observations"),
    "one_sample": (lambda c: len(c.groups) == 1, "one group of observations"),
    "matched": (lambda c: len(c.groups) == 1 or (len(c.groups) == 2 and _equal_length(c, 2)),
                "one column of values, or two columns of equal length measured on the same units"),
    "blocked": (lambda c: _equal_length(c, 3), "three or more conditions of equal length measured on the same units"),
    "correlation": (lambda c: len(c.groups) == 2 and _equal_length(c, 2), "two variables of equal length"),
    "regression": (lambda c: _equal_length(c, 2), "an outcome and one or more predictors of equal length"),
    "contingency": (lambda c: c.table is not None, "a contingency table of counts"),
}


def _input_problem(spec: ProcedureSpec, ctx: CheckContext) -> Optional[str]:
    """`ctx` has been through _prepare. Columns that share rows are judged by their lengths as
    supplied: removing missing values column by column can make two columns of different length
    equal, and their rows would then no longer be the rows of the table."""
    if ctx.row_labels_differ and len(ctx.as_supplied) >= 2 and (
            spec.family in ("correlation", "regression")
            or (spec.family in MATCHED_FAMILIES and ctx.unit_ids is None)):
        # Rows are paired by position in these families. With identifiers a matched design is
        # aligned by them, and the labels are not needed.
        return ROW_LABELS_DIFFER[0].upper() + ROW_LABELS_DIFFER[1:] + "."
    fits, needs = INPUT_SHAPE[spec.family]
    view = ctx
    if spec.family in ROW_ALIGNED and not ctx.listwise and len(ctx.as_supplied) >= 2:
        view = replace(ctx, groups=tuple(ctx.as_supplied))
    if not fits(view):
        sizes = ", ".join(str(n) for n in view.sizes)
        given = (f"{len(view.groups)} group(s) of observations (n = {sizes})" if view.groups else
                 "a contingency table and no observations" if view.table is not None else "no data")
        return f"This test needs {needs}. It was given {given}."
    need = MIN_COMPLETE_ROWS.get(spec.family, 2)
    if spec.family == "regression":       # one degree of freedom for the error: two rows more than predictors
        need = max(need, len(ctx.groups) + 1)
    if spec.family in ROW_ALIGNED and len(ctx.groups) >= 2 and min(ctx.sizes) < need:
        left = ("remained after the rows with a missing value were removed" if ctx.missing else "were supplied")
        return f"This test needs at least {need} complete rows. {min(ctx.sizes)} {left}."
    return None


# The sentence for each family is the registry's (procedures.FAMILIES); the two are one text.
assert {family: needs for family, (_fits, needs) in INPUT_SHAPE.items()} == FAMILIES


def ruleset_hash(registry: Mapping[str, ProcedureSpec] = REGISTRY, policy: SeverityPolicy = DEFAULT_POLICY) -> str:
    """Short fingerprint of the routing rules. Stamp it on every result and in the paper."""
    payload = {
        "policy": {k: getattr(policy, k) for k in sorted(policy.__dataclass_fields__)},
        "registry": {s.key: [s.blocked_counterpart, s.independent_counterpart, s.rank_counterpart, s.compares] + [
            (a.name, a.diagnostic, a.kind, a.on_violation, a.alternative, a.gate_at) for a in s.assumptions]
            for s in sorted(registry.values(), key=lambda s: s.key)},
        "two_condition_form": dict(sorted(TWO_CONDITION_FORM.items())),
        "one_sample_form": dict(sorted(ONE_SAMPLE_FORM.items())),
        # Rules that are not assumptions: where a statistic is not defined, how many complete rows
        # a test needs, and what counts as no variation.
        "undefined": {s.key: NOT_DEFINED_WHEN[s.undefined].__name__
                      for s in sorted(registry.values(), key=lambda s: s.key) if s.undefined is not None},
        "min_complete_rows": dict(sorted(MIN_COMPLETE_ROWS.items())),
        "relative_tolerance": RELATIVE_TOLERANCE,
        "magnitude_limits": list(MAGNITUDE_LIMITS),
        "smallest_spread": SMALLEST_SPREAD,
        "fisher_largest_total": FISHER_LARGEST_TOTAL,
        "code_rules": list(CODE_RULES),
        "result_rules": list(RESULT_RULES),
        "rank_tests_exact_up_to": {"signed_rank_differences": SIGNED_RANK_EXACT_UP_TO,
                                   "mann_whitney_both": MANN_WHITNEY_EXACT_BOTH_UP_TO,
                                   "mann_whitney_smaller": MANN_WHITNEY_EXACT_SMALLER_UP_TO,
                                   "mann_whitney_larger": MANN_WHITNEY_EXACT_LARGER_UP_TO},
        "matched_sources": {key: basis for key, (basis, _) in sorted(MATCHED_SOURCES.items())},
        "rank_correlations_exact_up_to": {"pairs": RANK_CORRELATION_EXACT_UP_TO,
                                          "kendall_without_ties": KENDALL_EXACT_WITHOUT_TIES_UP_TO,
                                          "pairs_with_ties": RANK_CORRELATION_EXACT_WITH_TIES_UP_TO,
                                          "orderings_with_ties": RANK_CORRELATION_ORDERINGS_AT_MOST},
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:12]


# ---------------------------------------------------------------------------
# 5. Router
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TraceStep:
    procedure: str
    outcomes: Tuple[CheckOutcome, ...]
    actions: Tuple[str, ...]   # one per outcome: ok | inform | warn | unverified | not_assessed | stop | reroute
    verdict: str               # "selected" | "left" | "stopped"
    because: str = ""


@dataclass(frozen=True)
class Decision:
    """What Guardian will run, and what it found.

    status
      clear       the procedure runs; EVERY assumption of the procedure was
                  assessed and none was violated
      caveats     the procedure runs; at least one assumption was assessed and
                  violated (other assumptions may also be unassessed: see
                  `not_checked`)
      unverified  the procedure runs; nothing was found violated, but at least
                  one assumption was not assessed: it could not be computed on
                  these data (too few observations, zero variance, ties), it
                  was not declared (outcome type; the unit of analysis under
                  the scoped policy), or Guardian has no check for it
      blocked     nothing runs: the unit of analysis is not settled, the declared
                  design or outcome type contradicts the requested test, the
                  input does not fit the test, or the test is not usable on
                  this table. `recommendations` then names the test to request.

    The test that runs is the test that was requested. The one exception is an
    exact computation of the same hypothesis in place of a failed approximation
    (Fisher's exact test for chi-square on a sparse 2 x 2 table); `rerouted`
    is True only then.

    One rule covers the three summary fields (`status`, `assumptions_satisfied`,
    `confidence_score`): nothing is reported as satisfied, clear or scored unless
    it was assessed. `not_assessed` holds the messages for the assumptions that no
    data could settle; `not_checked` names every unassessed assumption, whatever
    the reason. A procedure with an assumption Guardian has no check for
    (Wilcoxon signed-rank, Spearman, Kendall) is therefore never 'clear'. Word
    that state neutrally in the interface ("Guardian checks 2 of the 3
    assumptions of this test"): it describes Guardian, not the user's data.
    """
    requested: str
    selected: Optional[str]
    status: str
    estimand: Optional[str]
    caveats: Tuple[str, ...]
    not_assessed: Tuple[str, ...]
    recommendations: Tuple[Tuple[str, str], ...]   # (procedure key, why it was named)
    # Assumptions with a critical-grade finding. They are shown first, next to the result and in
    # every export. There is no acknowledgement step: the interface and the API behave the same.
    critical_findings: Tuple[str, ...]
    trace: Tuple[TraceStep, ...]
    ruleset: str
    # What was asked, for the record. With the switch off, a procedure that has distributional
    # checks is never 'clear'. A procedure that has none (sign test, Friedman, chi-square,
    # Fisher's exact) is not affected by the switch, and this field is the only trace of it.
    check_assumptions: bool = True

    @property
    def rerouted(self) -> bool:
        return self.selected is not None and self.selected != self.requested

    @property
    def notes(self) -> Tuple[str, ...]:
        """Everything the user is shown next to the result."""
        out = list(self.caveats)
        out.extend(f"Not assessed: {m}" for m in self.not_assessed)
        return tuple(out)

    # ---- fields the existing API consumers read ----
    @property
    def can_proceed(self) -> bool:
        """True only when the REQUESTED test is the one that runs."""
        return self.status != "blocked" and self.selected == self.requested

    @property
    def violated(self) -> Tuple[str, ...]:
        """Assumptions of the last procedure considered that were assessed and violated.
        A check reported for information only (equal variances under Welch) is not one."""
        if not self.trace:
            return ()
        last = self.trace[-1]
        return tuple(o.assumption for o, act in zip(last.outcomes, last.actions)
                     if o.status is Status.VIOLATED and act in ("warn", "stop", "reroute"))

    @property
    def not_checked(self) -> Tuple[str, ...]:
        """Assumptions of the last procedure considered that were NOT assessed, whatever the
        reason: no diagnostic, no declaration, or not computable on these data."""
        if not self.trace:
            return ()
        last = self.trace[-1]
        return tuple(o.assumption for o, act in zip(last.outcomes, last.actions)
                     if o.status is Status.NOT_EVALUABLE and act != "inform")

    @property
    def assumptions_satisfied(self) -> Optional[bool]:
        """True only when the procedure runs, every assumption was assessed and none was violated.
        False when an assessed assumption was violated, at any severity.
        None otherwise: something was not assessed, or nothing ran and nothing was found violated."""
        if not self.trace:
            return None
        if self.violated:
            return False
        if self.not_checked or self.selected is None:
            return None
        return True

    @property
    def confidence_score(self) -> Optional[float]:
        """The existing display heuristic. None unless the procedure runs and every one of its
        assumptions was assessed: a score over part of the checks would be unearned."""
        if self.status == "blocked" or not self.trace or self.not_checked:
            return None
        weights = {"critical": 3.0, "warning": 2.0, "minor": 1.0}
        last = self.trace[-1]
        found = [o for o, act in zip(last.outcomes, last.actions) if act == "warn"]
        if not found:
            return 1.0
        return round(max(0.0, 1 - sum(weights[o.severity] for o in found) / (len(found) * 3.0 * 1.2)), 3)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe form for the API."""
        return {
            "requested": self.requested, "selected": self.selected, "status": self.status,
            "rerouted": self.rerouted, "estimand": self.estimand,
            "can_proceed": self.can_proceed, "assumptions_satisfied": self.assumptions_satisfied,
            "confidence_score": self.confidence_score,
            "violated": list(self.violated), "not_checked": list(self.not_checked), "notes": list(self.notes),
            "recommendations": [{"procedure": k, "because": why} for k, why in self.recommendations],
            "critical_findings": list(self.critical_findings), "ruleset": self.ruleset,
            "check_assumptions": self.check_assumptions,
            "trace": [{
                "procedure": t.procedure, "verdict": t.verdict, "because": t.because,
                "checks": [{
                    "assumption": o.assumption, "diagnostic": o.diagnostic, "status": o.status.value,
                    "severity": o.severity, "p_value": o.p_value, "statistic": o.statistic,
                    "reason": None if o.reason is None else o.reason.value, "message": o.message,
                    "action": act,
                } for o, act in zip(t.outcomes, t.actions)],
            } for t in self.trace],
        }


def _evaluate_one(spec: ProcedureSpec, a: AssumptionSpec, ctx: CheckContext,
                  diagnostics: Mapping[str, Any]) -> CheckOutcome:
    if a.diagnostic is None:
        return _not_evaluable(a.name, "none", Reason.NO_DIAGNOSTIC,
                              f"{a.name.replace('_', ' ')}: Guardian has no check for this assumption.")
    if a.kind == "diagnosed" and not ctx.check_assumptions:
        # The declared and structural rules are not affected by the switch.
        return _not_evaluable(a.name, "switched off", Reason.SWITCHED_OFF,
                              f"{a.name.replace('_', ' ')}: assumption checks were switched off for this request.")
    check = diagnostics[a.diagnostic]
    try:
        outcome = check(ctx)
    except (GuardianInputError, UnboundDiagnosticError):
        raise
    except Exception as error:
        # A check that raises has not passed. route() does not raise because a check did.
        return _not_evaluable(a.name, a.diagnostic, Reason.DIAGNOSTIC_ERROR,
                              f"{a.name.replace('_', ' ')} was not assessed: the check failed "
                              f"({type(error).__name__}: {error}).")
    if not isinstance(outcome, CheckOutcome):   # None, a word, a number: no outcome, so no pass
        return _not_evaluable(a.name, a.diagnostic, Reason.DIAGNOSTIC_ERROR,
                              f"{a.name.replace('_', ' ')} was not assessed: the check returned "
                              f"{type(outcome).__name__}, not an outcome.")
    return outcome if outcome.assumption == a.name else replace(outcome, assumption=a.name)


def _action(a: AssumptionSpec, o: CheckOutcome, policy: SeverityPolicy) -> str:
    """What one outcome does to the analysis.

    One rule in one function: a check that could not be evaluated is handled
    like a violation of the same assumption. It is never 'ok', and it is never
    stricter than the violation it stands in for.
    """
    if o.status in (Status.SATISFIED, Status.NOT_APPLICABLE):
        return "ok"
    if a.on_violation == "inform":
        return "inform"
    if o.status is Status.VIOLATED:
        return a.on_violation if o.code >= SEVERITY_CODE[a.gate_at] else "warn"
    if o.reason in (Reason.NO_DIAGNOSTIC, Reason.SWITCHED_OFF):
        return "not_assessed"
    if o.reason is Reason.DESIGN_NOT_DECLARED:
        # A matched test is defined on within-unit differences, so it never runs on pairs nobody
        # declared, under either policy. For the other unit rules the policy decides.
        # With one column there is nothing to match, and what was not declared is the rule for
        # one row per unit: it is decided as for the one-sample t-test, by the policy. Decided
        # as a matched design that nobody declared, one column under a signed test never ran
        # under the policy that lets the one-sample t-test run.
        matched_design = a.name == "matching_complete" and o.details.get("rule") != ONE_ROW_PER_UNIT
        strict = matched_design or (policy.require_declared_unit and a.name in UNIT_OF_ANALYSIS)
        return "stop" if strict else "not_assessed"
    return "unverified" if a.on_violation == "warn" else "stop"


def _rows_together(ctx: CheckContext, arrays: Sequence[np.ndarray], ids, removed: str) -> CheckContext:
    """The view for columns that share rows: a row with a missing value in any column is removed
    from every column. Removing them column by column and pairing what is left pairs values from
    different rows: one missing value in each of two columns turned r = 0.96 into r = 0.48."""
    keep = np.all([np.isfinite(a) for a in arrays], axis=0)
    gone = int((~keep).sum())
    return replace(ctx, groups=tuple(a[keep] for a in arrays), raw=tuple(arrays), unit_ids=ids, listwise=True,
                   missing=(removed.format(n=gone),) if gone else ())


def _as_blocked(ctx: CheckContext) -> CheckContext:
    """Align every group to the unit order of the first (identifiers form complete blocks), on the
    values as supplied, then keep the units that are complete."""
    if ctx.matched:
        return ctx
    supplied, first = ctx.as_supplied, ctx.unit_ids[0]
    arrays = [supplied[0]]
    for values, ids in zip(supplied[1:], ctx.unit_ids[1:]):
        position = {u: i for i, u in enumerate(ids)}
        arrays.append(values[np.array([position[u] for u in first])])
    return _rows_together(replace(ctx, matched=True, declared_independent=False), arrays,
                          tuple(first for _ in supplied), "{n} unit(s) with a missing value were removed")


def _prepare(spec: ProcedureSpec, ctx: CheckContext) -> CheckContext:
    """The view of the data this procedure analyses.

    Independent groups: as cleaned by make_context, group by group. Columns that share rows are
    cleaned row by row. A matched procedure asked for with identifiers that form complete blocks
    has its rows aligned by identifier first; not when the rows were also declared independent,
    which is a contradiction that diag_matching_complete reports.
    """
    supplied = ctx.as_supplied
    if ctx.listwise or len(supplied) < 2:
        return ctx
    if spec.family in MATCHED_FAMILIES:
        if (not ctx.declared_independent and ctx.unit_ids is not None
                and unit_structure(ctx.unit_ids)["complete_blocks"]):
            return _as_blocked(ctx)
        return ctx
    if spec.family in ("correlation", "regression") and len({a.size for a in supplied}) == 1:
        return _rows_together(ctx, list(supplied), ctx.unit_ids,
                              "{n} row(s) with a missing value in any variable were removed")
    return ctx


_COMMON_FIRST_WORDS = ("Paired", "Repeated-measures", "One-sample", "One-way", "Sign", "Chi-square", "Ordinary")


def _in_sentence(label: str) -> str:
    """A procedure label inside a sentence: 'the paired t-test', "Welch's ANOVA", 'the Friedman test'."""
    if label.split(" ", 1)[0] in _COMMON_FIRST_WORDS:
        label = label[0].lower() + label[1:]
    return label if "'s " in label else f"the {label}"


def _named_counterpart(spec: ProcedureSpec, o: CheckOutcome, ctx: CheckContext,
                       registry: Mapping[str, ProcedureSpec]) -> Tuple[Optional[str], str, CheckContext]:
    """The test a design or outcome-type stop names, the sentence that names it, and the context
    in which to try it. It is named, never run."""
    redirect, declared = o.details.get("redirect"), o.details.get("basis") == "declared"
    if redirect == "blocked":
        # With two groups the blocked test (three or more conditions) does not fit; its probe
        # stops on the number of groups and names its two-condition form, which is passed on.
        how = ("Request {label}, or remove the matched declaration." if declared
               else "If the same units were measured in every group, request {label}.")
        return spec.blocked_counterpart, how, ctx   # the probe aligns by identifier itself (_prepare)
    if redirect == "independent":
        how = ("Request {label}, or declare the design as matched." if declared
               else "If the groups hold different units, request {label}.")
        return spec.independent_counterpart, how, ctx
    if redirect == "rank":
        return (spec.rank_counterpart,
                "Request {label}, or declare the outcome continuous if the scale is to be treated as interval.", ctx)
    return None, "", ctx


def _require_bound(spec: ProcedureSpec, diagnostics: Mapping[str, Any]) -> None:
    """A diagnostic the procedure lists and nothing provides is a wiring error. It is raised on
    every request, whatever the data and the declarations, so it cannot hide behind a stop."""
    for a in spec.assumptions:
        if a.diagnostic is not None and a.diagnostic not in diagnostics:
            raise UnboundDiagnosticError(
                f"{spec.key} needs diagnostic {a.diagnostic!r} "
                f"({EXTERNAL_DIAGNOSTICS.get(a.diagnostic, 'unknown')}); bind it with bridge_legacy_validator")


def route(requested: str, ctx: CheckContext, *, registry: Mapping[str, ProcedureSpec] = REGISTRY,
          diagnostics: Mapping[str, Any] = DIAGNOSTICS, _seen: Tuple[str, ...] = (),
          _probe: bool = False) -> Decision:
    """Decide whether the requested procedure runs, from the declared design and the procedure's
    own assumptions. The requested procedure is the only one that can be selected, apart from an
    exact computation of the same hypothesis.

    `_seen` and `_probe` are internal. A probe answers one question, "would this test stop on
    this input?", and computes only what can stop it: the input shape and the assumptions whose
    violation stops or reroutes. In this registry those are the declared assumptions and the
    table rules, so a probe computes no distributional diagnostic. Every test is probed before
    it is named, and the exact test is probed before it replaces an approximation.
    """
    origin = resolve(requested, registry)
    current, seen, trace, caveats = origin, list(_seen), [], []
    rules = ruleset_hash(registry, ctx.policy)

    def decision(selected, status, estimand, not_assessed=(), recommendations=(), critical=()):
        return Decision(origin, selected, status, estimand, tuple(dict.fromkeys(caveats)), tuple(not_assessed),
                        tuple(recommendations), tuple(critical), tuple(trace), rules, ctx.check_assumptions)

    def probe(key, probe_ctx):
        return route(key, probe_ctx, registry=registry, diagnostics=diagnostics, _seen=tuple(seen), _probe=True)

    def named_after_probe(key, probe_ctx, reason):
        """The test to name: `key` if it would run on this input; otherwise whatever it names
        itself (an ordinal outcome, say); otherwise nothing."""
        if key is None or key in seen:
            return ()
        trial = probe(key, probe_ctx)
        return ((key, reason),) if trial.status != "blocked" else trial.recommendations

    def labels(recommendations):
        return " or ".join(_in_sentence(registry[k].label) for k, _ in recommendations)

    def stopped(spec, outcomes, actions, a, o):
        reason = o.message or f"{a.name.replace('_', ' ')} could not be evaluated"
        target, how, probe_ctx = _named_counterpart(spec, o, ctx, registry)
        recommendations = named_after_probe(target, probe_ctx, reason)
        said = " " + how.format(label=labels(recommendations)) if recommendations else ""
        trace.append(TraceStep(spec.key, outcomes, actions, "stopped", reason))
        caveats.append(f"{spec.label} does not run: {reason}{said} {o.recommendation}".strip())
        return decision(None, "blocked", None, recommendations=recommendations)

    while True:
        spec = registry[current]
        seen.append(current)
        _require_bound(spec, diagnostics)
        ctx = _prepare(spec, ctx)   # the rows this procedure analyses; missing values removed to fit it
        if not trace:
            caveats.extend(ctx.notes + ctx.missing)
        problem = _input_problem(spec, ctx)
        if problem is not None:   # nothing was assessed, so nothing is reported as assessed
            # The wrong number of groups for this test. The form for the number that was given is
            # named, after a probe like any other named test: a form named unchecked would not
            # run in about one case in five.
            form, count = ((TWO_CONDITION_FORM.get(spec.key), "two conditions") if len(ctx.groups) == 2 else
                           (ONE_SAMPLE_FORM.get(spec.key), "one sample") if len(ctx.groups) == 1 else (None, ""))
            recommendations = named_after_probe(form, ctx, problem)
            if recommendations:
                problem += f" For {count} request {labels(recommendations)}."
            trace.append(TraceStep(current, (), (), "stopped", problem))
            caveats.append(f"{spec.label} does not run: {problem}")
            return decision(None, "blocked", None, recommendations=recommendations)
        # The design gate. What was declared is settled first, in the order listed: the unit of
        # analysis, then the outcome type. Until it is, no diagnostic is computed from the data.
        # A check on rows whose pairing or independence nobody has stated says nothing, and an
        # undeclared request must give the same answer whatever the data look like.
        assessed: List[AssumptionSpec] = []
        outcomes_so_far: List[CheckOutcome] = []
        actions_so_far: List[str] = []
        for a in spec.assumptions:
            if a.kind != "declared":
                break
            o = _evaluate_one(spec, a, ctx, diagnostics)
            act = _action(a, o, ctx.policy)
            assessed.append(a)
            outcomes_so_far.append(o)
            actions_so_far.append(act)
            if act == "stop":
                return stopped(spec, tuple(outcomes_so_far), tuple(actions_so_far), a, o)
        # The design is settled. Can the statistic be computed on these data at all? If not, the
        # test stops here with the reason, and no check is reported for a test that cannot run.
        # (Left to the executor, such a test was selected or named first and refused afterwards.)
        reason = NOT_DEFINED_WHEN[spec.undefined](ctx) if spec.undefined is not None else None
        if ctx.groups and all(_flat(g) for g in ctx.groups):
            # For every procedure: the gate refuses data in which no group varies, and this is the
            # same rule for the rows the procedure analyses. All 5s against all 7s plus one
            # incomplete unit passes the gate, and once that unit is removed nothing varies. Left
            # to the gate alone, that was refused for a declared design and ran for the same
            # design by identifiers. It comes after the design gate, like every other rule that
            # looks at the data: an undeclared request is told to declare its design first.
            reason = NOTHING_VARIES
        if reason is not None:
            trace.append(TraceStep(current, tuple(outcomes_so_far), tuple(actions_so_far), "stopped", reason))
            caveats.append(f"{spec.label} does not run: {reason}")
            return decision(None, "blocked", None)
        for a in spec.assumptions[len(assessed):]:
            if _probe and a.on_violation not in ("stop", "reroute"):
                continue   # it cannot stop the test, so a probe does not compute it
            o = _evaluate_one(spec, a, ctx, diagnostics)
            assessed.append(a)
            outcomes_so_far.append(o)
            actions_so_far.append(_action(a, o, ctx.policy))
        outcomes, actions = tuple(outcomes_so_far), tuple(actions_so_far)
        hit = next(((a, o, act) for a, o, act in zip(assessed, outcomes, actions)
                    if act in ("stop", "reroute")), None)
        if hit is None:
            break
        a, o, act = hit
        if act == "reroute" and a.alternative not in seen:   # an approximation exit; nothing else reroutes
            # The exact computation replaces the approximation only where it can itself run
            # (Fisher's exact test: 2 x 2 tables). Otherwise the requested test stops with its own reason.
            if probe(a.alternative, ctx).status != "blocked":
                reason = o.message or f"{a.name.replace('_', ' ')} could not be evaluated"
                trace.append(TraceStep(current, outcomes, actions, "left", reason))
                caveats.append(f"{spec.label} was not used: {reason} {registry[a.alternative].label} is an "
                               "exact computation of the same hypothesis.")
                current = a.alternative
                continue
        return stopped(spec, outcomes, actions, a, o)

    if _probe:   # it would run; what it would report is not a probe's business
        trace.append(TraceStep(current, outcomes, actions, "selected"))
        return decision(current, "unverified", spec.estimand)

    recommendations, critical = [], []
    for a, o, act in zip(spec.assumptions, outcomes, actions):
        if act == "inform" and o.status is Status.VIOLATED:
            caveats.append(f"For information ({a.why}): {o.message}")
        elif act == "warn":
            caveats.append(f"{o.severity.capitalize()}: {o.message}")
            if o.code >= SEVERITY_CODE[a.gate_at]:
                critical.append(a.name)
        elif act == "unverified":
            caveats.append(f"Not verified: {o.message}")
        serious = (act == "warn" and o.code >= SEVERITY_CODE[a.gate_at]) or act == "unverified"
        if serious and a.alternative and a.alternative not in seen:
            # Name an alternative only if it would itself run cleanly on these data. This is a full
            # trial, not a probe: the requested test has already been assessed, and "cleanly" is a
            # statement about the alternative's own checks.
            trial = route(a.alternative, ctx, registry=registry, diagnostics=diagnostics, _seen=tuple(seen))
            # "Cleanly" means: it runs, nothing critical, and every check it has could be computed on
            # these data. An assumption Guardian has no check for (symmetry) does not rule it out.
            if (trial.selected == a.alternative and not trial.critical_findings
                    and "unverified" not in trial.trace[-1].actions):
                recommendations.append((a.alternative, o.message))
    if ctx.sequential and not any(a.name == "serial_independence" for a in spec.assumptions):
        # A declaration that is not used is said to be not used. (v1.2.0 ran a lag-1 autocorrelation
        # check for six requirement lists when the order was declared sequential. Here independence
        # is the declared unit of analysis, and the lag-1 check is kept for regression residuals.)
        caveats.append("For information: the row order was declared sequential. This test has no check for "
                       "serial dependence, so that declaration was not used.")
    not_assessed = tuple(o.message for o, act in zip(outcomes, actions) if act == "not_assessed")
    trace.append(TraceStep(current, outcomes, actions, "selected"))
    # Nothing is "clear" unless every assumption was assessed. A violation that was found outranks a
    # check that was not made; `not_checked` still lists the latter.
    unchecked = "unverified" in actions or "not_assessed" in actions
    status = "caveats" if "warn" in actions else "unverified" if unchecked else "clear"
    return decision(current, status, spec.estimand, not_assessed, recommendations, critical)


# ---------------------------------------------------------------------------
# 6. The rank tests and the two rank correlations: the method is chosen here, by the data
# ---------------------------------------------------------------------------
def _tied(values: np.ndarray) -> bool:
    return int(np.unique(values).size) < int(values.size)


ON_PAPER_DIGITS = 12
# Two values that are written alike with 12 significant digits lie within one part in 10 ** 11 of
# each other. Only values this near are written out and compared.
ON_PAPER_REACH = 1.1e-11


def _as_written(value: float) -> float:
    """One value as it is written with 12 significant digits, and never coarser than whole numbers:
    from 10 ** 12 on, where 12 digits no longer reach the units, it is the nearest whole number.
    A whole number is its own value at any size."""
    if abs(value) >= 1e12:
        return round(value, 0)
    return float(f"{value:.{ON_PAPER_DIGITS - 1}e}")


def _as_on_paper(values: Any) -> np.ndarray:
    """The values as a rank test ranks them. A value is ranked as it is written with
    12 significant digits, and never coarser than whole numbers: 0.1 + 0.2 and 0.3 are one value.
    Values that are written alike come back as that written value, and every other value comes
    back as it was given. So the ranks of what comes back are the ranks of the values as each is
    written by itself, the order of the values is kept, and a column that went through here does
    not change when it goes through again.

    The rule looks at one value at a time. Nothing depends on the sign of the column or on the
    order of its values: with 1e15 beside them, 1, 2 and 3 are three values, and a chain of
    values, each close to the next, is no case of its own. Two different whole numbers are two
    values at any size (times in milliseconds have 13 digits), and 0 and 5e-324 are two values,
    as they are two differences for the signed-rank test. A rule that compares each value with
    its neighbour and cuts a chain from its smallest value on makes groups that change with
    the sign of the column, and whole numbers of 13 digits one rank.

    Only values within reach of each other can be written alike, and a whole number is written as
    itself. So the values are sorted once and only those with a near neighbour are written out:
    data without near neighbours cost no step in Python."""
    v = np.asarray(values, dtype=float).ravel()
    out = v.copy()
    if v.size < 2:
        return out
    order = np.argsort(v, kind="stable")
    x = v[order]
    with np.errstate(over="ignore", invalid="ignore"):      # beside the largest double, and beside a value that is no number
        near = np.diff(x) <= ON_PAPER_REACH * np.maximum(np.abs(x[1:]), np.abs(x[:-1]))
        whole = x == np.floor(x)
    close = np.zeros(x.size, dtype=bool)
    close[1:] |= near
    close[:-1] |= near
    close &= ~whole & np.isfinite(x)
    if not close.any():
        return out
    written = {value: _as_written(value) for value in set(x[close].tolist())}
    as_written = x.copy()                 # a whole number is its own written value, and a value with no other within reach is alone with its
    as_written[close] = [written[value] for value in x[close].tolist()]
    alike = as_written[1:] == as_written[:-1]         # the written values stand in the order of the values
    shared = np.zeros(x.size, dtype=bool)
    shared[1:] |= alike
    shared[:-1] |= alike
    shared &= close
    out[order[shared]] = as_written[shared]
    return out


def _on_paper(*columns: np.ndarray) -> List[np.ndarray]:
    """The columns with the values that are written alike made equal (`_as_on_paper`), across all of them.
    This is what a rank test ranks: 0.1 + 0.2 and 0.3 are one rank, as 3 and 3 are
    when the same data are written in tenths. With only the differences of a signed test
    treated so, the p-value of a rank correlation changed with the unit of the data."""
    sizes = [int(np.asarray(c).size) for c in columns]
    if sum(sizes) == 0:
        return [np.asarray(c, dtype=float) for c in columns]
    as_one = _as_on_paper(np.concatenate([np.asarray(c, dtype=float).ravel() for c in columns]))
    stops = np.cumsum(sizes)
    return [as_one[stop - n:stop] for n, stop in zip(sizes, stops)]


def as_ranked(*columns: Any) -> List[np.ndarray]:
    """The columns as the rank tests rank them. A value is ranked as it is written
    with 12 significant digits, and never coarser than whole numbers: values that are written
    alike, in whichever column they stand, come back as that written value (0.1 + 0.2 and 0.3 as
    0.3), and every other value comes back as it was given. A caller that ranks by itself gets the
    ranks of this module by ranking these, and what went through here does not change when it goes
    through again. Each column is read by the rules of the gate, and two different whole numbers
    that one double holds are refused, as the rank tests refuse them."""
    read = [_one_column(column, "each column") for column in columns]
    if any(_reaches_two_to_the_53(column) for column in read):
        _refuse_whole_numbers_read_as_one(*columns)
    return _on_paper(*read)


def _one_value_as_ranked(values: Any) -> bool:
    """Do these values come out as one value when a rank test ranks them? Each is
    written with 12 significant digits, and all of them are written alike."""
    written = _as_on_paper(values)
    return written.size > 0 and bool(np.all(written == written[0]))


def _nothing_to_rank(values: Any) -> bool:
    """A rank test finds no variation in these values: as they are counted (they
    differ by rounding at most), or as it ranks them (they are written alike).
    The two rules do not cover each other. Values that agree in 12 digits can lie ten times
    further apart than rounding, and two values within rounding can be written differently. A
    rank test runs on what varies by both."""
    return _flat(values) or _one_value_as_ranked(values)


def _two_groups_as_ranked(x: Any, y: Any) -> List[np.ndarray]:
    """Two groups that are ranked together: read by the rules of the gate, refused when two
    different whole numbers of them are one double, and in the rank order of their values as
    they are written (`_in_rank_order`)."""
    columns = [_one_column(x, "each group"), _one_column(y, "each group")]
    if any(_reaches_two_to_the_53(column) for column in columns):
        _refuse_whole_numbers_read_as_one(x, y)
    return _in_rank_order(*columns)


def _doubled_midranks(values: np.ndarray) -> np.ndarray:
    """Midranks times 2. They are whole numbers, so sums of them are compared exactly. They are
    counted from the order of the values and from nothing else. SciPy 1.11.3 adds the values up
    to see whether one of them is no number: for data that hold values near 1.8e308 of both signs
    that sum is no number, and neither were its ranks."""
    values = np.asarray(values, dtype=float).ravel()
    _, place, count = np.unique(values, return_inverse=True, return_counts=True)
    highest = np.cumsum(count)                         # the highest rank among the values that are equal
    return (2 * highest - count + 1)[place.ravel()].astype(np.int64)


def _in_rank_order(*columns: np.ndarray) -> List[np.ndarray]:
    """The columns as a rank test computes on them: small whole numbers that stand in the order of
    the values as they are written, ties kept, across all of the columns (their midranks, times
    2). A rank test reads nothing but that order. So no arithmetic meets the values themselves,
    here or in SciPy, and the answer for values near 1.8e308 is the answer for 1, 2 and 3 on
    every version."""
    written = _on_paper(*columns)
    sizes = [int(c.size) for c in written]
    if sum(sizes) == 0:
        return written
    places = _doubled_midranks(np.concatenate(written)).astype(float)
    stops = np.cumsum(sizes)
    return [places[stop - n:stop] for n, stop in zip(sizes, stops)]


def signed_rank_is_exact(n_nonzero: int) -> bool:
    """Is the signed-rank p-value of this many non-zero differences exact?"""
    return n_nonzero <= SIGNED_RANK_EXACT_UP_TO


def mann_whitney_is_exact(n1: int, n2: int) -> bool:
    """Is the Mann-Whitney p-value of groups of these sizes exact?"""
    smaller, larger = min(n1, n2), max(n1, n2)
    return larger <= MANN_WHITNEY_EXACT_BOTH_UP_TO or (
        smaller <= MANN_WHITNEY_EXACT_SMALLER_UP_TO and larger <= MANN_WHITNEY_EXACT_LARGER_UP_TO)


def _in_common_steps(doubled: np.ndarray) -> np.ndarray:
    """Doubled midranks divided by what they all share. Without ties every one is even, and
    differences of one size all have the same rank: the sums then take far fewer values."""
    return doubled // int(np.gcd.reduce(doubled))


def _named_alternative(alternative: Any) -> str:
    named = _text_of(alternative)
    if named not in ALTERNATIVES:
        raise GuardianInputError(f"alternative must be one of {ALTERNATIVES}")
    return named


def _one_column(values: Any, what: str) -> np.ndarray:
    """What the two counts and the two tests take: read by the rules of the gate, so that a caller
    who reaches them from outside gets the gate's sentences and no number made from a text."""
    a = _as_numbers(values)
    if a.ndim != 1 or not np.isfinite(a).all():
        raise GuardianInputError(f"{what} must be one column of numbers, none missing and none infinite")
    return a


def exact_p_signed_rank(d: Any, alternative: str = "two-sided") -> float:
    """Exact p-value of the signed-rank test for the differences `d`, ties included. A difference
    of zero takes no part, as in signed_rank_test.

    Under the null every pattern of signs is equally likely. The patterns are not listed, they are
    counted: after each difference, share[s] is the share of the patterns so far whose positive
    ranks sum to s (in doubled midranks, which are whole numbers). Flipping every sign maps a sum s
    to total - s, so the two tails at the observed sum are one count, the one at the smaller of
    the two, and sums above it are never needed. Two-sided: twice that tail, at most 1.
    "greater" is the chance of a sum of positive ranks at least as large as the observed
    one, "less" of one at most as large; the tail on the far side of the observed sum is 1 minus
    the counted tail plus the share of the observed sum itself.
    Every share is a whole number of patterns divided by a power of two, so the count is exact
    while that number is below 2 ** 53 (up to 52 differences), and correct to about 13 digits
    above: only additions of positive numbers follow. The ranks are taken in sorted order, so the
    last bit does not depend on the order of the rows, and the shares are added up with correct
    rounding (math.fsum), so it does not depend on the machine either: numpy's own sum adds in an
    order that differs between processors and between its own versions. A share below 5e-324 is
    zero: that takes more than a thousand differences, twice the largest sample the router sends
    here."""
    alternative = _named_alternative(alternative)
    d = _one_column(d, "the differences")
    d = d[d != 0]                         # as signed_rank_test does
    if d.size == 0:
        return 1.0
    doubled = _in_common_steps(_doubled_midranks(np.abs(d)))
    observed = int(doubled[d > 0].sum())
    opposite = int(doubled.sum()) - observed
    smaller = min(observed, opposite)
    if int(doubled.size) * (smaller + 1) > EXACT_COUNT_ADDITIONS_AT_MOST:
        raise ValueError(TOO_LARGE_TO_COUNT)
    share = np.zeros(smaller + 1)
    share[0] = 1.0
    for rank in np.sort(doubled).tolist():
        share *= 0.5
        if rank <= smaller:
            share[rank:] += share[:smaller + 1 - rank]
    tail = math.fsum(share.tolist())
    if alternative == "two-sided":
        return min(1.0, 2.0 * tail)
    # `tail` is the tail on the side of the observed sum. In the middle the two tails are one number.
    far = tail if observed == opposite else min(1.0, 1.0 - tail + float(share[smaller]))
    lower, upper = (tail, far) if observed <= opposite else (far, tail)
    return lower if alternative == "less" else upper


def exact_p_rank_sum(x: Any, y: Any, alternative: str = "two-sided") -> float:
    """Exact p-value of the Mann-Whitney test, ties included.

    Under the null every allocation of the pooled midranks to the two groups is equally likely.
    The allocations are not listed, they are counted: after each value, count[k, s] is the number
    of ways to give k of the values so far to the smaller group with rank sum s (in doubled
    midranks). Two-sided: twice the smaller tail at the observed sum, at most 1;
    with ties the distribution is not symmetric, so both tails are counted. "greater" is the chance
    of a rank sum of `x` at least as large as the observed one, "less" of one at most as large; a
    small sum in one group is a large sum in the other. The counts are whole numbers
    held in double precision: exact below 2 ** 53 allocations, and correct to about 13 digits
    above. The ranks are taken in sorted order and the tails are added up with correct rounding
    (math.fsum), so the last bit does not depend on the order of the rows or on the machine. It
    does not depend on the order of the two groups either. Of two groups of different sizes the
    smaller is counted, whichever comes first. For two groups of one size the row of counts is its
    own mirror image, to the last bit: an entry and its mirror are each the sum of the same two
    numbers of the step before, taken in the other order. The lower tail of one group is then the
    sum of the same numbers as the upper tail of the other, so it does not matter which is counted."""
    alternative = _named_alternative(alternative)
    x, y = _two_groups_as_ranked(x, y)
    if x.size == 0 or y.size == 0:
        return 1.0
    doubled = _in_common_steps(_doubled_midranks(np.concatenate([x, y])))
    counted_is_x = x.size <= y.size       # the smaller group's ranks are counted
    k = int(min(x.size, y.size))
    observed = int((doubled[:x.size] if counted_is_x else doubled[x.size:]).sum())
    doubled = np.sort(doubled)
    top = int(doubled[doubled.size - k:].sum())                            # no k ranks sum to more
    ways = math.comb(int(doubled.size), k)
    if int(doubled.size) * (k + 1) * (top + 1) > EXACT_COUNT_ADDITIONS_AT_MOST or ways > EXACT_COUNT_WAYS_AT_MOST:
        raise ValueError(TOO_LARGE_TO_COUNT)
    count = np.zeros((k + 1, top + 1))
    count[0, 0] = 1.0
    for rank in doubled.tolist():
        count[1:, rank:] += count[:-1, :top + 1 - rank]
    lower, upper = math.fsum(count[k, :observed + 1].tolist()), math.fsum(count[k, observed:].tolist())
    if alternative == "two-sided":
        return min(1.0, 2.0 * min(lower, upper) / ways)
    less, greater = (lower, upper) if counted_is_x else (upper, lower)
    return min(1.0, (less if alternative == "less" else greater) / ways)


def signed_rank_test(d: Any, alternative: str = "two-sided") -> Tuple[float, float, Dict[str, Any]]:
    """The signed-rank test of the differences `d`: the statistic, the p-value, and how it was
    computed. "greater": the differences tend to lie above zero; "less": below.

    The test is run on the non-zero differences, which is Wilcoxon's own method. Left in, zeros
    change the p-value scipy computes: with 9 zeros and 5 positive differences scipy 1.17.1 returns
    the normal approximation, 0.043, where the exact value is 0.0625. The statistic
    is the smaller of the two rank sums for the two-sided test and the sum of the positive ranks
    for a one-sided one, as in scipy."""
    alternative = _named_alternative(alternative)
    d = _one_column(d, "the differences")
    d = d[d != 0]
    n = int(d.size)
    d = np.sign(d) * _doubled_midranks(np.abs(d))          # the sizes in their rank order: the test reads nothing else
    tied = _tied(np.abs(d))
    # The method is chosen here, by the number of differences alone, and named in the result.
    # scipy's own choice depends on its version when there are ties, and on every version it is
    # the normal approximation from 14 tied differences on.
    if signed_rank_is_exact(n):
        ranks = np.abs(d) / 2.0
        positive, negative = float(ranks[d > 0].sum()), float(ranks[d < 0].sum())
        statistic = min(positive, negative) if alternative == "two-sided" else positive
        p, method = exact_p_signed_rank(d, alternative), "exact, given the ties" if tied else "exact"
    else:
        with warnings.catch_warnings():       # the function can be called from outside execute()
            warnings.simplefilter("ignore")
            r = stats.wilcoxon(d, method="approx", alternative=alternative)
        statistic, p = float(r.statistic), float(r.pvalue)
        method = "normal approximation with the correction for ties" if tied else "normal approximation"
    return statistic, p, {"non_zero_differences": n, "tied_differences": tied, "method": method}


def mann_whitney_test(x: Any, y: Any, alternative: str = "two-sided") -> Tuple[float, float, Dict[str, Any]]:
    """The Mann-Whitney test of `x` against `y`: the statistic U of `x`, the p-value, and how it
    was computed. "greater": the values of `x` tend to be larger than those of `y`; "less": smaller."""
    alternative = _named_alternative(alternative)
    x, y = _two_groups_as_ranked(x, y)
    if x.size == 0 or y.size == 0:
        raise GuardianInputError("each group needs at least one value")
    tied = _tied(np.concatenate([x, y]))
    # The method is chosen here, by the two sizes alone, and named in the result. scipy has no
    # exact method for tied samples and returns the normal approximation at any size: 0.0416 for
    # [1, 1, 2] against [3, 3, 3, 4], where no exact test can go below 0.0571. Without ties its
    # exact method has no largest sample, and its time grows with the square of the larger group.
    with warnings.catch_warnings():           # the function can be called from outside execute()
        warnings.simplefilter("ignore")
        r = stats.mannwhitneyu(x, y, alternative=alternative, method="asymptotic")
    statistic, p = float(r.statistic), float(r.pvalue)
    if mann_whitney_is_exact(int(x.size), int(y.size)):
        p, method = exact_p_rank_sum(x, y, alternative), "exact, given the ties" if tied else "exact"
    else:
        method = "normal approximation with the correction for ties" if tied else "normal approximation"
    return statistic, p, {"tied_values": tied, "method": method}


def _run_wilcoxon(c: CheckContext):
    statistic, p, how = signed_rank_test(signed_differences(c))
    return statistic, p, None, how


def _run_mann_whitney(c: CheckContext):
    statistic, p, how = mann_whitney_test(c.groups[0], c.groups[1])
    return statistic, p, None, how


@lru_cache(maxsize=None)
def _orderings(n: int) -> np.ndarray:
    """Every ordering of 0 .. n - 1, one in each row: n! rows."""
    rows = np.array(list(itertools.permutations(range(n))), dtype=np.int8)
    rows.setflags(write=False)
    return rows


def _twice_the_smaller_tail(scores: np.ndarray, observed: int) -> float:
    """Every ordering is equally likely under the null. Twice the smaller of the two tails at the
    observed score, at most 1. Two whole numbers and one division: the same on every
    machine."""
    at_most, at_least = int((scores <= observed).sum()), int((scores >= observed).sum())
    return min(1.0, 2.0 * min(at_most, at_least) / int(scores.size))


def _tie_sizes(doubled: np.ndarray) -> np.ndarray:
    """How many values hold each rank: 1 for a value that stands alone."""
    return np.unique(doubled, return_counts=True)[1]


def _orderings_that_differ(sizes: np.ndarray) -> Optional[int]:
    """In how many orders can the values of one variable stand so that the data differ: n! divided
    by t! for every group of t equal values. Counted group by group, in the whole numbers of
    Python. None where there are more than e ** 800 of them: twice their inverse is then 0.0 in
    double precision, and a count with hundreds of thousands of digits is not made for it."""
    n = int(sizes.sum())
    groups = [int(t) for t in sizes[sizes > 1]]
    log_count = math.lgamma(n + 1) - sum(math.lgamma(t + 1) for t in groups)
    if log_count > ORDERINGS_NOT_COUNTED_ABOVE_LOG:
        return None
    count, left = 1, n
    for t in groups:
        count *= math.comb(left, t)
        left -= t
    return count * math.factorial(left)


def _smallest_exact_p(x_sizes: np.ndarray, y_sizes: np.ndarray) -> float:
    """No exact two-sided p-value of a rank correlation of these data is smaller, given the ties.
    Among the orderings of one variable against the other, those that only move
    equal values of one variable among themselves give back the data as they are, so the observed
    data have at least one chance in `_orderings_that_differ` under the null, for either variable;
    the two-sided p-value is twice a tail that holds them. Without ties this is 2 / n!. With ten
    pairs of two values each, five and five, it is 2 / 252 = 0.0079, where 2 / 10! is 0.00000055.
    Two whole numbers and one division: the same on every machine."""
    counts = [count for count in (_orderings_that_differ(x_sizes), _orderings_that_differ(y_sizes))
              if count is not None]
    return min(1.0, 2 / min(counts)) if counts else 0.0


def _exact_p_spearman(a: np.ndarray, b: np.ndarray) -> float:
    """Spearman's rho rises and falls with the sum of the products of the two ranks of a row. That
    sum is counted for every ordering of `b` against `a`, in doubled midranks, which are whole
    numbers."""
    a, b = a.astype(np.int32), b.astype(np.int32)
    return _twice_the_smaller_tail(b[_orderings(int(a.size))] @ a, int(a @ b))


def _pairs_in_order(a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """For every pair of rows: the two rows, and which of them has the larger rank in `a` and in
    `b`. Ranks are compared, never the values: the difference of 1.7e308 and -1.7e308 is not a
    number in double precision."""
    i, j = np.triu_indices(int(a.size), 1)
    return i, j, np.sign(a[i] - a[j]).astype(np.int8), np.sign(b[i] - b[j]).astype(np.int8)


def _exact_p_kendall(a: np.ndarray, b: np.ndarray) -> float:
    """Kendall's tau rises and falls with the number of pairs of rows in the same order in both
    variables minus the number in opposite order. That number is counted for every ordering of `b`
    against `a`, in doubled midranks."""
    a, b = a.astype(np.int8), b.astype(np.int8)
    i, j, in_x, in_y = _pairs_in_order(a, b)
    ordered = b[_orderings(int(a.size))]
    scores = (np.sign(ordered[:, i] - ordered[:, j]) * in_x).sum(axis=1, dtype=np.int64)
    return _twice_the_smaller_tail(scores, int((in_y.astype(np.int64) * in_x).sum()))


def _arrangements(counts: Sequence[int]) -> np.ndarray:
    """Every way to give sum(counts) places to kinds of value, counts[k] places to kind k: one row
    for each way, one column for each place, holding the kind. Built kind by kind: among the places
    still free, every choice of the places of the next kind; the last kind keeps what is left."""
    n = int(sum(counts))
    rows = np.full((1, n), len(counts) - 1, dtype=np.int8)
    free = np.arange(n, dtype=np.int64)[None, :]
    for kind, t in enumerate(counts[:-1]):
        m = int(free.shape[1])
        chosen = np.array(list(itertools.combinations(range(m), t)), dtype=np.int64).reshape(-1, t)
        stays = np.ones((chosen.shape[0], m), dtype=bool)
        np.put_along_axis(stays, chosen, False, axis=1)
        left = np.broadcast_to(np.arange(m, dtype=np.int64), stays.shape)[stays].reshape(chosen.shape[0], m - t)
        places = free[:, chosen].reshape(-1, t)
        free = free[:, left].reshape(-1, m - t)
        rows = np.repeat(rows, chosen.shape[0], axis=0)
        np.put_along_axis(rows, places, kind, axis=1)
    return rows


def _in_order_minus_out_of_order(kinds: np.ndarray, n_kinds: int, other: np.ndarray) -> np.ndarray:
    """For every row of `kinds` (the kind of value of one variable at every place, the kinds
    numbered in rising order of value): the number of pairs of places that stand in the same order
    in both variables minus the number that stand in opposite order. A pair that is tied in either
    variable counts for neither. The places are walked in rising order of `other`; each is compared
    with the places of a smaller value of `other`, of which `seen` holds how many are of each kind."""
    order = np.argsort(other, kind="stable")
    kinds, other = kinds[:, order], other[order]
    rows = np.arange(int(kinds.shape[0]))
    seen = np.zeros((rows.size, n_kinds), dtype=np.int64)
    score = np.zeros(rows.size, dtype=np.int64)
    start, n = 0, int(other.size)
    while start < n:
        stop = start + 1
        while stop < n and other[stop] == other[start]:
            stop += 1
        up_to = np.cumsum(seen, axis=1)                    # seen places of this kind or a smaller one
        for place in range(start, stop):
            kind = kinds[:, place]
            smaller = up_to[rows, kind] - seen[rows, kind]
            larger = up_to[:, -1] - up_to[rows, kind]
            score += smaller - larger
        for place in range(start, stop):                   # the places of one value of `other` are tied
            seen[rows, kinds[:, place]] += 1
        start = stop
    return score


def _counted_with_ties(a: np.ndarray, b: np.ndarray, a_sizes: np.ndarray, b_sizes: np.ndarray
                       ) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """For the exact count with tied values: the variable that can stand in fewer
    orders that differ is moved against the other. Returned: every such order of it, by kind of
    value; the ranks of its kinds; its kinds as observed; and the ranks of the other variable. None
    when both variables have more such orders than RANK_CORRELATION_ORDERINGS_AT_MOST."""
    a_count, b_count = _orderings_that_differ(a_sizes), _orderings_that_differ(b_sizes)
    usable = [(count, which) for count, which in ((a_count, 0), (b_count, 1))
              if count is not None and count <= RANK_CORRELATION_ORDERINGS_AT_MOST]
    if not usable:
        return None
    moved, other = (a, b) if min(usable)[1] == 0 else (b, a)
    ranks, observed, counts = np.unique(moved, return_inverse=True, return_counts=True)
    return _arrangements([int(c) for c in counts]), ranks, observed.ravel(), other


def _whole_sum_of_products(u: np.ndarray, v: np.ndarray) -> int:
    """The sum of u[i] * v[i] as a whole number of Python, added up in pieces that no 64-bit whole
    number overflows."""
    largest = max(1, int(np.max(np.abs(u))) * int(np.max(np.abs(v))))
    step = max(1, (2 ** 62) // largest)
    return sum(int(np.dot(u[i:i + step], v[i:i + step])) for i in range(0, int(u.size), step))


def _rho_from_ranks(a: np.ndarray, b: np.ndarray) -> float:
    """Spearman's rho from doubled midranks: Pearson's correlation of the ranks, with
    its three sums in whole numbers. The doubled midranks of n values sum to n (n + 1) whatever the
    ties, so each is centred by subtracting n + 1, and nothing is rounded before the last division.
    The value does not change when the two variables change places, and no value of the data
    enters it: scipy 1.11.3 returned NaN for values near 1.7e308."""
    n = int(a.size)
    u, v = a.astype(np.int64) - (n + 1), b.astype(np.int64) - (n + 1)
    together, in_u, in_v = _whole_sum_of_products(u, v), _whole_sum_of_products(u, u), _whole_sum_of_products(v, v)
    if in_u == 0 or in_v == 0:            # one rank for every row: 0 divided by 0, which is no correlation of -1
        raise GuardianInputError("a variable that takes a single value has no rank correlation")
    if together * together == in_u * in_v:
        return 1.0 if together > 0 else -1.0
    return max(-1.0, min(1.0, together / math.sqrt(in_u * in_v)))


def _p_of_rho_from_t(rho: float, n: int) -> float:
    """The two-sided p-value of Spearman's rho from the t distribution with n - 2 degrees of
    freedom: scipy's formula, from rho alone."""
    if abs(rho) >= 1.0:
        return 0.0
    t = rho * math.sqrt((n - 2) / ((1.0 + rho) * (1.0 - rho)))
    return min(1.0, 2.0 * float(stats.t.sf(abs(t), n - 2)))


def _orderings_out_of_order_at_most(n: int, c: int) -> int:
    """Of the n! orderings of n different values: the number in which at most c pairs stand out of
    order. The j-th value stands out of order with 0, 1, ... or j - 1 of the values before it.
    Counted in the whole numbers of Python, which have no largest value: nothing is rounded."""
    counts = [1] + [0] * c                    # one value, and no pair
    for j in range(2, n + 1):
        at_most, total = [], 0
        for count in counts:
            total += count
            at_most.append(total)
        counts = [at_most[k] - (at_most[k - j] if k >= j else 0) for k in range(c + 1)]
    return sum(counts)


def _exact_p_kendall_without_ties(a: np.ndarray, b: np.ndarray) -> float:
    """Twice the smaller tail of the count of pairs out of order, at most 1, from the ranks. Two
    whole numbers and one division: the same on every machine."""
    _, _, in_x, in_y = _pairs_in_order(a, b)
    pairs = int(in_x.size)
    out_of_order = int((in_x * in_y < 0).sum())
    tail = _orderings_out_of_order_at_most(int(a.size), min(out_of_order, pairs - out_of_order))
    return min(1.0, 2 * tail / math.factorial(int(a.size)))


def _two_variables(x: Any, y: Any) -> Tuple[np.ndarray, np.ndarray]:
    """The two variables of a rank correlation as they are ranked: read by the rules of the gate,
    and with the values that are written alike made equal, each variable by itself. Both tests
    compute on the midranks of these and hand SciPy nothing else."""
    if _labels_differ((x, y)):
        raise GuardianInputError(ROW_LABELS_DIFFER)
    x, y = _one_column(x, "each variable"), _one_column(y, "each variable")
    if x.size != y.size:
        raise GuardianInputError("the two variables must hold one value per row each")
    if x.size < 3:                        # with two rows every correlation is 1 or -1
        raise GuardianInputError("a rank correlation needs at least 3 rows")
    if _flat(x) or _flat(y):              # the router's question, asked with the router's function
        raise GuardianInputError("a variable that takes a single value has no rank correlation")
    x, y = _as_on_paper(x), _as_on_paper(y)
    if bool(np.all(x == x[0])) or bool(np.all(y == y[0])):       # one value as it is ranked, and several as its values are counted
        raise GuardianInputError("a variable that takes a single value as it is ranked has no rank correlation: values that "
                                 "differ only beyond their first 12 significant digits are one value for a rank test")
    return x, y


def spearman_test(x: Any, y: Any) -> Tuple[float, float, Dict[str, Any]]:
    """Spearman's rank correlation of `x` and `y`: rho, the two-sided p-value, and how it was
    computed.

    Up to RANK_CORRELATION_EXACT_UP_TO pairs the p-value is exact, given the ties: every ordering of
    one variable against the other is counted. With tied values it is exact up to
    RANK_CORRELATION_EXACT_WITH_TIES_UP_TO pairs as well, where the orderings that give different
    data number at most RANK_CORRELATION_ORDERINGS_AT_MOST. Everywhere else it comes
    from the t distribution, and is never below the smallest value an exact p-value of these data
    can take. scipy alone returns 0 for a perfect correlation of 8 pairs, where the exact value is
    2 / 8! = 0.00005, and 0.037 for rho = 0.9 with 5 pairs, where it is 10 / 120 = 0.083. rho
    itself is computed here, from the ranks."""
    x, y = _two_variables(x, y)
    n = int(x.size)
    a, b = _doubled_midranks(x), _doubled_midranks(y)
    a_sizes, b_sizes = _tie_sizes(a), _tie_sizes(b)
    tied = int(a_sizes.size) < n or int(b_sizes.size) < n
    rho = _rho_from_ranks(a, b)
    counted = None
    if n <= RANK_CORRELATION_EXACT_UP_TO:
        p, method = _exact_p_spearman(a, b), "exact, given the ties" if tied else "exact"
    else:
        if tied and n <= RANK_CORRELATION_EXACT_WITH_TIES_UP_TO:
            counted = _counted_with_ties(a, b, a_sizes, b_sizes)
        if counted is not None:
            orders, ranks, observed, other = counted
            scores = ranks[orders] @ other
            p, method = _twice_the_smaller_tail(scores, int(ranks[observed] @ other)), "exact, given the ties"
        else:
            p, method = max(_p_of_rho_from_t(rho, n), _smallest_exact_p(a_sizes, b_sizes)), "t approximation"
    return rho, p, {"pairs": n, "tied_values": tied, "method": method}


def kendall_test(x: Any, y: Any) -> Tuple[float, float, Dict[str, Any]]:
    """Kendall's tau-b of `x` and `y`: tau, the two-sided p-value, and how it was computed


    Exact, given the ties, up to RANK_CORRELATION_EXACT_UP_TO pairs; exact without ties up to
    KENDALL_EXACT_WITHOUT_TIES_UP_TO pairs; exact with tied values up to
    RANK_CORRELATION_EXACT_WITH_TIES_UP_TO pairs where the orderings that give different data number
    at most RANK_CORRELATION_ORDERINGS_AT_MOST. Everywhere else it is scipy's normal
    approximation, and never below the smallest value an exact p-value of these data can take. The
    method is chosen here, by the number of pairs and the ties alone, and named in the result:
    scipy's own choice depends on the data and on its version. tau is computed from the ranks, so
    no value is subtracted from another."""
    x, y = _two_variables(x, y)
    n = int(x.size)
    a, b = _doubled_midranks(x), _doubled_midranks(y)
    a_sizes, b_sizes = _tie_sizes(a), _tie_sizes(b)
    tied = int(a_sizes.size) < n or int(b_sizes.size) < n
    # scipy divides by two square roots, one after the other: of the pairs that are not tied in
    # the first variable, then of those not tied in the second. Its tau can therefore change in
    # the last bit when the two variables change places. They are handed over with the variable of
    # fewer tied pairs first, whichever way they came; with as many tied pairs in both, the two
    # square roots are one number.
    tied_pairs = [int((sizes * (sizes - 1)).sum()) for sizes in (a_sizes, b_sizes)]
    first, second = (a, b) if tied_pairs[0] <= tied_pairs[1] else (b, a)
    r = stats.kendalltau(first, second, method="asymptotic")
    tau, p = float(r[0]), float(r[1])
    counted = None
    if n <= RANK_CORRELATION_EXACT_UP_TO:
        p, method = _exact_p_kendall(a, b), "exact, given the ties" if tied else "exact"
    elif not tied and n <= KENDALL_EXACT_WITHOUT_TIES_UP_TO:
        p, method = _exact_p_kendall_without_ties(a, b), "exact"
    else:
        if tied and n <= RANK_CORRELATION_EXACT_WITH_TIES_UP_TO:
            counted = _counted_with_ties(a, b, a_sizes, b_sizes)
        if counted is not None:
            orders, ranks, observed, other = counted
            scores = _in_order_minus_out_of_order(orders, int(ranks.size), other)
            seen = int(_in_order_minus_out_of_order(observed[None, :], int(ranks.size), other)[0])
            p, method = _twice_the_smaller_tail(scores, seen), "exact, given the ties"
        else:
            p = max(p, _smallest_exact_p(a_sizes, b_sizes))
            method = "normal approximation with the correction for ties" if tied else "normal approximation"
    return tau, p, {"pairs": n, "tied_values": tied, "method": method}


def _kruskal_wallis(ranked: Sequence[np.ndarray]) -> Tuple[float, float]:
    """The Kruskal-Wallis statistic H and its p-value, from the groups in rank order.

    H is 12 / (N (N + 1)) times the sum over the groups of R ** 2 / n, minus 3 (N + 1), divided
    by the correction for ties. The two terms are of one size, and where the groups do not differ
    their difference is small. SciPy computes it in double precision: for three groups that each
    hold 32 times one value and 19 times another it returns -8.1e-14, and from 1.16 on it has no
    p-value for a statistic below zero. Here the rank sums are whole numbers and H is one exact
    fraction that is rounded once. It is 0 where the mean ranks are equal and never below, and
    no bit of it depends on the order of the groups."""
    sizes = [int(r.size) for r in ranked]
    n = sum(sizes)
    doubled = np.concatenate(ranked).astype(np.int64)
    sums = [int(r.astype(np.int64).sum()) for r in ranked]                 # twice the rank sum of each group
    between = sum(fractions.Fraction(s * s, 4 * m) for s, m in zip(sums, sizes))
    lost = sum(int(t) ** 3 - int(t) for t in _tie_sizes(doubled))          # nothing for a value that stands alone
    h = (fractions.Fraction(12, n * (n + 1)) * between - 3 * (n + 1)) / (1 - fractions.Fraction(lost, n ** 3 - n))
    statistic = float(h)
    return statistic, float(stats.chi2.sf(statistic, len(sizes) - 1))


def _doubled_midranks_within_rows(table: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """For a table with one row for each unit: twice the midrank of each value within its row, and
    how many values of its row equal it. One sort of the table and no loop over its rows, so
    100,000 units under 5 conditions take 0.03 seconds and not 3."""
    n, k = table.shape
    order = np.argsort(table, axis=1, kind="stable")
    in_order = np.take_along_axis(table, order, axis=1)
    begins = in_order[:, 1:] != in_order[:, :-1]                # a value that is not equal to the one before it
    alone = np.ones((n, 1), dtype=bool)
    place = np.broadcast_to(np.arange(k), (n, k))
    first = np.maximum.accumulate(np.where(np.hstack([alone, begins]), place, 0), axis=1)
    last = np.minimum.accumulate(np.where(np.hstack([begins, alone]), place, k - 1)[:, ::-1], axis=1)[:, ::-1]
    doubled, tied = np.empty((n, k), dtype=np.int64), np.empty((n, k), dtype=np.int64)
    np.put_along_axis(doubled, order, first + last + 2, axis=1)         # places first to last hold ranks first + 1 to last + 1
    np.put_along_axis(tied, order, last - first + 1, axis=1)
    return doubled, tied


def _friedman(table: np.ndarray) -> Tuple[float, float]:
    """The Friedman statistic and its p-value, from a table with one row for each unit and one
    column for each condition. The values are ranked within each unit. As for
    the Kruskal-Wallis test, the rank sums are whole numbers and the statistic is one exact
    fraction that is rounded once: 0 where the conditions have equal rank sums, never below.
    SciPy returns -5.7e-14 for 21 units that hold every rank of 7 conditions equally often, and
    from 1.16 on no p-value with it."""
    n, k = (int(size) for size in table.shape)
    doubled, tied = _doubled_midranks_within_rows(table)
    sums = [int(s) for s in doubled.sum(axis=0)]                          # twice the rank sum of each condition
    lost = int((tied * tied - 1).sum())                # t ** 3 - t for t equal values of a unit: t ** 2 - 1 for each of them
    between = fractions.Fraction(12 * sum(s * s for s in sums), 4 * n * k * (k + 1))
    statistic = float((between - 3 * n * (k + 1)) / (1 - fractions.Fraction(lost, n * k * (k * k - 1))))
    return statistic, float(stats.chi2.sf(statistic, k - 1))


def _run_kruskal_wallis(c: CheckContext):
    statistic, p = _kruskal_wallis(_in_rank_order(*c.groups))
    return statistic, p, None


def _run_friedman(c: CheckContext):
    statistic, p = _friedman(np.column_stack(_on_paper(*c.groups)))
    return statistic, p, None


# ---------------------------------------------------------------------------
# 7. The checks that already exist as validators, under the names the registry uses
# ---------------------------------------------------------------------------
def _graded_like_the_engine(outcome: CheckOutcome, policy: SeverityPolicy) -> CheckOutcome:
    """A critical finding whose p-value is above `borderline_p` is reported as a warning.

    GuardianCore applies this to every violation that carries a p-value
    (ContextualSeverityAdjuster.adjust_for_p_value_magnitude). The normality and variance
    diagnostics above have it built in; a bound validator gets it here, so that the two
    engines grade the same finding the same way.
    """
    if (outcome.status is Status.VIOLATED and outcome.severity == "critical"
            and outcome.p_value is not None and outcome.p_value > policy.borderline_p):
        return replace(outcome, severity="warning")
    return outcome


def _bound(assumption: str, validator: Any, **where) -> Callable[[CheckContext], CheckOutcome]:
    run = bridge_legacy_validator(assumption, validator, **where)
    return lambda ctx: _graded_like_the_engine(run(ctx), ctx.policy)


def _guarded(run: Callable[[CheckContext], CheckOutcome]) -> Callable[[CheckContext], CheckOutcome]:
    """A validator that guards its own input says "not_evaluable" in its result. The bridge reads
    the legacy keys only, so that answer is translated here."""
    return run


# Bound once, at import.
# The check for one value that lies far from the others, the check of linearity and the checks on the
# residuals of a regression are the router's own (above); no validator is bound for them.
DIAGNOSTICS.update({
    "similar_shapes": _bound("similar_shapes", SimilarShapesValidator()),
})
assert set(EXTERNAL_DIAGNOSTICS) == {"similar_shapes"}
assert set(DIAGNOSTICS) == set(EXTERNAL_DIAGNOSTICS) | {
    "homoscedasticity", "residual_normality", "serial_independence",
    "unit_independence", "row_independence", "matching_complete", "outcome_type", "normality_per_group",
    "normality_of_differences", "normality_of_block_residuals", "equal_variance", "rank_resolution_two_sample",
    "rank_resolution_paired", "expected_frequencies", "table_is_2x2", "outliers", "outliers_of_differences",
    "outliers_of_residuals", "linearity", "linearity_of_regression",
}, "every diagnostic of the registry is bound exactly once"


# ---------------------------------------------------------------------------
# 8. A matrix of features: one decision for the whole matrix
# ---------------------------------------------------------------------------
def _columns_of(listed: Any, name: str, n_samples: int) -> List[int]:
    """The columns of one group of a matrix of features: whole numbers, each inside the matrix and
    each once. A mask is not a list of columns: [True, False, True, True] is refused, and so is
    [1, 0, 1, 1], which names column 1 three times."""
    refusal = GuardianInputError(f"{name} must list the columns of its samples as whole numbers from 0 to "
                                 f"{n_samples - 1}, each column once")
    columns = _items(listed)
    if columns is None:
        raise refusal
    for column in columns:
        if isinstance(column, (bool, np.bool_)) or not isinstance(column, numbers.Integral) \
                or not 0 <= column < n_samples:
            raise refusal
    columns = [int(column) for column in columns]
    if len(set(columns)) != len(columns):
        raise refusal
    if len(columns) < 2:
        raise GuardianInputError(f"{name} lists {len(columns)} column(s); a group needs at least 2 samples")
    return columns


def summarise_feature_checks(matrix: Any, group1: Sequence[int], group2: Sequence[int], *,
                             alpha: float = 0.05, unit_ids: Optional[Sequence[Hashable]] = None,
                             declared_independent: bool = False, outcome_type: Optional[str] = None,
                             policy: SeverityPolicy = DEFAULT_POLICY) -> Dict[str, Any]:
    """One decision for a features x samples matrix with two groups of samples.

    No test is chosen feature by feature. The design and the outcome type are
    assessed once, the same severity policy grades every feature for REPORTING,
    and one procedure (or none) is named for all features.

    The matrix passes the gate of a single test. It is read as numbers by the same
    rules; `group1` and `group2` list columns as whole numbers, each column once and in one group;
    `unit_ids` gives one identifier per column of the matrix; alpha, the declarations and the
    identifiers of the samples compared are checked by make_context itself.

    A feature is graded on its own usable values, as a single test of that feature is: with
    missing values its smallest group is smaller, and the large-sample rule of the policy looks at
    that size, not at the number of columns. A feature that a single test would refuse is not
    graded and is not to be tested: it is listed under "not_tested", by the reason.

    The outcome type is one declaration for the whole matrix. When nobody made it,
    "outcome_type_note" says what a single test says, once for the matrix: that the outcome is
    treated as continuous, and a hint when every tested feature takes two values only or, failing
    that, when every tested value is a non-negative whole number. A feature is
    judged on its own usable values here too. The note is None when the type was declared. The
    features that are not tested and the columns that are not compared take no part in it.
    """
    values = _as_numbers(matrix)
    if values.ndim != 2:
        raise GuardianInputError(MATRIX_NOT_A_TABLE)
    n_features, n_samples = values.shape
    if n_features == 0 or n_samples == 0:   # a table of numbers, and nothing in it
        raise GuardianInputError(MATRIX_WITHOUT_FEATURES if n_features == 0 else MATRIX_WITHOUT_SAMPLES)
    first, second = _columns_of(group1, "group1", n_samples), _columns_of(group2, "group2", n_samples)
    in_both = sorted(set(first) & set(second))
    if in_both:
        raise GuardianInputError(f"column {in_both[0]} is listed in both groups; a sample belongs to one group")
    ids = None
    if unit_ids is not None:
        per_column = _items(unit_ids)
        if per_column is None or len(per_column) != n_samples:
            raise GuardianInputError("unit_ids must give one identifier per column of the matrix")
        ids = [[per_column[column] for column in first], [per_column[column] for column in second]]
    # The design is assessed once, through the gate of a single test: alpha, the declarations and
    # the identifiers of the samples compared. The numbers given to it stand for the samples. No
    # check of the design reads them, and they are neither whole numbers nor two values only, so
    # that no hint about counts or a binary outcome can come from them. That hint is taken further
    # down, from the values that are tested.
    ctx = make_context([np.arange(len(first)) + 0.5, np.arange(len(second)) + len(first) + 0.5], alpha=alpha,
                       unit_ids=ids, declared_independent=declared_independent, outcome_type=outcome_type,
                       policy=policy)
    outcome_type = ctx.outcome_type          # as the gate read it: a text of Python, or None
    x1, x2 = values[:, first], values[:, second]
    if np.isinf(x1).any() or np.isinf(x2).any():
        raise GuardianInputError(INFINITE_VALUES)
    # Feature by feature, what make_context does for a single test: fewer than 2 usable values in a
    # group, values beyond double precision, or no variation in either group, and the feature is
    # not tested. Otherwise its normality is graded by the function that grades a single test.
    labels = ("group 1", "group 2")
    tally = {"critical": 0, "not_evaluable": 0, "warning": 0, "minor": 0, "none": 0}
    too_few: List[int] = []
    beyond: List[int] = []
    flat: List[int] = []
    tested: List[int] = []
    two_valued = outcome_type is None   # for as long as every tested feature takes two values only
    by_chance = 0.0
    per_test = min(ctx.alpha / policy.normality_critical_divisor, policy.borderline_p)
    present1, present2 = ~np.isnan(x1), ~np.isnan(x2)
    complete = present1.all(axis=1) & present2.all(axis=1)
    with_missing = int((~complete).sum())
    for i in range(n_features):
        usable = (x1[i], x2[i]) if complete[i] else (x1[i][present1[i]], x2[i][present2[i]])
        if min(usable[0].size, usable[1].size) < 2:
            too_few.append(i)
            continue
        largest = _size_of(*usable)
        if largest > MAGNITUDE_LIMITS[1] or 0.0 < largest < MAGNITUDE_LIMITS[0]:
            beyond.append(i)
            continue
        if _flat(usable[0]) and _flat(usable[1]):
            flat.append(i)
            continue
        tested.append(i)
        two_valued = two_valued and _two_values_only(np.concatenate(usable))
        graded = _normality_outcome("normality", usable, labels, ctx)
        tally[graded.severity if graded.status is Status.VIOLATED else
              "not_evaluable" if graded.status is Status.NOT_EVALUABLE else "none"] += 1
        if graded.details["n_min"] < policy.clt_min_n:
            assessed = sum(1 for sample in graded.details["per_sample"].values() if sample["status"] == "assessed")
            by_chance += 1.0 - (1.0 - per_test) ** assessed
    if not tested:
        raise GuardianInputError(NO_FEATURE_TO_TEST)
    # An outcome type nobody declared: the sentence of a single test, said once for the matrix. A
    # missing value is not a value, and the features that are not tested and the columns that are
    # not compared take no part.
    note = None
    if outcome_type is None:
        pooled = np.concatenate([x1[tested].ravel(), x2[tested].ravel()])
        note = _undeclared_outcome_note(two_valued, _looks_like_counts(pooled[~np.isnan(pooled)]),
                                        "Every tested feature takes")
    spec = REGISTRY["welch_t"]
    by_name = {a.name: a for a in spec.assumptions}
    design, outcome = diag_unit_independence(ctx), diag_outcome_type(ctx)
    stops = [o for a, o in ((by_name["unit_independence"], design), (by_name["outcome_type"], outcome))
             if _action(a, o, policy) == "stop"]
    request_instead = None
    if stops:
        # Nothing is tested. The test that fits the declared design is named, not run.
        procedure = None
        request_instead, how, _ = _named_counterpart(spec, stops[0], ctx, REGISTRY)
        said = "" if request_instead is None else " " + how.format(
            label=_in_sentence(REGISTRY[request_instead].label))
        reason = f"{stops[0].message}{said} {stops[0].recommendation}".strip()
    else:
        procedure, reason = "welch_t", "Welch's t-test for every feature. No feature is switched to another test."
    return {
        "n_features": n_features, "n_group1": len(first), "n_group2": len(second),
        "normality": tally,
        "expected_critical_by_chance": round(by_chance, 1),
        "features_with_missing_values": with_missing,
        "not_tested": {"too_few_values": too_few, "beyond_double_precision": beyond, "no_variation": flat},
        "independence": design.status.value, "independence_basis": design.details.get("basis"),
        "outcome_type": outcome_type, "outcome_type_note": note,
        "design": {k: v for k, v in design.details.items() if k not in ("redirect", "basis", "conflict")},
        "procedure_for_all_features": procedure, "request_instead": request_instead,
        "reason": reason,
        "ruleset": ruleset_hash(REGISTRY, policy),
    }
