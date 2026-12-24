"""The typed calls against a running server.

These tests run only when the environment variable ``STICKFORSTATS_TEST_BASE_URL`` holds the
address of a server, with the prefix ``/api/v1``::

    STICKFORSTATS_TEST_BASE_URL=http://localhost:8000/api/v1 pytest tests/test_against_a_server.py

Each test puts one call to that server and reads the numbers of the answer where the route puts
them. A statistic that a few lines of arithmetic give is computed here from the same data and
compared, so a request whose groups arrive in another order, or under a name that the route does
not read, fails the test and does not only return.

The routes put their numbers under ``high_precision_result``, ``results`` or ``result``. The
tests read them there.
"""

from __future__ import annotations

import math
import os
import re
from statistics import mean, stdev, variance

import pytest

from stickforstats import StickForStats

BASE_URL = os.environ.get("STICKFORSTATS_TEST_BASE_URL")

pytestmark = pytest.mark.skipif(
    not BASE_URL,
    reason="STICKFORSTATS_TEST_BASE_URL is not set: these tests need a running server",
)

# Three groups of eight values. No value occurs twice, and no two differences between A and B
# have the same size, so the rank statistics below need no rule for ties.
A = [9.8, 10.4, 11.9, 8.7, 10.1, 12.3, 9.2, 11.0]
B = [11.5, 12.8, 10.9, 13.4, 12.2, 14.6, 11.7, 13.9]
C = [13.0, 12.6, 15.2, 14.4, 13.7, 15.9, 14.8, 12.5]
TABLE = [[12, 5], [3, 9]]


@pytest.fixture(scope="module")
def sfs():
    with StickForStats(base_url=BASE_URL) as client:
        yield client


def is_a_probability(value) -> bool:
    return 0.0 <= float(value) <= 1.0


def welch_t(first: list[float], second: list[float]) -> float:
    spread = math.sqrt(variance(first) / len(first) + variance(second) / len(second))
    return (mean(first) - mean(second)) / spread


def ranks(values: list[float]) -> dict[float, int]:
    """The rank of each value among *values*, which hold no value twice."""
    return {value: place for place, value in enumerate(sorted(values), start=1)}


# --------------------------------------------------------------------------- #
# stats
# --------------------------------------------------------------------------- #

def test_stats_ttest(sfs):
    answer = sfs.stats.ttest({"a": A, "b": B})
    numbers = answer.high_precision_result
    assert answer.test_type == "two_sample"
    assert answer.procedure == "welch_t"
    assert float(numbers["t_statistic"]) == pytest.approx(welch_t(A, B))
    assert float(numbers["mean1"]) == pytest.approx(mean(A))
    assert float(numbers["mean2"]) == pytest.approx(mean(B))
    assert is_a_probability(numbers["p_value"])


def test_stats_ttest_of_named_groups_and_of_pairs(sfs):
    # the groups named, in the order they are named
    swapped = sfs.stats.ttest({"a": A, "b": B, "c": C}, groups=["c", "a"])
    assert float(swapped.high_precision_result["t_statistic"]) == pytest.approx(welch_t(C, A))

    paired = sfs.stats.ttest({"a": A, "b": B}, paired=True)
    differences = [first - second for first, second in zip(A, B)]
    expected = mean(differences) / (stdev(differences) / math.sqrt(len(differences)))
    assert paired.test_type == "paired"
    assert float(paired.high_precision_result["t_statistic"]) == pytest.approx(expected)
    assert is_a_probability(paired.high_precision_result["p_value"])


def test_stats_anova(sfs):
    answer = sfs.stats.anova({"a": A, "b": B, "c": C})
    numbers = answer.high_precision_result
    groups = [A, B, C]
    grand_mean = mean(A + B + C)
    between = sum(len(group) * (mean(group) - grand_mean) ** 2 for group in groups)
    assert answer.anova_type == "one_way"
    assert numbers["df_between"] == 2
    assert float(numbers["ss_between"]) == pytest.approx(between)
    assert float(numbers["f_statistic"]) > 0
    assert is_a_probability(numbers["p_value"])
    # the answer numbers the groups in the order of the keys
    means = answer.visualization_data["group_means"]
    assert [float(means[f"Group_{i}"]) for i in (1, 2, 3)] == pytest.approx(
        [mean(A), mean(B), mean(C)]
    )
    # the post-hoc test that the call names by default, for each pair of the three groups
    assert answer.post_hoc["name"] == "tukey"
    assert len(answer.post_hoc_results) == 3


