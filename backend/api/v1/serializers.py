"""
Serializers for High-Precision Statistical API
"""

from rest_framework import serializers
import numpy as np

from core.hp_nonparametric_comprehensive import (
    canonical_alternative,
    canonical_ordered_alternative,
)


def empty_entries(raw):
    """1-based positions of the empty entries inside a column sent as comma-separated text.

    The fields below skip an empty entry ("5.1,,4.9" is read as two values). For separate samples that
    is harmless. Where the position of a value says which unit it belongs to (a paired test, a
    repeated-measures ANOVA, an ANCOVA with its covariates), skipping it moves every later value one
    position up, and values of different units are then paired without a word. Those requests are
    refused instead. Empty entries after the last value (a trailing separator) do not count.
    """
    if not isinstance(raw, str):
        return []
    tokens = [t.strip() for t in raw.split(",")]
    while tokens and not tokens[-1]:
        tokens.pop()
    return [i + 1 for i, t in enumerate(tokens) if not t]


def _columns_of(raw):
    """The columns of a request's "groups" or "covariates" as sent: [(label, text or None), ...]."""
    if not isinstance(raw, list):
        return []
    return [(str(item.get("name") or i + 1), item.get("data") if isinstance(item.get("data"), str) else None)
            for i, item in enumerate(raw) if isinstance(item, dict)]


class FlexibleDataField(serializers.Field):
    """Field that accepts both string (comma-separated) and list formats"""

    def to_internal_value(self, data):
        """Convert input to list of floats"""
        # Handle string input (comma-separated values)
        if isinstance(data, str):
            try:
                # Split by comma and convert to floats
                values = [float(x.strip()) for x in data.split(",") if x.strip()]
            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Invalid numeric data: {str(e)}")

        # Handle list input
        elif isinstance(data, list):
            try:
                values = [float(x) for x in data]
            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Invalid numeric data: {str(e)}")

        else:
            raise serializers.ValidationError("Data must be a comma-separated string or a list of numbers")

        # Validate minimum length
        if len(values) < 2:
            raise serializers.ValidationError("Need at least 2 data points")

        # Check for NaN or Inf
        if any(np.isnan(x) or np.isinf(x) for x in values):
            raise serializers.ValidationError("Data contains NaN or Inf values")

        return values

    def to_representation(self, value):
        """Convert list to output format"""
        return value


