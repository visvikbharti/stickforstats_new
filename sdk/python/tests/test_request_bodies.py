"""The request that each typed call sends: the route and the exact body.

A route reads the fields it names and no others. A call that sends the same data under another
name is refused, or answered without the part that was not read. Each test here records the one
request a call makes against a mock transport and compares the whole body, so a field that is
renamed, added or dropped fails a test.
"""

from __future__ import annotations

import json
import warnings

import httpx
import pytest

A = [1.0, 2.0, 3.0, 4.0]
B = [2.0, 4.0, 6.0, 9.0]
C = [5.0, 6.0, 8.0, 9.5]


@pytest.fixture
def sent(client_factory):
    """A client and the list of the requests it made, each as (path, body)."""
    requests: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        requests.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={})

    return client_factory(handler), requests


# --------------------------------------------------------------------------- #
# stats.ttest
# --------------------------------------------------------------------------- #

def test_ttest_sends_the_two_groups_as_data1_and_data2(sent):
    client, requests = sent
    client.stats.ttest({"control": A, "treatment": B})
    assert requests == [(
        "/api/v1/stats/ttest/",
        {"test_type": "two_sample", "data1": A, "data2": B,
         "alpha": 0.05, "alternative": "two-sided"},
    )]


def test_ttest_sends_the_named_groups_in_the_order_they_are_named(sent):
    client, requests = sent
    client.stats.ttest(
        {"a": A, "b": B, "c": C}, groups=["c", "a"], paired=True, alpha=0.01, alternative="less"
    )
    assert requests == [(
        "/api/v1/stats/ttest/",
        {"test_type": "paired", "data1": C, "data2": A, "alpha": 0.01, "alternative": "less"},
    )]


def test_ttest_takes_the_first_two_groups_when_none_is_named(sent):
    client, requests = sent
    client.stats.ttest({"a": A, "b": B, "c": C})
    assert requests[0][1]["data1"] == A
    assert requests[0][1]["data2"] == B


def test_ttest_passes_a_further_field_of_the_route_through(sent):
    client, requests = sent
    client.stats.ttest({"a": A, "b": B}, equal_var=True)
    assert requests[0][1] == {"test_type": "two_sample", "data1": A, "data2": B, "alpha": 0.05,
                              "alternative": "two-sided", "equal_var": True}


@pytest.mark.parametrize(
    "data,groups",
    [
        ({"a": A}, None),                        # one group
        ({"a": A, "b": B, "c": C}, ["a"]),       # one name
        ({"a": A, "b": B, "c": C}, ["a", "b", "c"]),  # three names
        ({"a": A, "b": B}, ["a", "z"]),          # a name that data does not hold
    ],
)
def test_ttest_sends_nothing_when_two_groups_cannot_be_read(sent, data, groups):
    client, requests = sent
    with pytest.raises(ValueError):
        client.stats.ttest(data, groups=groups)
    assert requests == []


# --------------------------------------------------------------------------- #
# stats.anova
# --------------------------------------------------------------------------- #

def test_anova_sends_the_groups_as_a_list_of_lists(sent):
    client, requests = sent
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # the default level gives no warning
        client.stats.anova({"a": A, "b": B, "c": C})
    assert requests == [(
        "/api/v1/stats/anova/",
        {"groups": [A, B, C], "anova_type": "one-way", "post_hoc": "tukey"},
    )]


def test_anova_sends_the_named_groups_in_the_order_they_are_named(sent):
    client, requests = sent
    client.stats.anova(
        {"a": A, "b": B, "c": C}, groups=["c", "a"], anova_type="one_way_anova", post_hoc=None
    )
    assert requests == [(
        "/api/v1/stats/anova/",
        {"groups": [C, A], "anova_type": "one_way_anova", "post_hoc": None},
    )]


def test_anova_does_not_send_a_level_and_says_so(sent):
    client, requests = sent
    with pytest.warns(UserWarning, match="reads no significance level"):
        client.stats.anova({"a": A, "b": B, "c": C}, alpha=0.01)
    assert "alpha" not in requests[0][1]


def test_anova_sends_nothing_for_a_group_that_data_does_not_hold(sent):
    client, requests = sent
    with pytest.raises(ValueError):
        client.stats.anova({"a": A, "b": B}, groups=["a", "z"])
    assert requests == []


# --------------------------------------------------------------------------- #
# stats.correlation
# --------------------------------------------------------------------------- #

def test_correlation_sends_the_level_of_the_interval(sent):
    client, requests = sent
    client.stats.correlation(A, B)
    assert requests == [(
        "/api/v1/stats/correlation/",
        {"x": A, "y": B, "method": "pearson", "confidence_level": 0.95},
    )]


def test_correlation_sends_one_minus_alpha(sent):
    client, requests = sent
    client.stats.correlation(A, B, method="spearman", alpha=0.01)
    assert requests == [(
        "/api/v1/stats/correlation/",
        {"x": A, "y": B, "method": "spearman", "confidence_level": 0.99},
    )]


# --------------------------------------------------------------------------- #
# power.ttest, power.anova, power.correlation
# --------------------------------------------------------------------------- #