def test_stats_correlation(sfs):
    answer = sfs.stats.correlation(A, B)
    numbers = answer.high_precision_result
    mean_a, mean_b = mean(A), mean(B)
    covariation = sum((x - mean_a) * (y - mean_b) for x, y in zip(A, B))
    expected = covariation / math.sqrt(
        sum((x - mean_a) ** 2 for x in A) * sum((y - mean_b) ** 2 for y in B)
    )
    assert answer.method == "pearson"
    assert float(numbers["correlation_coefficient"]) == pytest.approx(expected)
    assert numbers["sample_size"] == len(A)
    assert is_a_probability(numbers["p_value"])
    lower = float(numbers["confidence_interval_lower"])
    upper = float(numbers["confidence_interval_upper"])
    assert lower < expected < upper

    # a smaller alpha is a higher level of the interval, and a wider interval
    wider = sfs.stats.correlation(A, B, alpha=0.01).high_precision_result
    assert float(wider["confidence_interval_lower"]) < lower
    assert float(wider["confidence_interval_upper"]) > upper


# --------------------------------------------------------------------------- #
# power
# --------------------------------------------------------------------------- #

def test_power_ttest(sfs):
    size = sfs.power.ttest(effect_size=0.5, alpha=0.05, power=0.8).results
    assert size["target_power"] == 0.8
    assert isinstance(size["required_sample_size"], int) and size["required_sample_size"] > 1
    assert 0.8 <= size["actual_power_float"] < 1.0

    # the power at that sample size, by the other route, is the power the first answer names
    power = sfs.power.ttest(effect_size=0.5, alpha=0.05, n=size["required_sample_size"]).results
    assert power["sample_size"] == size["required_sample_size"]
    assert power["power_float"] == pytest.approx(size["actual_power_float"])

    # and the effect size that this sample size detects with that power is not above 0.5
    effect = sfs.power.ttest(n=size["required_sample_size"], alpha=0.05, power=0.8).results
    assert 0.0 < effect["effect_size_float"] <= 0.5


def test_power_anova(sfs):
    size = sfs.power.anova(effect_size=0.25, alpha=0.05, power=0.8, k=3).results
    assert size["groups"] == 3
    assert isinstance(size["sample_size_per_group"], int) and size["sample_size_per_group"] > 1
    assert size["total_sample_size"] == 3 * size["sample_size_per_group"]
    assert 0.8 <= size["actual_power_float"] < 1.0

    power = sfs.power.anova(effect_size=0.25, alpha=0.05, k=3, n=size["sample_size_per_group"])
    assert power.results["n_per_group"] == size["sample_size_per_group"]
    assert power.results["power_float"] == pytest.approx(size["actual_power_float"])


def test_power_correlation(sfs):
    size = sfs.power.correlation(r=0.3, alpha=0.05, power=0.8).results
    assert isinstance(size["required_sample_size"], int) and size["required_sample_size"] > 3
    assert 0.8 <= size["actual_power_float"] < 1.0

    power = sfs.power.correlation(r=0.3, alpha=0.05, n=size["required_sample_size"]).results
    assert power["sample_size"] == size["required_sample_size"]
    assert power["power_float"] == pytest.approx(size["actual_power_float"])


# --------------------------------------------------------------------------- #
# categorical
# --------------------------------------------------------------------------- #

def test_categorical_chi_square_independence(sfs):
    answer = sfs.categorical.chi_square_independence(TABLE)
    numbers = answer.results
    total = sum(sum(row) for row in TABLE)
    columns = [sum(row[j] for row in TABLE) for j in range(2)]
    expected = sum(
        (TABLE[i][j] - sum(TABLE[i]) * columns[j] / total) ** 2
        / (sum(TABLE[i]) * columns[j] / total)
        for i in range(2)
        for j in range(2)
    )
    assert float(numbers["test_statistic"]) == pytest.approx(expected)
    assert numbers["degrees_of_freedom"] == 1
    assert numbers["observed_frequencies"] == TABLE
    assert is_a_probability(numbers["p_value"])


def test_categorical_fishers_exact(sfs):
    answer = sfs.categorical.fishers_exact(TABLE)
    numbers = answer.results
    odds_ratio = (TABLE[0][0] * TABLE[1][1]) / (TABLE[0][1] * TABLE[1][0])
    assert answer.procedure == "fisher_exact"
    assert float(numbers["odds_ratio"]) == pytest.approx(odds_ratio)
    assert numbers["observed_frequencies"] == TABLE
    assert is_a_probability(numbers["p_value"])
    assert answer.guardian is not None and answer.guardian.can_proceed is True


# --------------------------------------------------------------------------- #
# nonparametric
# --------------------------------------------------------------------------- #

