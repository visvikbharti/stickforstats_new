"""Every marked route shows the marker in an answer to a real request.

tests/test_every_route_is_sorted.py holds MARKED: the routes that answer with an analysis which is not a
procedure of the Guardian registry. Every successful answer of such a route says "not assessed by Guardian"
under the key "guardian" (core.guardian.scope). That test reads the code of the views. This one sends a
request to every route of MARKED, through the URL configuration and the real views, and reads the answer.

REQUESTS holds one request for a route: (method, path, body, signed_in). The path is a string, or a function
of the stored objects for a route with a key in its path. For each request the test holds that

- Django resolves the path to the pattern and to the callback of that route, and of no other;
- a request that needs a signed-in user is refused with status 401 when it comes without one;
- the answer has status 200 or 201 and is a JSON object;
- under "guardian" it carries the marker of the analysis that MARKED names. Thirteen views write the marker
  themselves: theirs is the marker of the analysis the view names, and that is no procedure of the registry;
- it holds none of the fields of an answer that Guardian assessed (scope.GUARDIAN_FIELDS);
- it holds a result: more than the marker, no member named "error" that holds something and no member named
  "success" that is false, at any depth, and a member named "results" or "data" that is neither null nor empty.

The marker is added to a successful answer that is a JSON object, and to nothing else. So three kinds of
route have no place in REQUESTS, and each kind has a dict of its own, with what the server did:

NOT_ANSWERED_HERE          no request was found that the route answers with status 200 or 201.
ANSWERS_WITHOUT_A_RESULT   the route answers with status 200 and the marker, and the result is null or empty.
ANSWERS_WITH_A_LIST        the route answers with status 200 and a list, and a list carries no marker.

The four dicts together hold every route of MARKED, each once: a route that is added to MARKED fails the first
test until it has a request. The tests of the three dicts hold what was seen. One of them fails when such a
route starts to answer with a result: the route then gets a request in REQUESTS.
"""
import math
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient

from confidence_intervals.models import ConfidenceIntervalProject, IntervalResult
from core.guardian import scope
from pca_analysis.models import ExpressionValue, Gene, GeneContribution, PCAProject, PCAResult, PCAVisualization, Sample, SampleGroup
from tests.test_every_route_is_sorted import GROUPS_3, MANOVA, MARKED, base, every_route
from tests.test_the_other_routes_carry_the_marker import RATINGS, STUDIES

WRITES_IT_ITSELF = "(writes it itself)"

# ---------------------------------------------------------------------------
# The data of the requests: literal values and simple arithmetic, the same in every run
# ---------------------------------------------------------------------------

# Three samples of twelve values each, with rising means; a right-skewed sample and its natural logarithms.
LOW = [4.1, 5.3, 6.2, 5.8, 4.9, 6.7, 5.1, 5.6, 6.0, 4.4, 5.9, 6.3]
MIDDLE = [5.9, 6.8, 7.4, 6.1, 7.9, 6.6, 7.2, 8.1, 6.9, 7.5, 6.4, 7.7]
HIGH = [7.2, 8.4, 7.9, 9.1, 8.0, 8.8, 7.6, 9.3, 8.5, 8.1, 9.0, 7.8]
SKEWED = [1.0, 1.2, 1.5, 1.9, 2.4, 3.1, 4.0, 5.3, 7.1, 9.6, 13.2, 18.5, 26.0, 37.1, 53.0, 76.4]
LOGGED = [round(math.log(value), 3) for value in SKEWED]
# Eight test results as a paper prints them, and eight significant p-values.
PRINTED = ["t(28) = 2.45", "t(40) = 2.80", "F(1, 60) = 6.20", "F(2, 45) = 4.56", "chi2(1) = 5.10", "r(30) = 0.45",
           "t(55) = 3.10", "t(24) = 2.30"]
P_VALUES = [0.001, 0.004, 0.011, 0.02, 0.031, 0.008, 0.002, 0.04]


def observations():
    """Forty observations: a 0/1 treatment that alternates, two covariates, two mediators and an outcome."""
    t = [i % 2 for i in range(40)]
    age = [float(30 + (i * 7) % 25) for i in range(40)]
    x = [((i * 37) % 17) / 2.0 for i in range(40)]
    m = [round(2.0 + 1.5 * t[i] + 0.2 * x[i] + ((i * 13) % 11 - 5) / 10.0, 3) for i in range(40)]
    m2 = [round(1.0 + 0.8 * t[i] + 0.05 * age[i] + ((i * 7) % 9 - 4) / 8.0, 3) for i in range(40)]
    y = [round(1.0 + 2.0 * t[i] + 0.8 * m[i] + 0.5 * m2[i] + 0.05 * age[i] + ((i * 5) % 13 - 6) / 6.0, 3) for i in range(40)]
    return {"t": t, "age": age, "x": x, "m": m, "m2": m2, "y": y}


def panel():
    """Twelve units over nine periods. Units 0 to 5 are treated from period 5 on; the others adopt at period 12,
    after the panel ends."""
    cells = [(u, p) for u in range(12) for p in range(1, 10)]
    return {
        "unit": [u for u, p in cells], "period": [p for u, p in cells], "treated": [int(u < 6) for u, p in cells],
        "post": [int(p >= 5) for u, p in cells], "adopted": [5 if u < 6 else 12 for u, p in cells],
        "y": [round(10.0 + 0.5 * p + 2.0 * (u < 6) + 3.0 * (u < 6) * (p >= 5) + ((u * 7 + p * 3) % 11 - 5) / 10.0, 3) for u, p in cells],
    }