class DataArrayValidator:
    """Validate numerical arrays for statistical calculations"""

    def __call__(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Data must be a list")

        if len(value) < 2:
            raise serializers.ValidationError("Need at least 2 data points")

        if len(value) > 1000000:
            raise serializers.ValidationError("Data size exceeds maximum (1M points)")

        # Check all values are numeric
        try:
            numeric_values = [float(x) for x in value]
        except (ValueError, TypeError):
            raise serializers.ValidationError("All values must be numeric")

        # Check for NaN or Inf
        if any(np.isnan(x) or np.isinf(x) for x in numeric_values):
            raise serializers.ValidationError("Data contains NaN or Inf values")

        return numeric_values


class TTestRequestSerializer(serializers.Serializer):
    """Serializer for t-test requests with flexible parameter support"""

    # Extended test types for backward compatibility
    TEST_TYPES = ["one_sample", "two_sample", "paired"]
    TEST_TYPE_ALIASES = {
        "one-sample": "one_sample",
        "two-sample": "two_sample",
        "independent": "two_sample",
        "paired-sample": "paired",
        "dependent": "paired",
    }

    # Canonical is scipy's "two-sided" (hyphen) -- scipy/statsmodels are the ultimate
    # consumers and core/ speaks that spelling throughout. Canonicalizing to "two_sided"
    # here (and in the parameter adapter) actively corrupted a valid value and produced
    # HTTP 500s downstream. Accept every spelling; emit scipy's.
    ALTERNATIVES = ["two-sided", "less", "greater"]
    ALTERNATIVE_ALIASES = {
        "two_sided": "two-sided",
        "two.sided": "two-sided",
        "twosided": "two-sided",
        "2-sided": "two-sided",
        "both": "two-sided",
        "not_equal": "two-sided",
        "ne": "two-sided",
    }

    test_type = serializers.CharField()  # Changed from ChoiceField for flexibility
    data1 = FlexibleDataField()
    data2 = FlexibleDataField(required=False)

    # Additional parameters with multiple name support
    alternative = serializers.CharField(default="two-sided", required=False)
    confidence_level = serializers.CharField(default="95", required=False)
    hypothesized_mean = serializers.CharField(required=False)
    mu = serializers.CharField(required=False)  # Alias for hypothesized_mean
    alpha = serializers.FloatField(required=False, default=0.05)  # Alternative to confidence_level

    # Top-level aliases for parameters["equal_var"]. The view reads the nested
    # key, but every frontend caller sends the flag flat, and DRF drops fields
    # that are not declared -- so an undeclared flag meant the request silently
    # ran Student's pooled t-test while the UI announced Welch's.
    #
    # allow_null keeps an explicit `null` as lenient as it was before this field
    # existed (treated as "not supplied"). A *malformed* value still 400s rather
    # than being ignored: silently discarding this flag is the bug being fixed.
    equal_variance = serializers.BooleanField(required=False, allow_null=True)
    equal_var = serializers.BooleanField(required=False, allow_null=True)

    parameters = serializers.DictField(required=False, default=dict)
    options = serializers.DictField(required=False, default=dict)

    def validate(self, data):
        """Cross-field validation with parameter normalization"""

        # Normalize test_type using aliases
        test_type = data["test_type"].lower()
        if test_type in self.TEST_TYPE_ALIASES:
            data["test_type"] = self.TEST_TYPE_ALIASES[test_type]
        elif test_type not in self.TEST_TYPES:
            raise serializers.ValidationError(
                f"Invalid test_type. Must be one of: {', '.join(self.TEST_TYPES + list(self.TEST_TYPE_ALIASES.keys()))}"
            )
        else:
            data["test_type"] = test_type

        # Normalize alternative.
        #
        # An UNRECOGNIZED value used to be silently replaced with "two-sided". A typo --
        # "greatr", or "greater " with a trailing space -- therefore ran a two-tailed test on
        # a caller who had explicitly asked for a one-tailed one, reported it as the test they
        # asked for, and gave a p-value that is off by a factor of two or points at the wrong
        # tail entirely. Guessing is worse than refusing: refuse.
        if "alternative" in data and data["alternative"] is not None:
            alt = str(data["alternative"]).strip().lower()
            if alt in self.ALTERNATIVE_ALIASES:
                data["alternative"] = self.ALTERNATIVE_ALIASES[alt]
            elif alt in self.ALTERNATIVES:
                data["alternative"] = alt
            else:
                raise serializers.ValidationError(
                    {
                        "alternative": (
                            f"Unrecognized alternative {data['alternative']!r}. "
                            f"Use one of: {', '.join(sorted(self.ALTERNATIVES))}."
                        )
                    }
                )

        # Handle mu/hypothesized_mean aliases
        if "mu" in data and "hypothesized_mean" not in data:
            data["hypothesized_mean"] = data.pop("mu")
        elif "mu" in data and "hypothesized_mean" in data:
            # If both provided, mu takes precedence
            data.pop("mu")

        # Handle alpha/confidence_level conversion
        if "alpha" in data and "confidence_level" not in data:
            # Convert alpha to confidence level
            alpha = float(data["alpha"])
            data["confidence_level"] = str((1 - alpha) * 100)

        # Merge parameters from different sources
        params = data.get("parameters", {})
        if "mu" in params:
            if "hypothesized_mean" not in data:
                data["hypothesized_mean"] = str(params["mu"])

        # Fold the top-level equal_variance / equal_var aliases into parameters,
        # which is where the view reads them. An explicit parameters["equal_var"]
        # wins, so a caller that already sends the documented shape is unaffected.
        if "equal_var" not in params:
            for alias in ("equal_var", "equal_variance"):
                if data.get(alias) is not None:
                    params["equal_var"] = bool(data[alias])
                    break
        data["parameters"] = params
        data.pop("equal_variance", None)
        data.pop("equal_var", None)

        # Get normalized test type for validation
        test_type = data["test_type"]

        # Validate data2 requirement based on test type
        if test_type in ["two_sample", "paired"] and "data2" not in data:
            raise serializers.ValidationError(f"{test_type} test requires data2")

        # For paired test, ensure equal lengths
        if test_type == "paired" and "data2" in data:
            for name in ("data1", "data2"):
                gaps = empty_entries(getattr(self, "initial_data", {}).get(name))
                if gaps:
                    raise serializers.ValidationError(
                        f"{name} has an empty entry at position {gaps[0]}. In a paired test, position i of data1 and "
                        "position i of data2 are one pair, so an empty entry cannot be skipped. Remove that pair "
                        "from both columns."
                    )
            if len(data["data1"]) != len(data["data2"]):
                raise serializers.ValidationError("Paired test requires data1 and data2 to have equal length")

        # Validate hypothesized mean for one-sample test
        if test_type == "one_sample":
            if "hypothesized_mean" in data:
                try:
                    float(data["hypothesized_mean"])
                except (ValueError, TypeError):
                    raise serializers.ValidationError("Hypothesized mean must be numeric")
            elif "mu" in params:
                try:
                    data["hypothesized_mean"] = str(float(params["mu"]))
                except (ValueError, TypeError):
                    raise serializers.ValidationError("Parameter 'mu' must be numeric")

        return data


class TTestResponseSerializer(serializers.Serializer):
    """Serializer for t-test responses"""

    test_type = serializers.CharField()
    high_precision_result = serializers.DictField()
    standard_precision_result = serializers.DictField(required=False)
    assumptions = serializers.DictField(required=False)
    validation = serializers.DictField(required=False)
    comparison = serializers.DictField(required=False)
    recommendations = serializers.ListField(child=serializers.CharField(), required=False)
    metadata = serializers.DictField()


class ComparisonRequestSerializer(serializers.Serializer):
    """Serializer for comparison requests"""

    SUPPORTED_TESTS = ["t_test", "anova", "correlation", "chi_square", "linear_regression", "mann_whitney", "wilcoxon"]

    test_name = serializers.ChoiceField(choices=SUPPORTED_TESTS)
    data = serializers.DictField()  # Flexible structure for different tests
    parameters = serializers.DictField(required=False, default=dict)


class DataImportSerializer(serializers.Serializer):
    """Serializer for data import"""

    file = serializers.FileField()
    format = serializers.CharField(required=False)
    options = serializers.DictField(required=False, default=dict)

    def validate_file(self, value):
        """Validate uploaded file"""
        # Check file size (max 100MB)
        if value.size > 100 * 1024 * 1024:
            raise serializers.ValidationError("File size exceeds maximum (100MB)")

        # Check file extension
        allowed_extensions = [".csv", ".xlsx", ".xls", ".json", ".tsv"]
        file_name = value.name.lower()

        if not any(file_name.endswith(ext) for ext in allowed_extensions):
            raise serializers.ValidationError(f"Unsupported file format. Allowed: {', '.join(allowed_extensions)}")

        return value


class FlexibleGroupsField(serializers.Field):
    """Field that accepts various formats for group data"""

    def to_internal_value(self, data):
        """Convert input to list of lists of floats"""
        groups = []

        # Handle list of lists of numbers
        if isinstance(data, list) and all(isinstance(g, list) for g in data):
            try:
                for group in data:
                    if isinstance(group, list):
                        group_data = [float(x) for x in group]
                        groups.append(group_data)
            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Invalid numeric data in groups: {str(e)}")

        # Handle list of dictionaries with 'name' and 'data' fields
        elif isinstance(data, list) and all(isinstance(g, dict) for g in data):
            try:
                for group in data:
                    if "data" in group:
                        group_data = group["data"]
                        if isinstance(group_data, str):
                            # Parse comma-separated string
                            values = [float(x.strip()) for x in group_data.split(",") if x.strip()]
                        elif isinstance(group_data, list):
                            values = [float(x) for x in group_data]
                        else:
                            raise serializers.ValidationError("Group data must be a string or list")
                        groups.append(values)
                    else:
                        raise serializers.ValidationError("Each group must have a 'data' field")
            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Invalid group data: {str(e)}")

        else:
            raise serializers.ValidationError(
                "Groups must be a list of lists or a list of dictionaries with 'data' fields"
            )

        # Validate minimum groups
        if len(groups) < 2:
            raise serializers.ValidationError("ANOVA requires at least 2 groups")

        # Validate each group has at least 2 data points
        for i, group in enumerate(groups):
            if len(group) < 2:
                raise serializers.ValidationError(f"Group {i+1} needs at least 2 data points")

        return groups

    def to_representation(self, value):
        return value


class FlexibleCovariatesField(serializers.Field):
    """Field that accepts various formats for covariate data without group validation"""

    def to_internal_value(self, data):
        """Convert input to list of lists of floats for covariates"""
        covariates = []

        # Handle list of lists of numbers
        if isinstance(data, list) and all(isinstance(c, list) for c in data):
            try:
                for covariate in data:
                    if isinstance(covariate, list):
                        cov_data = [float(x) for x in covariate]
                        covariates.append(cov_data)
            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Invalid numeric data in covariates: {str(e)}")

        # Handle list of dictionaries with 'name' and 'data' fields
        elif isinstance(data, list) and all(isinstance(c, dict) for c in data):
            try:
                for covariate in data:
                    if "data" in covariate:
                        cov_data = covariate["data"]
                        if isinstance(cov_data, str):
                            # Parse comma-separated string
                            values = [float(x.strip()) for x in cov_data.split(",") if x.strip()]
                        elif isinstance(cov_data, list):
                            values = [float(x) for x in cov_data]
                        else:
                            raise serializers.ValidationError("Covariate data must be a string or list")
                        covariates.append(values)
                    else:
                        raise serializers.ValidationError("Each covariate must have a 'data' field")
            except (ValueError, TypeError) as e:
                raise serializers.ValidationError(f"Invalid covariate data: {str(e)}")

        else:
            raise serializers.ValidationError(
                "Covariates must be a list of lists or a list of dictionaries with 'data' fields"
            )

        # No minimum covariates requirement - can have 1 or more covariates
        # No minimum data points requirement per covariate

        return covariates

    def to_representation(self, value):
        """Convert internal value to representation"""
        return value


class ANOVARequestSerializer(serializers.Serializer):
    """Serializer for comprehensive ANOVA requests with flexible parameters"""

    # "one_way" is a one-way design, computed as Welch's ANOVA. The two names of the Guardian registry
    # ask for one test each: "welch_anova", and "one_way_anova" for the classical F test.
    ANOVA_TYPES = ["one_way", "welch_anova", "one_way_anova", "two_way", "repeated_measures", "manova"]
    ANOVA_TYPE_ALIASES = {
        "one-way": "one_way",
        "oneway": "one_way",
        "1way": "one_way",
        "two-way": "two_way",
        "twoway": "two_way",
        "2way": "two_way",
        "repeated": "repeated_measures",
        "rm": "repeated_measures",
        "repeated-measures": "repeated_measures",
    }

    # The four the calculator computes. "dunnett", "sidak", "holm" and "lsd" were accepted here and
    # then ended the whole request with status 422.
    POST_HOC_TESTS = ["tukey", "bonferroni", "scheffe", "games_howell"]
    CORRECTIONS = ["bonferroni", "holm", "fdr_bh", "fdr_by", "sidak", "none"]

    anova_type = serializers.CharField(default="one_way")  # Changed for flexibility
    groups = FlexibleGroupsField(required=False)  # Make optional for 'data' parameter
    data = FlexibleGroupsField(required=False)  # Alternative parameter name

    # For two-way ANOVA
    factor1_levels = serializers.ListField(child=serializers.CharField(), required=False)
    factor2_levels = serializers.ListField(child=serializers.CharField(), required=False)

    # For MANOVA
    dependent_variables = serializers.ListField(
        child=serializers.ListField(child=serializers.FloatField()), required=False
    )

    # Post-hoc tests
    post_hoc = serializers.CharField(required=False, allow_null=True)

    # Multiple comparison correction
    correction = serializers.ChoiceField(choices=CORRECTIONS, default="none", required=False)

    # Additional parameters
    parameters = serializers.DictField(required=False, default=dict)
    options = serializers.DictField(required=False, default=dict)

    def validate(self, data):
        """Comprehensive validation for ANOVA requests with parameter normalization"""

        # Normalize anova_type using aliases
        anova_type = data.get("anova_type", "one_way").lower()
        if anova_type in self.ANOVA_TYPE_ALIASES:
            data["anova_type"] = self.ANOVA_TYPE_ALIASES[anova_type]
        elif anova_type not in self.ANOVA_TYPES:
            # A type this route does not know is refused. It used to be answered with a one-way ANOVA
            # of independent groups, under whatever name the request had used.
            raise serializers.ValidationError({
                "anova_type": f"{data.get('anova_type')!r} is not a type of ANOVA this route computes. It computes: "
                              + ", ".join(self.ANOVA_TYPES) + "."
            })
        else:
            data["anova_type"] = anova_type

        # Handle 'data' vs 'groups' parameter aliases
        if "data" in data and "groups" not in data:
            data["groups"] = data.pop("data")
        elif "data" in data and "groups" in data:
            # If both provided, 'data' takes precedence
            data["groups"] = data.pop("data")
        elif "groups" not in data:
            raise serializers.ValidationError("Either 'groups' or 'data' parameter is required")

        # Handle 'repeated' parameter for repeated measures
        if "repeated" in data and data.get("repeated"):
            data["anova_type"] = "repeated_measures"

        # Handle 'factors' parameter for two-way ANOVA
        if "factors" in data and not data.get("factor1_levels"):
            factors = data.get("factors", {})
            if isinstance(factors, dict):
                factor_names = list(factors.keys())
                if len(factor_names) >= 2:
                    data["factor1_levels"] = factors.get(factor_names[0], [])
                    data["factor2_levels"] = factors.get(factor_names[1], [])
                    data["anova_type"] = "two_way"

        # Get normalized values
        anova_type = data["anova_type"]
        groups = data["groups"]

        if anova_type == "repeated_measures":
            sent = getattr(self, "initial_data", {})
            for label, text in _columns_of(sent.get("data") if "data" in sent else sent.get("groups")):
                gaps = empty_entries(text)
                if gaps:
                    raise serializers.ValidationError(
                        f"Condition {label} has an empty entry at position {gaps[0]}. In a repeated-measures ANOVA, "
                        "position i of every condition is the same subject, so an empty entry cannot be skipped. "
                        "Remove that subject from every condition."
                    )

        # Validate groups data
        for i, group in enumerate(groups):
            if len(group) < 2:
                raise serializers.ValidationError(f"Group {i+1} has insufficient data (minimum 2 required)")
            # Check for NaN/Inf
            if any(np.isnan(x) or np.isinf(x) for x in group):
                raise serializers.ValidationError(f"Group {i+1} contains NaN or Inf values")

        # Two-way ANOVA validation
        if anova_type == "two_way":
            if "factor1_levels" not in data or "factor2_levels" not in data:
                raise serializers.ValidationError("Two-way ANOVA requires factor1_levels and factor2_levels")
            expected_groups = len(data["factor1_levels"]) * len(data["factor2_levels"])
            if len(groups) != expected_groups:
                raise serializers.ValidationError(f"Two-way ANOVA expects {expected_groups} groups")

        # MANOVA validation
        if anova_type == "manova":
            if "dependent_variables" not in data:
                raise serializers.ValidationError("MANOVA requires dependent_variables")
            # Check all dependent variables have same length as groups
            for dv in data["dependent_variables"]:
                if len(dv) != sum(len(g) for g in groups):
                    raise serializers.ValidationError("Dependent variables must match total observations")

        # Post-hoc test validation
        if data.get("post_hoc") is not None and data["post_hoc"] not in self.POST_HOC_TESTS:
            raise serializers.ValidationError({
                "post_hoc": f"{data['post_hoc']!r} is not a post-hoc test this route computes. It computes: "
                            + ", ".join(self.POST_HOC_TESTS) + "."
            })
        if data.get("post_hoc") and len(groups) < 3:
            raise serializers.ValidationError("Post-hoc tests require at least 3 groups")

        return data


class CorrelationRequestSerializer(serializers.Serializer):
    """Serializer for correlation requests"""

    CORRELATION_METHODS = ["pearson", "spearman", "kendall"]

    x = serializers.ListField(child=serializers.FloatField(), min_length=3, validators=[DataArrayValidator()])
    y = serializers.ListField(child=serializers.FloatField(), min_length=3, validators=[DataArrayValidator()])
    method = serializers.ChoiceField(choices=CORRELATION_METHODS, default="pearson")

    # Top-level alias for parameters["confidence_level"]. The view reads the nested key, but
    # the frontend sends the flag flat -- and DRF silently drops fields that are not declared,
    # so the request quietly fell back to the 0.95 default while the UI relabelled the result
    # "99% Confidence Interval". A wrong interval under a confident heading, which is worse
    # than no interval. (Exactly the failure mode of the dropped `equal_variance` flag on the
    # t-test; same fix.)
    confidence_level = serializers.FloatField(required=False, min_value=0.5, max_value=0.9999)

    parameters = serializers.DictField(required=False, default=dict)
    options = serializers.DictField(required=False, default=dict)

    def validate(self, data):
        """Ensure x and y have same length"""
        if len(data["x"]) != len(data["y"]):
            raise serializers.ValidationError("x and y must have the same length")

        # Fold the flat alias into the nested parameters the view actually reads. An
        # explicitly nested value wins, so a caller using the documented form is unaffected.
        if "confidence_level" in data:
            parameters = dict(data.get("parameters") or {})
            parameters.setdefault("confidence_level", data["confidence_level"])
            data["parameters"] = parameters
        return data


class RegressionRequestSerializer(serializers.Serializer):
    """Serializer for regression requests"""

    # robust / quantile / stepwise were implemented in HighPrecisionRegression AND branched
    # on in regression_views, but were missing from this ChoiceField -- so those branches
    # were unreachable and the frontend's "Robust Regression" option quietly fitted an
    # ordinary least-squares line and labelled it robust.
    REGRESSION_TYPES = [
        "simple_linear",
        "multiple_linear",
        "polynomial",
        "logistic",
        "ridge",
        "lasso",
        "robust",
        "quantile",
        "stepwise",
    ]

    # Types that inherently take a single predictor: X must be a flat list.
    ONE_DIMENSIONAL_TYPES = ["simple_linear", "polynomial"]
    # Everything else accepts either one predictor (flat list) or several (list of rows).

    type = serializers.ChoiceField(choices=REGRESSION_TYPES)
    X = serializers.ListField()  # Can be 1D or 2D
    y = serializers.ListField(child=serializers.FloatField(), validators=[DataArrayValidator()])
    parameters = serializers.DictField(required=False, default=dict)
    options = serializers.DictField(required=False, default=dict)

    def validate(self, data):
        """Validate regression data"""
        X = data["X"]
        y = data["y"]
        label = data["type"].replace("_", " ").title()

        if not X:
            raise serializers.ValidationError("X must not be empty")

        is_2d = all(isinstance(row, list) for row in X)
        is_1d = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in X)

        if data["type"] in self.ONE_DIMENSIONAL_TYPES:
            if not is_1d:
                raise serializers.ValidationError(f"{label} regression requires a 1D array for X")
        elif data["type"] == "multiple_linear":
            if not is_2d:
                raise serializers.ValidationError(f"{label} regression requires a 2D array for X")
        elif not (is_1d or is_2d):
            # ridge / lasso / logistic / robust / quantile / stepwise: one predictor or many.
            raise serializers.ValidationError(
                f"{label} regression requires X to be a list of numbers (one predictor) "
                "or a list of rows (several predictors)"
            )

        if len(X) != len(y):
            raise serializers.ValidationError("X and y must have the same number of observations")

        if is_2d:
            widths = {len(row) for row in X}
            if len(widths) > 1:
                raise serializers.ValidationError("Every row of X must have the same number of predictors")

        return data