def test_nonparametric_kruskal_wallis(sfs):
    answer = sfs.nonparametric.kruskal_wallis({"a": A, "b": B, "c": C})
    numbers = answer.results
    place = ranks(A + B + C)
    count = len(place)
    expected = 12 / (count * (count + 1)) * sum(
        sum(place[value] for value in group) ** 2 / len(group) for group in (A, B, C)
    ) - 3 * (count + 1)
    assert answer.procedure == "kruskal_wallis"
    assert float(numbers["test_statistic"]) == pytest.approx(expected)
    assert numbers["sample_sizes"] == [len(A), len(B), len(C)]
    # the answer numbers the groups in the order of the keys
    assert [float(numbers["mean_ranks"][f"group_{i}"]) for i in (1, 2, 3)] == pytest.approx(
        [mean(place[value] for value in group) for group in (A, B, C)]
    )
    assert is_a_probability(numbers["p_value"])
    assert answer.guardian is not None and answer.guardian.can_proceed is True


def test_nonparametric_mann_whitney(sfs):
    answer = sfs.nonparametric.mann_whitney(group1=A, group2=B)
    numbers = answer.results
    first_above = sum(1 for x in A for y in B if x > y)
    assert answer.procedure == "mann_whitney_u"
    # U of one group or of the other: the two add up to the number of pairs
    assert float(numbers["u_statistic"]) in (first_above, len(A) * len(B) - first_above)
    assert is_a_probability(numbers["p_value"])
    assert answer.guardian is not None and answer.guardian.can_proceed is True


def test_nonparametric_wilcoxon(sfs):
    answer = sfs.nonparametric.wilcoxon(A, B)
    numbers = answer.results
    differences = [x - y for x, y in zip(A, B)]
    place = ranks([abs(difference) for difference in differences])
    positive = sum(place[abs(difference)] for difference in differences if difference > 0)
    count = len(differences)
    assert answer.procedure == "wilcoxon_signed_rank"
    # the sum of the ranks of the positive differences, or of the negative ones
    assert float(numbers["w_statistic"]) in (positive, count * (count + 1) / 2 - positive)
    assert is_a_probability(numbers["p_value"])
    assert answer.guardian is not None and answer.guardian.can_proceed is True


# --------------------------------------------------------------------------- #
# autonomous
# --------------------------------------------------------------------------- #

def test_autonomous_cascade(sfs):
    answer = sfs.autonomous.cascade({"a": A, "b": B}, test="t_test")
    assert answer.original_test == "t_test"
    assert answer.final_test == "welch_t"
    assert answer.result["statistic"] == pytest.approx(welch_t(A, B))
    assert is_a_probability(answer.result["p_value"])
    assert answer.guardian_report is not None
    assert answer.guardian_report.status in {"clear", "caveats", "unverified", "blocked"}
    assert answer.guardian_report.can_proceed is True


def test_autonomous_profile(sfs):
    answer = sfs.autonomous.profile({"a": A, "b": B})
    assert answer.profile["n_rows"] == len(A)
    assert answer.profile["n_columns"] == 2
    assert set(answer.variables) == {"a", "b"}


# --------------------------------------------------------------------------- #
# the command line
# --------------------------------------------------------------------------- #

def test_the_command_line_runs_a_ttest_of_a_file(tmp_path, monkeypatch):
    pytest.importorskip("click")
    pytest.importorskip("rich")
    from click.testing import CliRunner

    from stickforstats import cli

    # the saved configuration of the machine is not read, and the server is the one under test
    monkeypatch.setattr(cli, "CONFIG_DIR", tmp_path / ".stickforstats")
    monkeypatch.setattr(cli, "CONFIG_FILE", tmp_path / ".stickforstats" / "config.json")
    monkeypatch.setenv("STICKFORSTATS_BASE_URL", BASE_URL)
    monkeypatch.delenv("STICKFORSTATS_API_KEY", raising=False)

    table = tmp_path / "two_columns.csv"
    table.write_text("a,b\n" + "".join(f"{x},{y}\n" for x, y in zip(A, B)))

    result = CliRunner().invoke(cli.main, ["analyze", "--file", str(table), "--test", "ttest"])
    assert result.exit_code == 0, result.output
    assert '"procedure": "welch_t"' in result.output
    assert '"p_value"' in result.output
    # the statistic that is printed is the one of the two columns (the first digits of it: the
    # panel breaks a long number at the width of the terminal)
    printed = re.search(r'"t_statistic": "(-?\d+\.\d{6})', result.output)
    assert printed is not None, result.output
    assert float(printed.group(1)) == pytest.approx(welch_t(A, B), abs=1e-5)