def clustered():
    """Thirty rows in six groups of five: an outcome that rises with x, a second covariate and the group."""
    level = [0.0, 1.5, -1.0, 0.8, -0.6, 2.0]
    g = [i // 5 for i in range(30)]
    x = [float((i * 7) % 11) for i in range(30)]
    z = [float((i * 5) % 7) for i in range(30)]
    y = [round(2.0 + 0.5 * x[i] + level[g[i]] + ((i * 37) % 13 - 6) / 10.0, 3) for i in range(30)]
    return {"y": y, "x": x, "z": z, "g": g}


def with_gaps():
    """Sixty rows of three columns, eight values of them missing. The comparison of imputation methods hides a
    tenth of the cells by a draw of its own and scores the methods on them: a table of this size leaves it cells."""
    rows = [[float(i), round(2.0 * i + ((i * 7) % 5) - 2.0, 1), float((i * 3) % 8)] for i in range(1, 61)]
    gaps = {(2, 1), (6, 2), (11, 0), (15, 1), (20, 2), (33, 0), (41, 1), (52, 2)}
    return [[None if (r, c) in gaps else value for c, value in enumerate(row)] for r, row in enumerate(rows)]


OBSERVED = observations()
PANEL = panel()
EDGES = [["z", "t"], ["z", "y"], ["t", "y"]]
DAG = {"name": "causal_dag", "nodes": [{"name": "z"}, {"name": "t", "node_type": "exposure"}, {"name": "y", "node_type": "outcome"}],
       "edges": [{"source": source, "target": target} for source, target in EDGES]}
ADJUSTED = {"data": OBSERVED, "treatment": "t", "covariates": ["age", "x"]}
EFFECT = {**ADJUSTED, "outcome": "y"}
MEDIATION = {"data": OBSERVED, "treatment": "t", "mediator": "m", "outcome": "y"}
MEDIATORS = {"data": OBSERVED, "treatment": "t", "mediators": ["m", "m2"], "outcome": "y"}

# A model of the outcome on x with a random intercept for each group.
CLUSTERED = clustered()
MIXED_MODEL = {"data": CLUSTERED, "outcome": "y", "fixed_effects": ["x"], "grouping_var": "g"}
WITH_GAPS = with_gaps()

# Sixteen subjects in two arms: time, event (1) or censored (0), arm, age, treated.
SURVIVAL = [[5, 1, "a", 61, 0], [8, 1, "a", 58, 0], [12, 0, "a", 47, 0], [14, 1, "a", 66, 0], [20, 1, "a", 52, 0],
            [21, 0, "a", 44, 0], [25, 1, "a", 49, 0], [30, 1, "a", 41, 0], [3, 1, "b", 70, 1], [6, 1, "b", 64, 1],
            [9, 1, "b", 59, 1], [11, 0, "b", 55, 1], [13, 1, "b", 68, 1], [15, 1, "b", 50, 1], [18, 1, "b", 63, 1],
            [22, 0, "b", 46, 1]]
SURVIVAL_BODY = {"data": SURVIVAL, "column_names": ["time", "event", "arm", "age", "treated"], "duration_col": "time",
                 "event_col": "event"}
# Six items answered by 48 people: the first three follow one wave, the last three another.
ITEMS = [[round(math.sin(i * (1 + j // 3)) + 0.4 * math.cos(i * (j + 2.5)), 3) for j in range(6)] for i in range(1, 49)]
ITEMS_BODY = {"data": ITEMS, "column_names": ["q1", "q2", "q3", "q4", "q5", "q6"]}
# The name of a model that is not stored, and of the factor model that is a file of the repository
# (data/factor_models).
NO_SUCH_MODEL = "00000000-0000-0000-0000-000000000000"
STORED_FACTOR_MODEL = "b4500a01-dc83-4098-88aa-a6c105aa229b"
# Three independent groups in rising order; six subjects under three ordered treatments; ten subjects with three
# yes/no answers.
RISING = [[12.1, 14.3, 11.8, 15.2, 13.4, 12.9], [15.8, 17.1, 14.9, 18.3, 16.2, 17.7], [19.4, 21.2, 18.8, 22.5, 20.1, 23.0]]
ORDERED = [[1.0, 2.5, 3.1], [1.4, 2.2, 3.9], [2.1, 2.0, 4.2], [0.9, 3.1, 3.3], [1.7, 2.8, 2.6], [1.2, 3.4, 4.0]]
YES_NO = [[1, 0, 1], [1, 1, 0], [0, 1, 1], [1, 0, 0], [1, 1, 1], [0, 0, 1], [1, 0, 1], [1, 0, 0], [0, 0, 1], [1, 1, 0]]
TWO_BY_TWO = [[10, 20], [30, 40]]

# Twelve measurements of one process, and two samples of eight.
MEASUREMENTS = [10.1, 9.8, 10.3, 10.0, 9.7, 10.2, 10.4, 9.9, 10.1, 10.0, 9.6, 10.2]
FIRST = [12.0, 9.0, 14.0, 11.0, 13.0, 10.0, 15.0, 12.0]
SECOND = [15.0, 12.0, 16.0, 13.0, 17.0, 14.0, 18.0, 16.5]
# One value of a covariate for each of the eighteen observations of GROUPS_3, in the order of the groups.
COVARIATE = [31.0, 44.0, 28.0, 52.0, 39.0, 47.0, 35.0, 41.0, 30.0, 55.0, 43.0, 38.0, 33.0, 49.0, 27.0, 45.0, 36.0, 51.0]
# Five parts, each measured three times by each of three operators.
GAGE = {f"part{p}": {f"operator{o}": [10.0 + p + 0.1 * o + 0.05 * r for r in range(3)] for o in range(3)} for p in range(5)}

# Five genes measured in six samples of one group: the values of a gene, sample by sample.
EXPRESSION = {
    "G1": [5.1, 6.2, 7.0, 8.3, 9.1, 10.4],
    "G2": [2.0, 2.9, 4.1, 4.8, 6.2, 6.9],
    "G3": [9.5, 8.1, 7.7, 6.0, 5.2, 4.1],
    "G4": [1.2, 3.4, 2.2, 4.1, 3.0, 5.2],
    "G5": [7.7, 7.1, 8.4, 6.9, 7.3, 8.0],
}
# Six observations of four variables, and scores and loadings, for the routes that take them in the request.
FOUR_VARIABLES = [[5.1, 2.0, 9.5, 1.2], [6.2, 2.9, 8.1, 3.4], [7.0, 4.1, 7.7, 2.2], [8.3, 4.8, 6.0, 4.1], [9.1, 6.2, 5.2, 3.0],
                  [10.4, 6.9, 4.1, 5.2]]
SCORES = [[1.0, 0.2], [-0.5, 0.4], [-0.5, -0.6]]
LOADINGS = [[0.7, 0.1], [0.6, -0.3], [0.2, 0.9], [-0.3, 0.2]]

# ---------------------------------------------------------------------------
# The stored objects, and the paths that hold their keys
# ---------------------------------------------------------------------------

INTERVALS = "/api/v1/confidence-intervals"
PCA = "/api/v1/pca-analysis"
# The routes with a key in their path, as MARKED spells them: the pattern of the key without its caret.
INTERVAL = "api/v1/confidence-intervals/results/(?P<pk>[/.]+)/"
PROJECT = "api/v1/pca-analysis/projects/(?P<pk>[/.]+)/"
RESULT = "api/v1/pca-analysis/results/(?P<pk>[/.]+)/"
VISUALIZATIONS = "api/v1/pca-analysis/results/(?P<result_pk>[/.]+)/visualizations/"
VISUALIZATION = VISUALIZATIONS + "(?P<pk>[/.]+)/"


def stored_objects(user):
    """What the routes with a key in their path need, each an object of the user.

    "interval"       a stored confidence interval, whose bounds the server computed
    "project"        a PCA project: one group of six samples and five genes, stored through the models
    "result"         the result the server computed and stored for it (POST run_pca), with one contribution of
                     a gene stored through the models: a run stores none
    "visualization"  the visualization the server stored with that result
    """
    client = APIClient()
    client.force_authenticate(user)
    computed = client.post(f"{INTERVALS}/calculate/mean/", {"data": MEASUREMENTS, "confidence_level": 0.95}, format="json").json()
    interval = IntervalResult.objects.create(
        project=ConfidenceIntervalProject.objects.create(user=user, name="Intervals of one process"),
        name="Mean of the twelve measurements", interval_type="MEAN_T", confidence_level=0.95, parameters={"method": "t"},
        results={key: computed[key] for key in ("point_estimate", "ci_lower", "ci_upper")})
    project = PCAProject.objects.create(name="One group of six samples", user=user)
    group = SampleGroup.objects.create(project=project, name="Control")
    samples = [Sample.objects.create(project=project, group=group, name=f"Control_R{number}") for number in range(1, 7)]
    for name, values in EXPRESSION.items():
        gene = Gene.objects.create(project=project, name=name)
        ExpressionValue.objects.bulk_create(
            ExpressionValue(project=project, sample=sample, gene=gene, value=value) for sample, value in zip(samples, values))
    ran = client.post(f"{PCA}/projects/{project.id}/run_pca/", {"n_components": 3}, format="json").json()
    result = PCAResult.objects.get(id=ran["result_id"])
    GeneContribution.objects.create(pca_result=result, gene=gene, pc1_contribution=49.0, pc2_contribution=3.0, total_contribution=52.0)
    return {"interval": interval, "project": project, "result": result, "visualization": PCAVisualization.objects.get(pca_result=result)}


def of_the_project(rest):
    return lambda stored: f"{PCA}/projects/{stored['project'].id}/{rest}"


def of_the_result(rest=""):
    return lambda stored: f"{PCA}/results/{stored['result'].id}/{rest}"


def of_the_visualization(rest=""):
    return lambda stored: f"{PCA}/results/{stored['result'].id}/visualizations/{stored['visualization'].id}/{rest}"


# ---------------------------------------------------------------------------
# One request for a route: (method, path or function of the stored objects, body, signed_in)
# ---------------------------------------------------------------------------

REQUESTS = {
    # the power of a design, the sample size it needs, the effect it can detect
    "api/v1/power/t-test/": ("post", "/api/v1/power/t-test/", {
        "effect_size": 0.5, "sample_size": 64, "alpha": 0.05, "alternative": "two-sided", "test_type": "independent"}, False),
    "api/v1/power/sample-size/t-test/": ("post", "/api/v1/power/sample-size/t-test/", {"effect_size": 0.5, "power": 0.8, "alpha": 0.05}, False),
    "api/v1/power/effect-size/t-test/": ("post", "/api/v1/power/effect-size/t-test/", {"sample_size": 64, "power": 0.8, "alpha": 0.05}, False),
    "api/v1/power/anova/": ("post", "/api/v1/power/anova/", {"effect_size": 0.4, "groups": 3, "n_per_group": 20, "alpha": 0.05}, False),
    "api/v1/power/sample-size/anova/": ("post", "/api/v1/power/sample-size/anova/", {
        "effect_size": 0.4, "groups": 3, "power": 0.8, "alpha": 0.05}, False),
    "api/v1/power/correlation/": ("post", "/api/v1/power/correlation/", {"effect_size": 0.3, "sample_size": 100, "alpha": 0.05}, False),
    "api/v1/power/sample-size/correlation/": ("post", "/api/v1/power/sample-size/correlation/", {
        "effect_size": 0.3, "power": 0.8, "alpha": 0.05}, False),
    "api/v1/power/chi-square/": ("post", "/api/v1/power/chi-square/", {"effect_size": 0.3, "df": 4, "sample_size": 100, "alpha": 0.05}, False),
    "api/v1/power/sample-size/chi-square/": ("post", "/api/v1/power/sample-size/chi-square/", {
        "effect_size": 0.5, "df": 3, "power": 0.8, "alpha": 0.05}, False),
    "api/v1/power/nonparametric/": ("post", "/api/v1/power/nonparametric/", {
        "test": "mann-whitney", "effect_size": 0.5, "sample_size": 64, "alpha": 0.05, "parent_distribution": "normal"}, False),
    "api/v1/power/sample-size/nonparametric/": ("post", "/api/v1/power/sample-size/nonparametric/", {
        "test": "mann-whitney", "effect_size": 0.5, "power": 0.8, "alpha": 0.05, "parent_distribution": "normal"}, False),
    "api/v1/power/mde/": ("post", "/api/v1/power/mde/", {"test_type": "t-test", "sample_size": 30, "power": 0.8, "alpha": 0.05}, False),
    "api/v1/power/curve/": ("post", "/api/v1/power/curve/", {
        "test_type": "t-test", "effect_size": 0.5, "alpha": 0.05, "n_min": 10, "n_max": 50, "step": 10}, False),
    "api/v1/power/curves/": ("post", "/api/v1/power/curves/", {
        "test_type": "t-test", "effect_sizes": [0.2, 0.5, 0.8], "sample_sizes": [10, 20, 40], "alpha": 0.05}, False),
    "api/v1/power/allocation/": ("post", "/api/v1/power/allocation/", {
        "total_sample_size": 200, "group_costs": [1.0, 2.0], "group_variances": [1.0, 1.5]}, False),
    "api/v1/power/sensitivity/": ("post", "/api/v1/power/sensitivity/", {
        "test_type": "t-test", "base_params": {"effect_size": 0.5, "sample_size": 64, "alpha": 0.05}, "vary_param": "effect_size",
        "vary_range": [0.1, 1.0], "n_points": 5}, False),
    "api/v1/power/report/": ("post", "/api/v1/power/report/", {
        "test_type": "t-test", "params": {"effect_size": 0.5, "sample_size": 64, "alpha": 0.05}}, False),
    # the justification of a planned sample size
    "api/preregistration/sample-size/": ("post", "/api/preregistration/sample-size/", {
        "target_n": 128, "strategy": "power_analysis", "rationale": "Two groups of 64 give 80% power for d = 0.5.", "effect_size": 0.5,
        "effect_size_type": "cohens_d", "alpha": 0.05, "power": 0.8, "test_type": "t-test"}, True),
    # Bayesian tests, and what a Bayes factor means
    "api/bayesian/ttest/": ("post", "/api/bayesian/ttest/", {"test_type": "two_sample", "data": LOW, "data2": MIDDLE}, True),
    "api/bayesian/anova/": ("post", "/api/bayesian/anova/", {"groups": [LOW, MIDDLE, HIGH], "group_names": ["a", "b", "c"]}, True),
    "api/bayesian/correlation/": ("post", "/api/bayesian/correlation/", {"x": LOW, "y": MIDDLE}, True),
    "api/bayesian/interpret/": ("post", "/api/bayesian/interpret/", {"bf10": 4.2}, True),
    "api/bayesian/priors/": ("get", "/api/bayesian/priors/", None, True),
    # the p-curve of a set of printed results
    "api/pcurve/analyze/": ("post", "/api/pcurve/analyze/", {"studies": PRINTED}, True),
    "api/pcurve/parse/": ("post", "/api/pcurve/parse/", {"input_string": "t(28) = 2.45"}, True),
    "api/pcurve/visualize/": ("post", "/api/pcurve/visualize/", {"p_values": P_VALUES}, True),
    # a correction for several tests, and the normality of a column before and after a transformation
    "api/multiplicity/correct/": ("post", "/api/multiplicity/correct/", {
        "p_values": [0.001, 0.012, 0.03, 0.2], "method": "holm", "alpha": 0.05}, False),
    "api/guardian/transformation/suggest/": ("post", "/api/guardian/transformation/suggest/", {
        "data": SKEWED, "violation_type": "normality"}, False),
    "api/guardian/transformation/validate/": ("post", "/api/guardian/transformation/validate/", {
        "original_data": SKEWED, "transformed_data": LOGGED}, False),
    # causal graphs, propensity scores, treatment effects, mediation and difference in differences: the class views
    "api/causal/dag/create/": ("post", "/api/causal/dag/create/", {"edges": EDGES, "exposure": "t", "outcome": "y"}, True),
    "api/causal/dag/analyze/": ("post", "/api/causal/dag/analyze/", {"dag": DAG, "exposure": "t", "outcome": "y"}, True),
    "api/causal/adjustment/": ("post", "/api/causal/adjustment/", {"dag": DAG, "exposure": "t", "outcome": "y"}, True),
    "api/causal/propensity/": ("post", "/api/causal/propensity/", ADJUSTED, True),
    "api/causal/match/": ("post", "/api/causal/match/", EFFECT, True),
    "api/causal/effect/": ("post", "/api/causal/effect/", EFFECT, True),
    "api/causal/sensitivity/": ("post", "/api/causal/sensitivity/", EFFECT, True),
    "api/causal/mediation/baron-kenny/": ("post", "/api/causal/mediation/baron-kenny/", {**MEDIATION, "n_bootstrap": 200}, True),
    "api/causal/mediation/sensitivity/": ("post", "/api/causal/mediation/sensitivity/", MEDIATION, True),
    "api/causal/mediation/multiple/": ("post", "/api/causal/mediation/multiple/", MEDIATORS, True),
    "api/causal/did/": ("post", "/api/causal/did/", {
        "data": PANEL, "outcome": "y", "treatment_group": "treated", "post_period": "post"}, True),
    "api/causal/did/event-study/": ("post", "/api/causal/did/event-study/", {
        "data": PANEL, "outcome": "y", "treatment_group": "treated", "time_var": "period", "treatment_time": 5}, True),
    "api/causal/did/parallel-trends/": ("post", "/api/causal/did/parallel-trends/", {
        "data": PANEL, "outcome": "y", "treatment_group": "treated", "post_period": "post", "time_var": "period"}, True),
    "api/causal/did/staggered/": ("post", "/api/causal/did/staggered/", {
        "data": PANEL, "outcome": "y", "unit_var": "unit", "time_var": "period", "treatment_time_var": "adopted",
        "control_group": "not_yet_treated"}, True),
    # the same analyses through the function views, which read other names. The event study reads the 0/1 column
    # of the treated units under "unit", and the test of the trends reads the 0/1 column of the later periods
    # under "treatment_time".
    "api/v1/core/causal/dag/create/": ("post", "/api/v1/core/causal/dag/create/", {"edges": EDGES, "treatment": "t", "outcome": "y"}, False),
    "api/v1/core/causal/dag/analyze/": ("post", "/api/v1/core/causal/dag/analyze/", {"edges": EDGES, "treatment": "t", "outcome": "y"}, False),
    "api/v1/core/causal/adjustment/": ("post", "/api/v1/core/causal/adjustment/", {"edges": EDGES, "treatment": "t", "outcome": "y"}, False),
    "api/v1/core/causal/propensity/": ("post", "/api/v1/core/causal/propensity/", ADJUSTED, False),
    "api/v1/core/causal/match/": ("post", "/api/v1/core/causal/match/", ADJUSTED, False),
    "api/v1/core/causal/effect/": ("post", "/api/v1/core/causal/effect/", EFFECT, False),
    "api/v1/core/causal/sensitivity/": ("post", "/api/v1/core/causal/sensitivity/", EFFECT, False),
    "api/v1/core/causal/mediation/baron-kenny/": ("post", "/api/v1/core/causal/mediation/baron-kenny/", {
        **MEDIATION, "n_bootstrap": 200}, False),
    "api/v1/core/causal/mediation/causal/": ("post", "/api/v1/core/causal/mediation/causal/", {**MEDIATION, "n_simulations": 200}, False),
    "api/v1/core/causal/mediation/sensitivity/": ("post", "/api/v1/core/causal/mediation/sensitivity/", MEDIATION, False),
    "api/v1/core/causal/mediation/multiple/": ("post", "/api/v1/core/causal/mediation/multiple/", MEDIATORS, False),
    "api/v1/core/causal/did/": ("post", "/api/v1/core/causal/did/", {
        "data": PANEL, "outcome": "y", "treatment": "treated", "post": "post"}, False),
    "api/v1/core/causal/did/event-study/": ("post", "/api/v1/core/causal/did/event-study/", {
        "data": PANEL, "outcome": "y", "unit": "treated", "time": "period", "event_time": 5}, False),
    "api/v1/core/causal/did/parallel-trends/": ("post", "/api/v1/core/causal/did/parallel-trends/", {
        "data": PANEL, "outcome": "y", "treatment": "treated", "time": "period", "treatment_time": "post"}, False),
    "api/v1/core/causal/did/staggered/": ("post", "/api/v1/core/causal/did/staggered/", {
        "data": PANEL, "outcome": "y", "unit": "unit", "time": "period", "treatment_time": "adopted"}, False),
    # mixed models and the intraclass correlation
    "api/mixed/lmm/random-effects/": ("post", "/api/mixed/lmm/random-effects/", MIXED_MODEL, True),
    "api/v1/core/mixed/icc/": ("post", "/api/v1/core/mixed/icc/", {"data": RATINGS, "icc_type": "ICC(2,1)"}, False),
    "api/v1/core/mixed/lmm/fit/": ("post", "/api/v1/core/mixed/lmm/fit/", MIXED_MODEL, False),
    "api/v1/core/mixed/lmm/compare/": ("post", "/api/v1/core/mixed/lmm/compare/", {
        "data": CLUSTERED, "model1": {"name": "with_x", "outcome": "y", "grouping_var": "g", "fixed_effects": ["x"]},
        "model2": {"name": "with_x_and_z", "outcome": "y", "grouping_var": "g", "fixed_effects": ["x", "z"]}}, False),
    "api/v1/core/mixed/lmm/diagnostics/": ("post", "/api/v1/core/mixed/lmm/diagnostics/", MIXED_MODEL, False),
    "api/v1/core/mixed/lmm/random-effects/": ("post", "/api/v1/core/mixed/lmm/random-effects/", MIXED_MODEL, False),
    # missing values: where they are, tests of their mechanism, imputations
    "api/v1/missing-data/detect/": ("post", "/api/v1/missing-data/detect/", {"data": WITH_GAPS}, False),
    "api/v1/missing-data/little-test/": ("post", "/api/v1/missing-data/little-test/", {"data": WITH_GAPS}, False),
    "api/v1/missing-data/visualize/": ("post", "/api/v1/missing-data/visualize/", {"data": WITH_GAPS}, False),
    "api/v1/missing-data/impute/": ("post", "/api/v1/missing-data/impute/", {"data": WITH_GAPS, "method": "mean"}, False),
    "api/v1/missing-data/knn/": ("post", "/api/v1/missing-data/knn/", {"data": WITH_GAPS, "n_neighbors": 3}, False),
    "api/v1/missing-data/em/": ("post", "/api/v1/missing-data/em/", {"data": WITH_GAPS, "max_iter": 50}, False),
    "api/v1/missing-data/multiple-imputation/": ("post", "/api/v1/missing-data/multiple-imputation/", {
        "data": WITH_GAPS, "n_imputations": 3, "max_iter": 5, "random_state": 42}, False),
    "api/v1/missing-data/compare/": ("post", "/api/v1/missing-data/compare/", {"data": WITH_GAPS, "methods": ["mean", "median", "knn"]}, False),
    "api/v1/missing-data/info/": ("get", "/api/v1/missing-data/info/", None, False),
    # meta-analysis
    "api/v1/meta-analysis/": ("post", "/api/v1/meta-analysis/", {"studies": STUDIES, "model": "random", "method": "DL"}, False),
    "api/v1/meta-analysis/subgroup/": ("post", "/api/v1/meta-analysis/subgroup/", {"studies": STUDIES}, False),
    "api/v1/meta-analysis/sensitivity/": ("post", "/api/v1/meta-analysis/sensitivity/", {"studies": STUDIES, "model": "random"}, False),
    "api/v1/meta-analysis/publication-bias/": ("post", "/api/v1/meta-analysis/publication-bias/", {"studies": STUDIES}, False),
    "api/v1/meta-analysis/calculate-se/": ("post", "/api/v1/meta-analysis/calculate-se/", {
        "effect_type": "d", "effect_size": 0.5, "n1": 30, "n2": 30}, False),
    "api/v1/meta-analysis/convert-effect/": ("post", "/api/v1/meta-analysis/convert-effect/", {
        "value": 0.5, "from_type": "d", "to_type": "r", "n1": 30, "n2": 30}, False),
    # survival curves, and whether the data suit a factor analysis
    "api/v1/survival/kaplan-meier/": ("post", "/api/v1/survival/kaplan-meier/", {**SURVIVAL_BODY, "group_col": "arm"}, False),
    "api/v1/survival/availability/": ("get", "/api/v1/survival/availability/", None, False),
    "api/v1/factor/adequacy/": ("post", "/api/v1/factor/adequacy/", ITEMS_BODY, False),
    # tests of counts
    "api/v1/categorical/binomial/": ("post", "/api/v1/categorical/binomial/", {"successes": 7, "n": 10, "p": 0.5}, False),
    "api/v1/categorical/chi-square/goodness/": ("post", "/api/v1/categorical/chi-square/goodness/", {
        "observed": [10, 15, 20, 25], "expected": [12, 13, 22, 23]}, False),
    "api/v1/categorical/cochran-q/": ("post", "/api/v1/categorical/cochran-q/", {"data": YES_NO}, False),
    "api/v1/categorical/effect-sizes/": ("post", "/api/v1/categorical/effect-sizes/", {"contingency_table": TWO_BY_TWO}, False),
    "api/v1/categorical/g-test/": ("post", "/api/v1/categorical/g-test/", {"observed": TWO_BY_TWO}, False),
    "api/v1/categorical/mcnemar/": ("post", "/api/v1/categorical/mcnemar/", {"table": [[10, 5], [2, 20]]}, False),
    "api/v1/categorical/multinomial/": ("post", "/api/v1/categorical/multinomial/", {
        "observed": [10, 20, 30, 40], "expected_probs": [0.2, 0.3, 0.3, 0.2]}, False),
    # rank tests outside the registry
    "api/v1/nonparametric/effect-sizes/": ("post", "/api/v1/nonparametric/effect-sizes/", {
        "test_type": "mann_whitney", "data": {"group1": RISING[0], "group2": RISING[1]}}, False),
    "api/v1/nonparametric/jonckheere/": ("post", "/api/v1/nonparametric/jonckheere/", {"groups": RISING, "alternative": "increasing"}, False),
    "api/v1/nonparametric/mood/": ("post", "/api/v1/nonparametric/mood/", {"groups": RISING}, False),
    "api/v1/nonparametric/page/": ("post", "/api/v1/nonparametric/page/", {"data": ORDERED, "alternative": "increasing"}, False),
    "api/v1/nonparametric/post-hoc/": ("post", "/api/v1/nonparametric/post-hoc/", {"groups": RISING, "test_type": "dunn"}, False),
    # confidence intervals: computed from the request, and stored. The list of the stored ones comes in pages,
    # so that answer is an object: count, next, previous, results.
    "api/v1/confidence-intervals/calculate/mean/": ("post", f"{INTERVALS}/calculate/mean/", {
        "data": MEASUREMENTS, "confidence_level": 0.95}, False),
    "api/v1/confidence-intervals/calculate/proportion/": ("post", f"{INTERVALS}/calculate/proportion/", {
        "successes": 45, "trials": 100, "confidence_level": 0.95, "method": "wilson"}, False),
    "api/v1/confidence-intervals/calculate/bootstrap/": ("post", f"{INTERVALS}/calculate/bootstrap/", {
        "data": MEASUREMENTS, "confidence_level": 0.95, "n_iterations": 500, "method": "percentile", "random_state": 7}, False),
    "api/v1/confidence-intervals/calculate/compare/": ("post", f"{INTERVALS}/calculate/compare/", {
        "group1": FIRST, "group2": SECOND, "confidence_level": 0.95}, False),
    "api/v1/confidence-intervals/calculate/validate/": ("post", f"{INTERVALS}/calculate/validate/", {"data": MEASUREMENTS, "type": "mean"}, False),
    "api/v1/confidence-intervals/calculate/methods/": ("get", f"{INTERVALS}/calculate/methods/", None, False),
    "api/v1/confidence-intervals/results/": ("get", f"{INTERVALS}/results/", None, True),
    INTERVAL: ("get", lambda stored: f"{INTERVALS}/results/{stored['interval'].pk}/", None, True),
    # the fit of a distribution, and the capability of a process
    "api/v1/probability-distributions/fit/": ("post", "/api/v1/probability-distributions/fit/", {
        "data": MEASUREMENTS, "distribution_types": ["NORMAL"]}, False),
    "api/v1/probability-distributions/utilities/fit_distribution/": ("post", "/api/v1/probability-distributions/utilities/fit_distribution/", {
        "data": MEASUREMENTS, "distribution_types": ["NORMAL"]}, False),
    "api/v1/probability-distributions/process-capability/": ("post", "/api/v1/probability-distributions/process-capability/", {
        "data": MEASUREMENTS, "lsl": 9.0, "usl": 11.0}, False),
    "api/v1/probability-distributions/utilities/process_capability/": ("post", "/api/v1/probability-distributions/utilities/process_capability/", {
        "data": MEASUREMENTS, "lsl": 9.0, "usl": 11.0, "target": 10.0}, False),
    # quality control. Both quality levels of the sampling plan are in percent and above one: the service reads
    # a level of exactly 1 as a proportion.
    "api/v1/sqc-analysis/quick-control-chart/": ("post", "/api/v1/sqc-analysis/quick-control-chart/", {"measurements": MEASUREMENTS}, False),
    "api/v1/sqc-analysis/quick-capability/": ("post", "/api/v1/sqc-analysis/quick-capability/", {
        "measurements": MEASUREMENTS, "lower_spec_limit": 9.0, "upper_spec_limit": 11.0}, False),
    "api/v1/sqc-analysis/quick-msa/": ("post", "/api/v1/sqc-analysis/quick-msa/", {"msa_type": "gage_rr", "measurements": GAGE}, False),
    "api/v1/sqc-analysis/quick-sampling/": ("post", "/api/v1/sqc-analysis/quick-sampling/", {"lot_size": 1000, "aql": 2.0, "ltpd": 10.0}, False),
    # the analysis of covariance, the normality tests on request, and the one design of the ANOVA view that
    # has a route of its own
    "api/v1/stats/ancova/": ("post", "/api/v1/stats/ancova/", {"groups": GROUPS_3, "covariates": [COVARIATE]}, False),
    "api/v1/stats/normality/": ("post", "/api/v1/stats/normality/", {"data": MEASUREMENTS, "alpha": 0.05}, False),
    "api/v1/multivariate/manova/": ("post", "/api/v1/multivariate/manova/", MANOVA, False),
    # principal components: from the data of the request
    "api/v1/pca-analysis/quick/": ("post", f"{PCA}/quick/", {"data_matrix": FOUR_VARIABLES, "n_components": 2}, False),
    "api/v1/pca-analysis/interactive/": ("post", f"{PCA}/interactive/", {
        "pca_scores": SCORES, "loadings": LOADINGS[:2], "explained_variance_ratio": [0.8, 0.2], "visualization_type": "biplot"}, False),
    "api/v1/pca-analysis/gene-contribution/": ("post", f"{PCA}/gene-contribution/", {
        "loadings": LOADINGS, "feature_names": ["G1", "G2", "G3", "G4"], "n_top_genes": 3, "pc_index": 0}, False),
    "api/v1/pca-analysis/comparison/": ("post", f"{PCA}/comparison/", {
        "datasets": [{"name": "first", "data": FOUR_VARIABLES}, {"name": "second", "data": [row[::-1] for row in FOUR_VARIABLES]}]}, False),
    # principal components: of a stored project. The two lists come in pages, so each is an object. The route
    # that is named after a download answers with a JSON object, not with a file.
    PROJECT + "run_pca/": ("post", of_the_project("run_pca/"), {"n_components": 3}, True),
    PROJECT + "latest_result/": ("get", of_the_project("latest_result/"), None, True),
    "api/v1/pca-analysis/results/": ("get", f"{PCA}/results/", None, True),
    RESULT: ("get", of_the_result(), None, True),
    RESULT + "download_report/": ("get", of_the_result("download_report/"), None, True),
    RESULT + "visualization_data/": ("get", of_the_result("visualization_data/"), None, True),
    VISUALIZATIONS: ("get", of_the_result("visualizations/"), None, True),
    VISUALIZATION: ("get", of_the_visualization(), None, True),
}

# ---------------------------------------------------------------------------
# What was found: the routes without a request above
# ---------------------------------------------------------------------------

# No request was found that these routes answer with status 200 or 201. Each request here is answered with
# status 500, and an error carries no marker. {route: (method, path, body, signed_in, why)}
NOT_ANSWERED_HERE = {
    "api/power/calculate/": ("post", "/api/power/calculate/", {"test_type": "t-test", "effect_size": 0.5, "sample_size": 64, "alpha": 0.05}, True,
                             "the answer says 'Test type t-test not yet implemented': the serializer takes seven names of a test, and "
                             "the analyzer compares the name with the members of an enumeration, so it knows none of the seven"),
    "api/causal/mediation/causal/": ("post", "/api/causal/mediation/causal/", {**MEDIATION, "n_simulations": 200}, True,
                                     "the answer says that the service 'got an unexpected keyword argument': the view hands it the "
                                     "model of the treatment, which the service does not take"),
    "api/mixed/icc/": ("post", "/api/mixed/icc/", {"data": RATINGS, "icc_type": "ICC(2,1)"}, True,
                       "the handler imports two names that the package of the mixed models does not export"),
    "api/mixed/lmm/fit/": ("post", "/api/mixed/lmm/fit/", MIXED_MODEL, True,
                           "the handler imports two names that the package of the mixed models does not export"),
    "api/mixed/lmm/compare/": ("post", "/api/mixed/lmm/compare/", {
        "data": CLUSTERED, "outcome": "y", "grouping_var": "g", "model1_fixed_effects": ["x"], "model2_fixed_effects": ["x", "z"]}, True,
        "the answer holds the AIC and the BIC of two fits by restricted maximum likelihood, which are not numbers, and "
        "the JSON writer refuses them"),
    "api/mixed/lmm/diagnostics/": ("post", "/api/mixed/lmm/diagnostics/", MIXED_MODEL, True,
                                   "the answer holds the AIC and the BIC of a fit by restricted maximum likelihood, which are not "
                                   "numbers, and the JSON writer refuses them"),
    "api/v1/survival/tutorial/": ("post", "/api/v1/survival/tutorial/", {}, False,
                                  "the answer holds a number that is not finite, and the JSON writer refuses it; the route reads "
                                  "nothing from the request and draws its data with a fixed seed, so there is no other request"),
    "api/v1/factor/determine/": ("post", "/api/v1/factor/determine/", ITEMS_BODY, False,
                                 "the answer says \"'NoneType' object is not subscriptable\": no factor model can be fitted with "
                                 "the installed libraries, the service gives nothing back, and the view reads from it"),
    "api/v1/factor/efa/": ("post", "/api/v1/factor/efa/", {**ITEMS_BODY, "n_factors": 2}, False,
                           "the answer says \"'NoneType' object is not subscriptable\", for the same reason"),
}

# These routes answer with status 200 and the marker, and with no result: the members named here are null or
# empty. {route: (method, path, body, signed_in, the members without a result, why)}
ANSWERS_WITHOUT_A_RESULT = {
    "api/v1/survival/cox-regression/": ("post", "/api/v1/survival/cox-regression/", {**SURVIVAL_BODY, "covariate_cols": ["age", "treated"]}, False,
                                        ("results",),
                                        "the service reads the summary of the fitted model under a column name that the installed "
                                        "library does not use; the error is swallowed there, and the view sends the missing result as "
                                        "a success; no model is stored"),
    "api/v1/survival/predict/": ("post", "/api/v1/survival/predict/", {
        "model_id": NO_SUCH_MODEL, "data": [[50], [65]], "column_names": ["age"], "times": [5, 10, 20]}, False, ("results",),
        "no Cox model can be stored, because the route that fits one stores none; a model that is not stored is "
        "answered as a success without a result, not with status 404"),
    "api/v1/factor/transform/": ("post", "/api/v1/factor/transform/", {**ITEMS_BODY, "data": ITEMS[:5], "model_id": STORED_FACTOR_MODEL}, False,
                                 ("results",),
                                 "the model is a file of the repository, and the loader refuses its class; the error is swallowed, "
                                 "and the view sends the missing result as a success; the route that fits a model stores none"),
    "api/v1/stats/comparison/": ("post", "/api/v1/stats/comparison/", {"test_name": "t_test", "data": {"a": FIRST, "b": SECOND}}, False,
                                 ("high_precision", "standard_precision", "improvement"),
                                 "the view builds this object with three empty members and returns it; it computes nothing"),
    VISUALIZATION + "data/": ("get", of_the_visualization("data/"), None, True, ("data",),
                              "the answer holds the settings of the visualization and no data: the action knows four kinds of plot "
                              "by other names than the four kinds that the API stores"),
}

# This route answers with status 200 and a list. A list has no place for a key, so it carries no marker.
# {route: (method, path, body, signed_in, why)}
ANSWERS_WITH_A_LIST = {
    RESULT + "gene_contributions/": ("get", of_the_result("gene_contributions/"), None, True,
                                     "the action answers with the list of the contributions itself"),
}

WHAT_WAS_FOUND = (NOT_ANSWERED_HERE, ANSWERS_WITHOUT_A_RESULT, ANSWERS_WITH_A_LIST)


def empty(value):
    return value is None or value == {} or value == []


def tells_of_an_error(value):
    """True when a member named "error" holds something, or a member named "success" is false, at any depth."""
    if isinstance(value, dict):
        return bool(value.get("error")) or value.get("success") is False or any(tells_of_an_error(inner) for inner in value.values())
    return isinstance(value, list) and any(tells_of_an_error(inner) for inner in value)


class EveryMarkedRouteHasARequestTest(SimpleTestCase):
    def test_every_route_of_marked_is_in_exactly_one_of_the_four_dicts(self):
        dicts = (REQUESTS, *WHAT_WAS_FOUND)
        self.assertEqual(set().union(*dicts), set(MARKED))
        self.assertEqual(sum(len(routes) for routes in dicts), len(MARKED))            # no route stands in two
        # a route that moves into one of the three dicts, or out of one, changes these numbers
        self.assertEqual([len(routes) for routes in WHAT_WAS_FOUND], [9, 5, 1])
        # every route of MARKED is a route of the URL configuration
        self.assertEqual(set(MARKED) - {base(path) for path, _ in every_route()}, set())

    def test_every_request_has_its_four_parts_and_every_other_route_its_reason(self):
        for routes in (REQUESTS, *WHAT_WAS_FOUND):
            for route, (method, path, body, signed_in, *more) in routes.items():
                self.assertIn(method, ("get", "post"), route)
                self.assertTrue(callable(path) or path == "/" + route, route)          # a path without a key is the route itself
                self.assertTrue(body is None or isinstance(body, dict), route)
                self.assertIsInstance(signed_in, bool, route)
                self.assertEqual(len(more), {id(REQUESTS): 0, id(ANSWERS_WITHOUT_A_RESULT): 2}.get(id(routes), 1), route)
                self.assertTrue(all(more), route)


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class EveryMarkedRouteShowsTheMarkerTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="reader@example.invalid", email="reader@example.invalid")
        cls.stored = stored_objects(cls.user)

    def setUp(self):
        cache.clear()
        self.callbacks = {path: callback for path, callback in every_route() if path in MARKED}

    def _send(self, method, path, body, signed_in):
        """The answer of the server; an exception inside a view becomes the status 500 that a caller would get."""
        client = APIClient(raise_request_exception=False)
        if signed_in:
            client.force_authenticate(self.user)
        if method == "get":
            return client.get(path, body)
        return client.post(path, body, format="json")

    def _path(self, route, path):
        """The concrete path, which leads to this route and to no other."""
        path = path(self.stored) if callable(path) else path
        match = resolve(path)
        self.assertEqual(base(match.route.replace("^", "").replace("$", "")), route)
        self.assertIs(match.func, self.callbacks[route])
        return path

    def _marked_answer(self, route, method, path, body, signed_in):
        """The answer to the request, after the checks that hold for every successful answer of a marked route."""
        path = self._path(route, path)
        if signed_in:
            self.assertEqual(self._send(method, path, body, False).status_code, 401, "the route is open to everybody")
        response = self._send(method, path, body, signed_in)
        self.assertIn(response.status_code, (200, 201), response.content[:300])
        answer = response.json()
        self.assertIsInstance(answer, dict)
        self.assertIn("guardian", answer)
        marker = answer["guardian"]
        if MARKED[route] == WRITES_IT_ITSELF:
            # the four fields of the marker, and "passed": false for the Python client that is published
            self.assertEqual(set(marker), {"assessed", "status", "analysis", "message", "passed"})
            self.assertEqual(marker["status"], scope.NOT_ASSESSED)
            # the view names its analysis itself: the marker is the marker of that analysis, and that is no procedure
            self.assertEqual(marker, scope.not_assessed(marker["analysis"])["guardian"])
            self.assertFalse(scope.is_procedure(marker["analysis"]), marker["analysis"])
        else:
            self.assertEqual(marker, scope.not_assessed(MARKED[route])["guardian"])
        self.assertIs(marker["assessed"], False)
        self.assertIs(marker["passed"], False)
        for field in scope.GUARDIAN_FIELDS:
            self.assertNotIn(field, answer)
        self.assertGreater(len(answer), 1)                # more than the marker
        return answer

    def test_every_request_is_answered_with_a_result_and_the_marker(self):
        for route, (method, path, body, signed_in) in REQUESTS.items():
            with self.subTest(route=route):
                answer = self._marked_answer(route, method, path, body, signed_in)
                self.assertFalse(tells_of_an_error(answer), "the answer tells of an error")
                for name in ("results", "data"):
                    self.assertFalse(name in answer and empty(answer[name]), f"{name!r} is null or empty")

    def test_the_routes_that_are_not_answered_are_answered_with_status_500(self):
        for route, (method, path, body, signed_in, _) in NOT_ANSWERED_HERE.items():
            with self.subTest(route=route):
                path = self._path(route, path)
                if signed_in:
                    self.assertEqual(self._send(method, path, body, False).status_code, 401, "the route is open to everybody")
                response = self._send(method, path, body, signed_in)
                self.assertEqual(response.status_code, 500, "the route answers this request now: it gets a request in REQUESTS")
                self.assertNotIn(b'"guardian"', response.content)

    def test_the_list_of_known_issues_names_each_of_them(self):
        known = (Path(settings.BASE_DIR).parent / "KNOWN_ISSUES.md").read_text(encoding="utf-8")
        entry = known[known.index("### Nine routes outside Guardian's procedures answer with status 500"):]
        entry = entry[:entry.index("\n## ")]
        self.assertEqual(len(NOT_ANSWERED_HERE), 9)
        named = re.findall(r"`POST (/api/[a-z0-9/_-]+)`: |`POST (/api/[a-z0-9/_-]+)` and `POST (/api/[a-z0-9/_-]+)`: ", entry)
        self.assertEqual(sorted(path for found in named for path in found if path),
                         sorted(path for _method, path, _body, _signed_in, _why in NOT_ANSWERED_HERE.values()))

    def test_the_answers_without_a_result_carry_the_marker(self):
        for route, (method, path, body, signed_in, members, _) in ANSWERS_WITHOUT_A_RESULT.items():
            with self.subTest(route=route):
                answer = self._marked_answer(route, method, path, body, signed_in)
                for name in members:
                    self.assertTrue(empty(answer[name]), f"{name!r} holds a result now: the route gets a request in REQUESTS")

    def test_the_answer_that_is_a_list_carries_no_marker(self):
        for route, (method, path, body, signed_in, _) in ANSWERS_WITH_A_LIST.items():
            with self.subTest(route=route):
                path = self._path(route, path)
                self.assertEqual(self._send(method, path, body, False).status_code, 401, "the route is open to everybody")
                response = self._send(method, path, body, signed_in)
                self.assertEqual(response.status_code, 200, response.content[:300])
                answer = response.json()
                self.assertIsInstance(answer, list, "the route answers with an object now: it gets a request in REQUESTS")
                # the list holds a result, and nothing in it says that Guardian did not assess the analysis
                self.assertEqual([sorted(member) for member in answer],
                                 [["gene_name", "pc1_contribution", "pc2_contribution", "total_contribution"]])
                self.assertNotIn(b"guardian", response.content)
