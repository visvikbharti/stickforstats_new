"""
Statistics module — wraps ``/api/v1/stats/*`` endpoints.
"""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING, Any

from stickforstats.models import (
    ANOVAResult,
    CorrelationResult,
    DescriptiveResult,
    RegressionResult,
    TTestResult,
)

if TYPE_CHECKING:
    from stickforstats.client import StickForStats


def _named_groups(data: dict[str, list[float]], names: list[str]) -> list[list[float]]:
    """The values of the named groups of *data*, in the order of *names*."""
    unknown = [name for name in names if name not in data]
    if unknown:
        raise ValueError(f"No group named {unknown[0]!r} in data; it holds {list(data)}.")
    return [data[name] for name in names]


class StatsModule:
    """
    Parametric statistical tests with Guardian protection.

    Accessed via ``client.stats``.
    """

    def __init__(self, client: StickForStats) -> None:
        self._client = client

    # ------------------------------------------------------------------
    # t-test
    # ------------------------------------------------------------------

    def ttest(
        self,
        data: dict[str, list[float]],
        *,
        groups: list[str] | None = None,
        paired: bool = False,
        alpha: float = 0.05,
        alternative: str = "two-sided",
        **kwargs: Any,
    ) -> TTestResult:
        """
        Perform an independent or paired-samples t-test.

        The route reads two samples, ``data1`` and ``data2``, and the kind of test in
        ``test_type``. The two groups are sent as ``data1`` and ``data2`` in the order in
        which they are named; ``paired`` is sent as ``test_type`` ``"paired"``, and a test
        of two independent groups as ``"two_sample"``, which the server computes as
        Welch's t-test.

        Parameters
        ----------
        data : dict
            Mapping of group names to numeric lists, e.g.
            ``{"control": [1.2, 3.4], "treatment": [5.6, 7.8]}``.
        groups : list of str, optional
            The names of the two groups to compare.  Defaults to the first two keys
            of *data*.
        paired : bool
            Whether to run a paired-samples t-test.
        alpha : float
            Significance level.
        alternative : str
            ``"two-sided"``, ``"less"``, or ``"greater"``.

        Returns
        -------
        TTestResult

        Raises
        ------
        ValueError
            If two groups cannot be read from *data* and *groups*.
        """
        names = list(groups) if groups is not None else list(data)[:2]
        if len(names) != 2:
            raise ValueError(
                f"A t-test compares two groups, and {len(names)} could be read. Give data "
                "with two groups, or name two of them in groups."
            )
        data1, data2 = _named_groups(data, names)
        payload: dict[str, Any] = {
            "test_type": "paired" if paired else "two_sample",
            "data1": data1,
            "data2": data2,
            "alpha": alpha,
            "alternative": alternative,
            **kwargs,
        }

        resp = self._client.post("stats/ttest/", json=payload)
        return TTestResult.model_validate(resp)

    # ------------------------------------------------------------------
    # ANOVA
    # ------------------------------------------------------------------

    def anova(
        self,
        data: dict[str, list[float]],
        *,
        groups: list[str] | None = None,
        alpha: float = 0.05,
        anova_type: str = "one-way",
        post_hoc: str | None = "tukey",
        **kwargs: Any,
    ) -> ANOVAResult:
        """
        Perform a one-way (or repeated-measures / MANOVA) ANOVA.

        The route reads the groups as a list of lists, without names. They are sent in the
        order of *groups*, or of the keys of *data*, and the answer numbers them in that
        order (``Group_1``, ``Group_2``, ...).

        Parameters
        ----------
        data : dict
            Mapping of group names to numeric lists.
        groups : list of str, optional
            Subset of groups to compare.
        alpha : float
            Not sent. The route reads no significance level and computes at 0.05; a
            warning is given for another value.
        anova_type : str
            ``"one-way"``, ``"repeated-measures"``, or ``"manova"``. The server computes
            a one-way request as Welch's ANOVA.
        post_hoc : str or None
            Post-hoc method (``"tukey"``, ``"bonferroni"``, ``"scheffe"``,
            ``"games_howell"``), or ``None`` for no post-hoc test. The route refuses a
            post-hoc test of fewer than three groups.

        Returns
        -------
        ANOVAResult

        Raises
        ------
        ValueError
            If *groups* names a group that *data* does not hold.
        """
        if alpha != 0.05:
            warnings.warn(
                "The ANOVA route reads no significance level and computes at 0.05: "
                f"alpha={alpha!r} is not sent.",
                stacklevel=2,
            )
        names = list(groups) if groups is not None else list(data)
        payload: dict[str, Any] = {
            "groups": _named_groups(data, names),
            "anova_type": anova_type,
            "post_hoc": post_hoc,
            **kwargs,
        }

        resp = self._client.post("stats/anova/", json=payload)
        return ANOVAResult.model_validate(resp)

    # ------------------------------------------------------------------
    # ANCOVA
    # ------------------------------------------------------------------

    def ancova(
        self,
        data: dict[str, Any],
        *,
        dependent: str,
        factor: str,
        covariates: list[str] | None = None,
        alpha: float = 0.05,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Perform an Analysis of Covariance.

        Parameters
        ----------
        data : dict
            Column-oriented dataset.
        dependent : str
            Name of the dependent variable.
        factor : str
            Name of the grouping factor.
        covariates : list of str, optional
            Covariate column names.
        alpha : float
            Significance level.

        Returns
        -------
        dict
            Raw API response.
        """
        payload: dict[str, Any] = {
            "data": data,
            "dependent": dependent,
            "factor": factor,
            "alpha": alpha,
            **kwargs,
        }
        if covariates is not None:
            payload["covariates"] = covariates

        return self._client.post("stats/ancova/", json=payload)

    # ------------------------------------------------------------------
    # Correlation
    # ------------------------------------------------------------------

    def correlation(
        self,
        x: list[float],
        y: list[float],
        *,
        method: str = "pearson",
        alpha: float = 0.05,
        **kwargs: Any,
    ) -> CorrelationResult:
        """
        Compute a correlation coefficient with significance test.

        Parameters
        ----------
        x, y : list of float
            Paired numeric samples.
        method : str
            ``"pearson"``, ``"spearman"``, or ``"kendall"``.
        alpha : float
            Significance level for confidence interval. The route reads the level of
            the interval as ``confidence_level``, so ``1 - alpha`` is sent under that
            name.

        Returns
        -------
        CorrelationResult
        """
        payload: dict[str, Any] = {
            "x": x,
            "y": y,
            "method": method,
            "confidence_level": 1 - alpha,
            **kwargs,
        }
        resp = self._client.post("stats/correlation/", json=payload)
        return CorrelationResult.model_validate(resp)

    # ------------------------------------------------------------------
    # Regression
    # ------------------------------------------------------------------

    def regression(
        self,
        data: dict[str, list[float]],
        *,
        dependent: str,
        predictors: list[str],
        regression_type: str = "linear",
        alpha: float = 0.05,
        **kwargs: Any,
    ) -> RegressionResult:
        """
        Fit a regression model.

        Parameters
        ----------
        data : dict
            Column-oriented dataset.
        dependent : str
            Name of the dependent variable column.
        predictors : list of str
            Names of predictor columns.
        regression_type : str
            ``"linear"``, ``"multiple"``, ``"polynomial"``, ``"logistic"``,
            ``"ridge"``, or ``"lasso"``.
        alpha : float
            Significance level.

        Returns
        -------
        RegressionResult
        """
        payload: dict[str, Any] = {
            "data": data,
            "dependent": dependent,
            "predictors": predictors,
            "regression_type": regression_type,
            "alpha": alpha,
            **kwargs,
        }
        resp = self._client.post("stats/regression/", json=payload)
        return RegressionResult.model_validate(resp)

    # ------------------------------------------------------------------
    # Descriptive statistics
    # ------------------------------------------------------------------

    def descriptive(
        self,
        data: list[float] | dict[str, list[float]],
        **kwargs: Any,
    ) -> DescriptiveResult:
        """
        Compute descriptive statistics (mean, median, SD, etc.).

        Parameters
        ----------
        data : list of float or dict
            A flat list of numbers, or a column-oriented dict.

        Returns
        -------
        DescriptiveResult
        """
        payload: dict[str, Any] = {"data": data, **kwargs}
        resp = self._client.post("stats/descriptive/", json=payload)
        return DescriptiveResult.model_validate(resp)
