"""
What the field "precision" of an answer says.

The field stands in the answers of the categorical, the non-parametric, the power and the
descriptive routes. Its value says how the numbers of that answer were computed. Three texts
cover most routes; a route that fits none of them has a text of its own below.
"""

# Every number that the route computes is computed with 50 digits (the decimal module or mpmath).
FIFTY_DIGITS = "50 decimal places"

# The statistic is summed in decimal arithmetic; its p-value is read from SciPy's distribution.
STATISTIC_DECIMAL_P_DOUBLE = "statistic in decimal arithmetic of 50 digits; p-value in double precision"

# Nothing is computed in decimal arithmetic; a number that is given as text was a double first.
DOUBLE = "double precision"

# The Mann-Whitney and the Wilcoxon signed-rank test: Guardian's router computes U or W and p.
RANK_TEST_OF_THE_ROUTER = (
    "statistic and p-value in double precision; z-score in decimal arithmetic of 50 digits"
)

# Spearman's and Kendall's correlation: Guardian's router computes the coefficient and its p-value.
RANK_CORRELATION = (
    "coefficient and p-value in double precision; interval in decimal arithmetic of 50 digits from them"
)

# The binomial test: the probabilities are summed in decimal arithmetic; the interval is Wald's.
BINOMIAL = (
    "p-value in decimal arithmetic of 50 digits; "
    "the normal quantile of the confidence interval in double precision"
)

# Effect sizes of a contingency table.
EFFECT_SIZES_OF_A_TABLE = (
    "estimates in decimal arithmetic of 50 digits; "
    "the normal quantile of their intervals in double precision"
)

# Power curves, the sensitivity analysis and the allocation: computed by mpmath, answered as doubles.
FIFTY_DIGITS_GIVEN_AS_DOUBLES = "computed with 50 digits; given in double precision"

# Descriptive statistics: mpmath, but for one number.
DESCRIPTIVE = "50 decimal places; the median absolute deviation in double precision"

# What the power routes are, as a whole.
POWER_ROUTES = (
    "50 decimal places for the power, the sample size and the effect size of the t-test, the ANOVA, "
    "the correlation and the chi-square test; double precision for the minimum detectable effect "
    "and for the rank tests"
)

THE_THREE = (FIFTY_DIGITS, STATISTIC_DECIMAL_P_DOUBLE, DOUBLE)