class ValidationMetricsSerializer(serializers.Serializer):
    """Serializer for validation metrics"""

    overall_accuracy = serializers.CharField()
    decimal_precision = serializers.IntegerField()
    tests_validated = serializers.IntegerField()
    tests_passed = serializers.IntegerField()
    last_validation = serializers.DateTimeField()
    comparison = serializers.DictField()


class HighPrecisionNumberField(serializers.Field):
    """
    Custom field for high-precision numbers.
    Stores as string to preserve precision.
    """

    def to_representation(self, value):
        """Convert to string for JSON"""
        return str(value)

    def to_internal_value(self, data):
        """Convert from string to Decimal"""
        from decimal import Decimal, InvalidOperation

        try:
            return Decimal(str(data))
        except (InvalidOperation, ValueError, TypeError):
            raise serializers.ValidationError("Invalid numeric value")


class CategoricalRequestSerializer(serializers.Serializer):
    """Serializer for categorical/contingency test requests"""

    TEST_TYPES = [
        "chi_square_independence",
        "chi_square_goodness",
        "fishers_exact",
        "mcnemar",
        "cochran_q",
        "g_test",
        "binomial",
        "multinomial",
        "cochran_armitage",
    ]

    test_type = serializers.ChoiceField(choices=TEST_TYPES)
    contingency_table = serializers.ListField(
        child=serializers.ListField(child=serializers.IntegerField(min_value=0)), required=False
    )
    data = serializers.DictField(required=False)  # For raw categorical data
    expected_frequencies = serializers.ListField(child=serializers.FloatField(min_value=0), required=False)
    alpha = serializers.FloatField(default=0.05, min_value=0, max_value=1)
    parameters = serializers.DictField(required=False, default=dict)
    options = serializers.DictField(required=False, default=dict)

    def validate(self, data):
        """Validate categorical test data"""
        test_type = data["test_type"]

        # Ensure either contingency_table or data is provided
        if "contingency_table" not in data and "data" not in data:
            raise serializers.ValidationError("Either 'contingency_table' or 'data' must be provided")

        # Validate contingency table dimensions for specific tests
        if "contingency_table" in data:
            table = data["contingency_table"]

            if test_type == "fishers_exact" and (len(table) != 2 or len(table[0]) != 2):
                raise serializers.ValidationError("Fisher's exact test requires a 2x2 contingency table")

            if test_type == "mcnemar" and (len(table) != 2 or len(table[0]) != 2):
                raise serializers.ValidationError("McNemar's test requires a 2x2 contingency table")

        return data


