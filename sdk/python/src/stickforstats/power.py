"""
Power analysis module — wraps ``/api/v1/power/*`` endpoints.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from stickforstats.models import PowerReport, PowerResult

if TYPE_CHECKING:
    from stickforstats.client import StickForStats


class PowerModule:
    """
    Statistical power analysis with 50-digit precision.

    Accessed via ``client.power``.
    """

    def __init__(self, client: StickForStats) -> None:
        self._client = client

    def _solve(
        self,
        test: str,
        payload: dict[str, Any],
        *,
        size: str = "sample_size",
        effect_size_route: bool = False,
    ) -> PowerResult:
        """Send *payload* to the route that computes the quantity it leaves out.

        The server has one route for each quantity: ``power/<test>/`` for the power at a
        given sample size, ``power/sample-size/<test>/`` for the sample size that reaches
        a given power and, for the t-test, ``power/effect-size/t-test/`` for the effect
        size that a given sample size detects with a given power. *size* is the name of
        the field in which the route of the power reads the sample size.
        """
        given = {
            name
            for name in ("effect_size", size, "power")
            if payload.get(name) is not None
        }
        if given == {"effect_size", size}:
            path = f"power/{test}/"
        elif given == {"effect_size", "power"}:
            path = f"power/sample-size/{test}/"
        elif effect_size_route and given == {size, "power"}:
            path = f"power/effect-size/{test}/"
        else:
            computed = "the power, the sample size or the effect size"
            if not effect_size_route:
                computed = "the power or the sample size"
            raise ValueError(
                f"This call computes {computed} from the other quantities: give the "
                "effect size and the sample size, or the effect size and the power"
                + (", or the sample size and the power." if effect_size_route else ".")
            )
        resp = self._client.post(path, json=payload)
        return PowerResult.model_validate(resp)

    # ------------------------------------------------------------------
    # t-test power
    # ------------------------------------------------------------------

    def ttest(
        self,
        *,
        effect_size: float | None = None,
        n: int | None = None,
        alpha: float = 0.05,
        power: float | None = None,
        alternative: str = "two-sided",
        **kwargs: Any,
    ) -> PowerResult:
        """
        Power analysis for t-tests.

        Provide two of *effect_size*, *n* and *power*, and the third is computed, each by
        its own route: the power at a given sample size (``power/t-test/``), the sample
        size that reaches a given power (``power/sample-size/t-test/``), or the effect
        size that a given sample size detects with a given power
        (``power/effect-size/t-test/``).

        Parameters
        ----------
        effect_size : float, optional
            Cohen's d.
        n : int, optional
            Sample size, sent as ``sample_size``. The server reads it as the size of
            each group unless the request names another design in ``test_type``.
        alpha : float
            Significance level.
        power : float, optional
            Target power.
        alternative : str
            ``"two-sided"``, ``"less"``, or ``"greater"``.

        Returns
        -------
        PowerResult

        Raises
        ------
        ValueError
            If the quantities given are not two of the three.
        """
        payload: dict[str, Any] = {
            "alpha": alpha,
            "alternative": alternative,
            **kwargs,
        }
        if effect_size is not None:
            payload["effect_size"] = effect_size
        if n is not None:
            payload["sample_size"] = n
        if power is not None:
            payload["power"] = power

        return self._solve("t-test", payload, effect_size_route=True)

    # ------------------------------------------------------------------
    # ANOVA power
    # ------------------------------------------------------------------

    def anova(
        self,
        *,
        effect_size: float | None = None,
        k: int | None = None,
        n: int | None = None,
        alpha: float = 0.05,
        power: float | None = None,
        **kwargs: Any,
    ) -> PowerResult:
        """
        Power analysis for one-way ANOVA.

        Provide *effect_size*, *k* and one of *n* and *power*, and the other is computed:
        the power at a given sample size per group (``power/anova/``), or the sample size
        per group that reaches a given power (``power/sample-size/anova/``).

        Parameters
        ----------
        effect_size : float, optional
            Cohen's f.
        k : int, optional
            Number of groups, sent as ``groups``.
        n : int, optional
            Sample size per group, sent as ``n_per_group``.
        alpha : float
            Significance level.
        power : float, optional
            Target power.

        Returns
        -------
        PowerResult

        Raises
        ------
        ValueError
            If the effect size is missing, or not exactly one of *n* and *power* is given.
        """
        payload: dict[str, Any] = {"alpha": alpha, **kwargs}
        if effect_size is not None:
            payload["effect_size"] = effect_size
        if k is not None:
            payload["groups"] = k
        if n is not None:
            payload["n_per_group"] = n
        if power is not None:
            payload["power"] = power

        return self._solve("anova", payload, size="n_per_group")

    # ------------------------------------------------------------------
    # Correlation power
    # ------------------------------------------------------------------

    def correlation(
        self,
        *,
        r: float | None = None,
        n: int | None = None,
        alpha: float = 0.05,
        power: float | None = None,
        **kwargs: Any,
    ) -> PowerResult:
        """
        Power analysis for correlation tests.

        Provide *r* and one of *n* and *power*, and the other is computed: the power at a
        given sample size (``power/correlation/``), or the sample size that reaches a
        given power (``power/sample-size/correlation/``).

        Parameters
        ----------
        r : float, optional
            The correlation to detect, sent as ``effect_size``.
        n : int, optional
            Sample size, sent as ``sample_size``.
        alpha : float
            Significance level.
        power : float, optional
            Target power.

        Returns
        -------
        PowerResult

        Raises
        ------
        ValueError
            If the correlation is missing, or not exactly one of *n* and *power* is given.
        """
        payload: dict[str, Any] = {"alpha": alpha, **kwargs}
        if r is not None:
            payload["effect_size"] = r
        if n is not None:
            payload["sample_size"] = n
        if power is not None:
            payload["power"] = power

        return self._solve("correlation", payload)

    # ------------------------------------------------------------------
    # Chi-square power
    # ------------------------------------------------------------------

    def chi_square(
        self,
        *,
        effect_size: float | None = None,
        n: int | None = None,
        df: int | None = None,
        alpha: float = 0.05,
        power: float | None = None,
        **kwargs: Any,
    ) -> PowerResult:
        """
        Power analysis for chi-square tests.

        Returns
        -------
        PowerResult
        """
        payload: dict[str, Any] = {"alpha": alpha, **kwargs}
        if effect_size is not None:
            payload["effect_size"] = effect_size
        if n is not None:
            payload["n"] = n
        if df is not None:
            payload["df"] = df
        if power is not None:
            payload["power"] = power

        resp = self._client.post("power/chi-square/", json=payload)
        return PowerResult.model_validate(resp)

    # ------------------------------------------------------------------
    # Comprehensive report
    # ------------------------------------------------------------------

    def report(
        self,
        *,
        data: dict[str, Any] | None = None,
        tests: list[str] | None = None,
        alpha: float = 0.05,
        **kwargs: Any,
    ) -> PowerReport:
        """
        Generate a comprehensive power report across multiple tests.

        Parameters
        ----------
        data : dict, optional
            Dataset to base the analysis on.
        tests : list of str, optional
            Which tests to include (e.g. ``["ttest", "anova"]``).
        alpha : float
            Significance level.

        Returns
        -------
        PowerReport
        """
        payload: dict[str, Any] = {"alpha": alpha, **kwargs}
        if data is not None:
            payload["data"] = data
        if tests is not None:
            payload["tests"] = tests

        resp = self._client.post("power/report/", json=payload)
        return PowerReport.model_validate(resp)