def test_power_ttest_asks_for_the_power_at_a_sample_size(sent):
    client, requests = sent
    client.power.ttest(effect_size=0.5, n=64)
    assert requests == [(
        "/api/v1/power/t-test/",
        {"alpha": 0.05, "alternative": "two-sided", "effect_size": 0.5, "sample_size": 64},
    )]


def test_power_ttest_asks_for_the_sample_size_at_a_power(sent):
    client, requests = sent
    client.power.ttest(effect_size=0.5, alpha=0.01, power=0.9, alternative="greater")
    assert requests == [(
        "/api/v1/power/sample-size/t-test/",
        {"alpha": 0.01, "alternative": "greater", "effect_size": 0.5, "power": 0.9},
    )]


def test_power_ttest_asks_for_the_effect_size_at_a_sample_size_and_a_power(sent):
    client, requests = sent
    client.power.ttest(n=64, power=0.8)
    assert requests == [(
        "/api/v1/power/effect-size/t-test/",
        {"alpha": 0.05, "alternative": "two-sided", "sample_size": 64, "power": 0.8},
    )]


@pytest.mark.parametrize(
    "quantities",
    [
        {},
        {"effect_size": 0.5},
        {"n": 64},
        {"power": 0.8},
        {"effect_size": 0.5, "n": 64, "power": 0.8},
    ],
)
def test_power_ttest_sends_nothing_unless_two_of_the_three_are_given(sent, quantities):
    client, requests = sent
    with pytest.raises(ValueError):
        client.power.ttest(**quantities)
    assert requests == []


def test_power_anova_asks_for_the_power_at_a_sample_size(sent):
    client, requests = sent
    client.power.anova(effect_size=0.25, k=3, n=53)
    assert requests == [(
        "/api/v1/power/anova/",
        {"alpha": 0.05, "effect_size": 0.25, "groups": 3, "n_per_group": 53},
    )]


def test_power_anova_asks_for_the_sample_size_at_a_power(sent):
    client, requests = sent
    client.power.anova(effect_size=0.25, k=3, alpha=0.05, power=0.8)
    assert requests == [(
        "/api/v1/power/sample-size/anova/",
        {"alpha": 0.05, "effect_size": 0.25, "groups": 3, "power": 0.8},
    )]


@pytest.mark.parametrize(
    "quantities",
    [
        {"effect_size": 0.25, "k": 3},
        {"k": 3, "n": 53, "power": 0.8},
        {"effect_size": 0.25, "k": 3, "n": 53, "power": 0.8},
    ],
)
def test_power_anova_sends_nothing_for_another_combination(sent, quantities):
    client, requests = sent
    with pytest.raises(ValueError):
        client.power.anova(**quantities)
    assert requests == []


def test_power_correlation_asks_for_the_power_at_a_sample_size(sent):
    client, requests = sent
    client.power.correlation(r=0.3, n=84)
    assert requests == [(
        "/api/v1/power/correlation/",
        {"alpha": 0.05, "effect_size": 0.3, "sample_size": 84},
    )]


def test_power_correlation_asks_for_the_sample_size_at_a_power(sent):
    client, requests = sent
    client.power.correlation(r=0.3, alpha=0.05, power=0.8)
    assert requests == [(
        "/api/v1/power/sample-size/correlation/",
        {"alpha": 0.05, "effect_size": 0.3, "power": 0.8},
    )]


def test_power_correlation_reads_the_routes_own_name_of_the_effect_size(sent):
    client, requests = sent
    client.power.correlation(effect_size=0.3, alpha=0.05, power=0.8)
    assert requests == [(
        "/api/v1/power/sample-size/correlation/",
        {"alpha": 0.05, "effect_size": 0.3, "power": 0.8},
    )]


@pytest.mark.parametrize(
    "quantities",
    [
        {"r": 0.3},
        {"n": 84, "power": 0.8},
        {"r": 0.3, "n": 84, "power": 0.8},
    ],
)
def test_power_correlation_sends_nothing_for_another_combination(sent, quantities):
    client, requests = sent
    with pytest.raises(ValueError):
        client.power.correlation(**quantities)
    assert requests == []


# --------------------------------------------------------------------------- #
# categorical.chi_square_independence, nonparametric.kruskal_wallis
# --------------------------------------------------------------------------- #

def test_chi_square_independence_sends_the_table_as_contingency_table(sent):
    client, requests = sent
    client.categorical.chi_square_independence([[12, 5], [3, 9]])
    assert requests == [(
        "/api/v1/categorical/chi-square/independence/",
        {"contingency_table": [[12, 5], [3, 9]], "alpha": 0.05},
    )]


def test_kruskal_wallis_sends_the_groups_by_name(sent):
    client, requests = sent
    client.nonparametric.kruskal_wallis({"a": A, "b": B, "c": C}, alpha=0.01)
    assert requests == [(
        "/api/v1/nonparametric/kruskal-wallis/",
        {"groups": {"a": A, "b": B, "c": C}, "alpha": 0.01},
    )]
    # the order of the groups is the order of the keys
    assert list(requests[0][1]["groups"]) == ["a", "b", "c"]