class NonParametricRequestSerializer(serializers.Serializer):
    """Serializer for non-parametric test requests"""

    TEST_TYPES = [
        "mann_whitney",
        "wilcoxon",
        "kruskal_wallis",
        "friedman",
        "sign_test",
        "mood_median",
        "jonckheere",
        "page_trend",
        "spearman",
        "kendall_tau",
        "dunn",
        "nemenyi",
    ]

    # Tests whose `alternative` is an ORDER, not a direction: they take
    # increasing/decreasing/two-sided, never less/greater.
    ORDERED_TESTS = ["jonckheere", "page_trend"]

    test_type = serializers.ChoiceField(choices=TEST_TYPES)
    groups = serializers.ListField(child=serializers.ListField(child=serializers.FloatField()), required=False)
    data1 = serializers.ListField(child=serializers.FloatField(), required=False, validators=[DataArrayValidator()])
    data2 = serializers.ListField(child=serializers.FloatField(), required=False, validators=[DataArrayValidator()])
    paired = serializers.BooleanField(default=False)
    # A CharField, not a ChoiceField: the old ChoiceField(choices=["two_sided", ...])
    # REJECTED scipy's own "two-sided" with a 400, and could not express the
    # increasing/decreasing vocabulary the ordered tests need. Normalization happens in
    # validate() so every spelling is accepted and scipy's spelling is what leaves here.
    alternative = serializers.CharField(default="two-sided", required=False)
    alpha = serializers.FloatField(default=0.05, min_value=0, max_value=1)
    parameters = serializers.DictField(required=False, default=dict)
    options = serializers.DictField(required=False, default=dict)

    def validate(self, data):
        """Validate non-parametric test data"""
        test_type = data["test_type"]

        # Normalize `alternative` to the vocabulary the underlying test actually speaks.
        if data.get("alternative"):
            try:
                if test_type in self.ORDERED_TESTS:
                    data["alternative"] = canonical_ordered_alternative(data["alternative"])
                else:
                    data["alternative"] = canonical_alternative(data["alternative"])
            except ValueError as exc:
                raise serializers.ValidationError({"alternative": str(exc)})

        # Validate data requirements based on test type
        if test_type in ["mann_whitney", "wilcoxon", "sign_test"]:
            if test_type == "mann_whitney" and not ("data1" in data and "data2" in data):
                raise serializers.ValidationError("Mann-Whitney U test requires data1 and data2")
            if test_type == "wilcoxon" and data.get("paired"):
                if not ("data1" in data and "data2" in data):
                    raise serializers.ValidationError("Paired Wilcoxon test requires data1 and data2")
                if len(data["data1"]) != len(data["data2"]):
                    raise serializers.ValidationError("Paired samples must have equal length")

        elif test_type in ["kruskal_wallis", "friedman"]:
            if "groups" not in data:
                raise serializers.ValidationError(f"{test_type} test requires 'groups' data")
            if len(data["groups"]) < 3:
                raise serializers.ValidationError(f"{test_type} test requires at least 3 groups")

        return data


class ANCOVARequestSerializer(serializers.Serializer):
    """Serializer for ANCOVA (Analysis of Covariance) requests"""

    groups = FlexibleGroupsField(help_text="List of groups, each containing numerical data points")
    covariates = FlexibleCovariatesField(help_text="List of covariates, each containing numerical data points")
    group_names = serializers.ListField(
        child=serializers.CharField(), required=False, help_text="Optional names for each group"
    )
    covariate_names = serializers.ListField(
        child=serializers.CharField(), required=False, help_text="Optional names for each covariate"
    )
    dependent_variable_name = serializers.CharField(
        required=False, default="Dependent Variable", help_text="Name of the dependent variable"
    )
    alpha = serializers.FloatField(
        required=False, default=0.05, min_value=0.001, max_value=0.999, help_text="Significance level for tests"
    )
    check_homogeneity_slopes = serializers.BooleanField(
        required=False, default=True, help_text="Check homogeneity of regression slopes assumption"
    )
    post_hoc = serializers.ChoiceField(
        choices=["tukey", "bonferroni", "scheffe", "games_howell", "dunnett", "fisher_lsd", "newman_keuls", "duncan"],
        required=False,
        help_text="Post-hoc test to perform",
    )
    options = serializers.DictField(
        child=serializers.JSONField(), required=False, help_text="Additional options for ANCOVA analysis"
    )

    def validate_groups(self, value):
        """Ensure groups have appropriate structure"""
        if not value:
            raise serializers.ValidationError("At least two groups required")

        for i, group in enumerate(value):
            if len(group) < 2:
                raise serializers.ValidationError(f"Group {i+1} must have at least 2 data points")

        return value

    def validate_covariates(self, value):
        """Ensure covariates are properly formatted"""
        if not value:
            raise serializers.ValidationError("At least one covariate required for ANCOVA")

        # Check all covariates have same length
        cov_lengths = [len(cov) for cov in value]
        if len(set(cov_lengths)) > 1:
            raise serializers.ValidationError("All covariates must have the same length")

        return value

    def validate(self, attrs):
        """Cross-field validation"""
        groups = attrs.get("groups", [])
        covariates = attrs.get("covariates", [])

        sent = getattr(self, "initial_data", {})
        for kind, key in (("Group", "groups"), ("Covariate", "covariates")):
            for label, text in _columns_of(sent.get(key)):
                gaps = empty_entries(text)
                if gaps:
                    raise serializers.ValidationError(
                        f"{kind} {label} has an empty entry at position {gaps[0]}. In an ANCOVA every observation "
                        "has its covariate value at the same position, so an empty entry cannot be skipped. Remove "
                        "that observation from its group and from every covariate."
                    )

        if groups and covariates:
            # Total observations should match
            total_group_obs = sum(len(g) for g in groups)
            covariate_obs = len(covariates[0]) if covariates else 0

            # For ANCOVA, we need matching observations
            if total_group_obs != covariate_obs:
                raise serializers.ValidationError(
                    f"Total group observations ({total_group_obs}) must match covariate observations ({covariate_obs})"
                )

        return attrs


class MissingDataRequestSerializer(serializers.Serializer):
    """Serializer for missing data handling requests"""

    IMPUTATION_METHODS = [
        "mean",
        "median",
        "mode",
        "forward_fill",
        "backward_fill",
        "linear_interpolation",
        "knn",
        "mice",
        "hot_deck",
        "cold_deck",
        "regression",
        "em_algorithm",
        "random_forest",
        "drop",
    ]

    MISSINGNESS_TESTS = ["mcar", "mar", "mnar"]

    data = serializers.ListField()  # Can contain None/NaN values
    method = serializers.ChoiceField(choices=IMPUTATION_METHODS)
    test_missingness = serializers.BooleanField(default=True)
    missingness_type = serializers.ChoiceField(choices=MISSINGNESS_TESTS, required=False)
    columns = serializers.ListField(child=serializers.CharField(), required=False)
    parameters = serializers.DictField(required=False, default=dict)
    options = serializers.DictField(required=False, default=dict)

    def validate(self, data):
        """Validate missing data handling request"""
        method = data["method"]

        # Validate KNN parameters
        if method == "knn" and "parameters" in data:
            params = data["parameters"]
            if "n_neighbors" in params:
                n = params["n_neighbors"]
                if not isinstance(n, int) or n < 1:
                    raise serializers.ValidationError("n_neighbors must be a positive integer")

        # Validate MICE parameters
        if method == "mice" and "parameters" in data:
            params = data["parameters"]
            if "n_iterations" in params:
                n = params["n_iterations"]
                if not isinstance(n, int) or n < 1:
                    raise serializers.ValidationError("n_iterations must be a positive integer")

        return data
