"""Every route of the URL configuration is in one of four lists.

THE RULE BY WHICH A ROUTE IS SORTED. An analysis is a result that a reader could report in a paper,
as a finding or as a planning number, and that rests on assumptions about data.

1. ASSESSED BY GUARDIAN. Guardian's own routes, and the routes that compute a procedure of the
   Guardian registry (``core.guardian.procedures.REGISTRY``). ASKS_GUARDIAN holds those that put the
   request to Guardian themselves. NOT_YET holds those that compute a procedure of the registry and
   do not ask Guardian themselves yet: the page that calls one of them asks Guardian in a request of
   its own, and a caller of the API who wants the assessment sends that request too
   (``POST /api/guardian/check/``). Version 1.3.0 is not tagged while NOT_YET holds a route, unless
   KNOWN_ISSUES.md names every route in it; the fourth test below holds the second half of that.

2. THE DESIGN IS CHECKED BY GUARDIAN. ASKS_THE_DESIGN_CHECK holds the routes that fit a model
   which is not a procedure of the registry, and put the request to Guardian's design check before
   they fit it (``core.guardian.design_check``, asked through the bridge,
   ``api.v1.guardian_first.ask_about_a_design``). Under the key "guardian" their answers say two
   things, in this order: the design was checked by Guardian, with the outcome of each check; the
   model itself is not assessed. Today that is the route of the count models for RNA-seq counts,
   with the address of a job: no model is fitted inside a request, so a request that passes the
   design check becomes a job, and the address of the job answers with what Guardian said of the
   request and, when the job is done, with the results.

3. MARKED. The routes that answer with an analysis that is not a procedure of the registry: a
   power calculation, a factor analysis, a control chart, a ridge regression. Every result they
   return says "not assessed by Guardian" under the key "guardian" (``core.guardian.scope``).

4. NOT AN ANALYSIS. Everything else, each under the reason why it is not one: an account, an
   upload, advice in words, a probability read from a distribution, a random sample, a simulation,
   a lesson.

A route that is in none of the lists fails the first test, and so does a route that is in two. A
route that is added is sorted by the rule above, and written into the list it belongs to.

Eleven routes lead to two views that compute both kinds, by what the request names: the ANOVA view
(a one-way and a repeated-measures ANOVA are procedures; a two-way design and a MANOVA are not) and
the regression view (ordinary least squares is a procedure; the seven other kinds are not). They
stand in the first list, and they mark the answers of the other kind themselves. The route that is
named after MANOVA computes nothing else and stands in the third list.

A route of a DRF router exists a second time, with a format suffix; ``base`` sets the suffix aside,
so the lists hold each route once. The patterns of Django's administration are sorted by their
prefix, and so is the route that serves uploaded files, which exists only while the debug switch is
on (a test run has it off).
"""
import inspect
import json
import re
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import get_resolver
from rest_framework.test import APITestCase

from api.v1 import guardian_first
from core import api_views
from core.guardian import procedures, scope

RULE = ("An analysis is a result that a reader could report in a paper,\nas a finding or as a planning number, "
        "and that rests on assumptions about data.")

ASKS_GUARDIAN = {
    'api/guardian/check/',
    'api/guardian/detect/outliers/',
    'api/guardian/export/json/',
    'api/guardian/export/pdf/',
    'api/guardian/validate/normality/',
    'api/v1/autonomous/cascade/',
    'api/v1/categorical/fishers/',
    'api/v1/nonparametric/friedman/',
    'api/v1/nonparametric/kruskal-wallis/',
    'api/v1/nonparametric/mann-whitney/',
    'api/v1/nonparametric/sign/',
    'api/v1/nonparametric/wilcoxon/',
    'api/v1/verify/analyze/',
    'api/v1/verify/bundle/',
    'api/v1/verify/report/<uuid:run_id>/',
}
NOT_YET = {
    'api/v1/anova/repeated-measures/',
    'api/v1/categorical/chi-square/independence/',
    'api/v1/regression/',
    'api/v1/regression/lasso/',
    'api/v1/regression/linear/',
    'api/v1/regression/logistic/',
    'api/v1/regression/multiple/',
    'api/v1/regression/polynomial/',
    'api/v1/regression/ridge/',
    'api/v1/stats/anova/',
    'api/v1/stats/correlation/',
    'api/v1/stats/regression/',
    'api/v1/stats/ttest/',
}
ASKS_THE_DESIGN_CHECK = {
    'api/v1/genomics/count-models/',
    'api/v1/genomics/count-models/jobs/<str:job_id>/',
}
# Of these, the addresses of a job: they ask nothing themselves, and answer with what the request of the job was told.
THE_ADDRESS_OF_A_JOB = {
    'api/v1/genomics/count-models/jobs/<str:job_id>/': 'api/v1/genomics/count-models/',
}
MARKED = {
    'api/bayesian/anova/': '(writes it itself)',
    'api/bayesian/correlation/': '(writes it itself)',
    'api/bayesian/interpret/': 'bayes_factor',
    'api/bayesian/priors/': 'bayes_factor',
    'api/bayesian/ttest/': '(writes it itself)',
    'api/causal/adjustment/': 'causal_dag',
    'api/causal/dag/analyze/': 'causal_dag',
    'api/causal/dag/create/': 'causal_dag',
    'api/causal/did/': '(writes it itself)',
    'api/causal/did/event-study/': 'difference_in_differences',
    'api/causal/did/parallel-trends/': 'difference_in_differences',
    'api/causal/did/staggered/': 'difference_in_differences',
    'api/causal/effect/': '(writes it itself)',
    'api/causal/match/': '(writes it itself)',
    'api/causal/mediation/baron-kenny/': '(writes it itself)',
    'api/causal/mediation/causal/': 'mediation',
    'api/causal/mediation/multiple/': 'mediation',
    'api/causal/mediation/sensitivity/': 'mediation',
    'api/causal/propensity/': '(writes it itself)',
    'api/causal/sensitivity/': 'treatment_effect',
    'api/guardian/transformation/suggest/': 'normality_test',
    'api/guardian/transformation/validate/': 'normality_test',
    'api/mixed/icc/': '(writes it itself)',
    'api/mixed/lmm/compare/': '(writes it itself)',
    'api/mixed/lmm/diagnostics/': '(writes it itself)',
    'api/mixed/lmm/fit/': '(writes it itself)',
    'api/mixed/lmm/random-effects/': '(writes it itself)',
    'api/multiplicity/correct/': 'multiplicity_correction',
    'api/pcurve/analyze/': 'p_curve',
    'api/pcurve/parse/': 'p_curve',
    'api/pcurve/visualize/': 'p_curve',
    'api/power/calculate/': 'power_analysis',
    'api/preregistration/sample-size/': 'power_analysis',
    'api/v1/categorical/binomial/': 'binomial_test',
    'api/v1/categorical/chi-square/goodness/': 'goodness_of_fit_test',
    'api/v1/categorical/cochran-q/': 'cochran_q_test',
    'api/v1/categorical/effect-sizes/': 'effect_size',
    'api/v1/categorical/g-test/': 'g_test',
    'api/v1/categorical/mcnemar/': 'mcnemar_test',
    'api/v1/categorical/multinomial/': 'multinomial_test',
    'api/v1/confidence-intervals/calculate/bootstrap/': 'confidence_interval',
    'api/v1/confidence-intervals/calculate/compare/': 'confidence_interval',
    'api/v1/confidence-intervals/calculate/mean/': 'confidence_interval',
    'api/v1/confidence-intervals/calculate/methods/': 'confidence_interval',
    'api/v1/confidence-intervals/calculate/proportion/': 'confidence_interval',
    'api/v1/confidence-intervals/calculate/validate/': 'confidence_interval',
    'api/v1/confidence-intervals/results/': 'confidence_interval',
    'api/v1/confidence-intervals/results/(?P<pk>[/.]+)/': 'confidence_interval',
    'api/v1/core/causal/adjustment/': 'causal_dag',
    'api/v1/core/causal/dag/analyze/': 'causal_dag',
    'api/v1/core/causal/dag/create/': 'causal_dag',
    'api/v1/core/causal/did/': 'difference_in_differences',
    'api/v1/core/causal/did/event-study/': 'difference_in_differences',
    'api/v1/core/causal/did/parallel-trends/': 'difference_in_differences',
    'api/v1/core/causal/did/staggered/': 'difference_in_differences',
    'api/v1/core/causal/effect/': 'treatment_effect',
    'api/v1/core/causal/match/': 'propensity_score',
    'api/v1/core/causal/mediation/baron-kenny/': 'mediation',
    'api/v1/core/causal/mediation/causal/': 'mediation',
    'api/v1/core/causal/mediation/multiple/': 'mediation',
    'api/v1/core/causal/mediation/sensitivity/': 'mediation',
    'api/v1/core/causal/propensity/': 'propensity_score',
    'api/v1/core/causal/sensitivity/': 'treatment_effect',
    'api/v1/core/mixed/icc/': 'intraclass_correlation',
    'api/v1/core/mixed/lmm/compare/': 'mixed_model',
    'api/v1/core/mixed/lmm/diagnostics/': 'mixed_model',
    'api/v1/core/mixed/lmm/fit/': 'mixed_model',
    'api/v1/core/mixed/lmm/random-effects/': 'mixed_model',
    'api/v1/factor/adequacy/': 'factor_analysis',
    'api/v1/factor/determine/': 'factor_analysis',
    'api/v1/factor/efa/': 'factor_analysis',
    'api/v1/factor/transform/': 'factor_analysis',
    'api/v1/meta-analysis/': 'meta_analysis',
    'api/v1/meta-analysis/calculate-se/': 'meta_analysis',
    'api/v1/meta-analysis/convert-effect/': 'meta_analysis',
    'api/v1/meta-analysis/publication-bias/': 'meta_analysis',
    'api/v1/meta-analysis/sensitivity/': 'meta_analysis',
    'api/v1/meta-analysis/subgroup/': 'meta_analysis',
    'api/v1/missing-data/compare/': 'missing_data',
    'api/v1/missing-data/detect/': 'missing_data',
    'api/v1/missing-data/em/': 'missing_data',
    'api/v1/missing-data/impute/': 'missing_data',
    'api/v1/missing-data/info/': 'missing_data',
    'api/v1/missing-data/knn/': 'missing_data',
    'api/v1/missing-data/little-test/': 'missing_data',
    'api/v1/missing-data/multiple-imputation/': 'missing_data',
    'api/v1/missing-data/visualize/': 'missing_data',
    'api/v1/multivariate/manova/': 'manova',
    'api/v1/nonparametric/effect-sizes/': 'effect_size',
    'api/v1/nonparametric/jonckheere/': 'jonckheere_terpstra_test',
    'api/v1/nonparametric/mood/': 'mood_median_test',
    'api/v1/nonparametric/page/': 'page_trend_test',
    'api/v1/nonparametric/post-hoc/': 'nonparametric_post_hoc',
    'api/v1/pca-analysis/comparison/': 'principal_component_analysis',
    'api/v1/pca-analysis/gene-contribution/': 'principal_component_analysis',
    'api/v1/pca-analysis/interactive/': 'principal_component_analysis',
    'api/v1/pca-analysis/projects/(?P<pk>[/.]+)/latest_result/': 'principal_component_analysis',
    'api/v1/pca-analysis/projects/(?P<pk>[/.]+)/run_pca/': 'principal_component_analysis',
    'api/v1/pca-analysis/quick/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/(?P<pk>[/.]+)/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/(?P<pk>[/.]+)/download_report/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/(?P<pk>[/.]+)/gene_contributions/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/(?P<pk>[/.]+)/visualization_data/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/(?P<result_pk>[/.]+)/visualizations/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/(?P<result_pk>[/.]+)/visualizations/(?P<pk>[/.]+)/': 'principal_component_analysis',
    'api/v1/pca-analysis/results/(?P<result_pk>[/.]+)/visualizations/(?P<pk>[/.]+)/data/': 'principal_component_analysis',
    'api/v1/power/allocation/': 'power_analysis',
    'api/v1/power/anova/': 'power_analysis',
    'api/v1/power/chi-square/': 'power_analysis',
    'api/v1/power/correlation/': 'power_analysis',
    'api/v1/power/curve/': 'power_analysis',
    'api/v1/power/curves/': 'power_analysis',
    'api/v1/power/effect-size/t-test/': 'power_analysis',
    'api/v1/power/mde/': 'power_analysis',
    'api/v1/power/nonparametric/': 'power_analysis',
    'api/v1/power/report/': 'power_analysis',
    'api/v1/power/sample-size/anova/': 'power_analysis',
    'api/v1/power/sample-size/chi-square/': 'power_analysis',
    'api/v1/power/sample-size/correlation/': 'power_analysis',
    'api/v1/power/sample-size/nonparametric/': 'power_analysis',
    'api/v1/power/sample-size/t-test/': 'power_analysis',
    'api/v1/power/sensitivity/': 'power_analysis',
    'api/v1/power/t-test/': 'power_analysis',
    'api/v1/probability-distributions/fit/': 'distribution_fit',
    'api/v1/probability-distributions/process-capability/': 'process_capability',
    'api/v1/probability-distributions/utilities/fit_distribution/': 'distribution_fit',
    'api/v1/probability-distributions/utilities/process_capability/': 'process_capability',
    'api/v1/sqc-analysis/quick-capability/': 'process_capability',
    'api/v1/sqc-analysis/quick-control-chart/': 'control_chart',
    'api/v1/sqc-analysis/quick-msa/': 'measurement_system_analysis',
    'api/v1/sqc-analysis/quick-sampling/': 'acceptance_sampling',
    'api/v1/stats/ancova/': 'ancova',
    'api/v1/stats/comparison/': 'precision_comparison',
    'api/v1/stats/normality/': 'normality_test',
    'api/v1/survival/availability/': 'survival',
    'api/v1/survival/cox-regression/': 'survival',
    'api/v1/survival/kaplan-meier/': 'survival',
    'api/v1/survival/predict/': 'survival',
    'api/v1/survival/tutorial/': 'survival',
}
NOT_AN_ANALYSIS = {
    'the site itself: the first page, the administration, the files, the description of the API, the health checks': [
        '',
        'api/guardian/health/',
        'api/v1/audit/health/',
        'api/v1/health/',
        'api/v1/schema/',
        'api/v1/schema/redoc/',
        'api/v1/schema/swagger/',
        'api/v1/sqs/health/',
        'api/v1/test/',
        'api/v1/validation/dashboard/',
    ],
    # and, by their prefixes, the 107 patterns of Django's administration ('admin/') and the route that
    # serves uploaded files while the debug switch is on ('media/')
    'accounts, organisations, licences, certificates, receipts and the audit trail': [
        'api/auth/login/',
        'api/auth/logout/',
        'api/auth/me/',
        'api/auth/register/',
        'api/auth/token/refresh/',
        'api/v1/audit/metrics/<str:metric_type>/',
        'api/v1/audit/record/',
        'api/v1/audit/summary/',
        'api/v1/certification/exam/start/',
        'api/v1/certification/exam/submit/',
        'api/v1/certification/levels/',
        'api/v1/certification/levels/<str:level_id>/',
        'api/v1/certification/my-certifications/',
        'api/v1/certification/verify/<str:certificate_id>/',
        'api/v1/licensing/create/',
        'api/v1/licensing/report/',
        'api/v1/licensing/tiers/',
        'api/v1/licensing/usage/',
        'api/v1/licensing/verify/',
        'api/v1/lti/config/',
        'api/v1/lti/deep-link/',
        'api/v1/lti/grade/',
        'api/v1/lti/jwks/',
        'api/v1/lti/launch/',
        'api/v1/lti/login/',
        'api/v1/lti/platforms/',
        'api/v1/marketplace/installed/',
        'api/v1/marketplace/plugins/',
        'api/v1/marketplace/plugins/<slug:plugin_slug>/',
        'api/v1/marketplace/plugins/<slug:plugin_slug>/config/',
        'api/v1/marketplace/plugins/<slug:plugin_slug>/execute/',
        'api/v1/marketplace/plugins/<slug:plugin_slug>/install/',
        'api/v1/marketplace/plugins/<slug:plugin_slug>/review/',
        'api/v1/platform/api-keys/',
        'api/v1/platform/api-keys/<uuid:key_id>/',
        'api/v1/platform/billing/',
        'api/v1/platform/billing/webhook/',
        'api/v1/platform/organizations/',
        'api/v1/platform/organizations/<slug:org_slug>/',
        'api/v1/platform/organizations/<slug:org_slug>/invite/',
        'api/v1/platform/organizations/<slug:org_slug>/members/',
        'api/v1/platform/organizations/<slug:org_slug>/members/<uuid:member_id>/role/',
        'api/v1/platform/permissions/',
        'api/v1/platform/projects/',
        'api/v1/platform/projects/<slug:project_slug>/',
        'api/v1/platform/tiers/',
        'api/v1/platform/usage/',
        'api/v1/privacy/consent/',
        'api/v1/privacy/erase/',
        'api/v1/privacy/export/',
        'api/v1/privacy/info/',
        'api/v1/receipt/<uuid:receipt_id>/download/',
        'api/v1/receipt/issue/',
        'api/v1/receipt/jwks/',
        'api/v1/receipt/verify/<uuid:receipt_id>/',
        'api/v1/sso/callback/',
        'api/v1/sso/config/',
        'api/v1/sso/login/',
        'api/v1/sso/providers/',
        'api/v1/sso/validate/',
    ],
    'advice in words: a recommendation, a plan, a translation of a result; none is a result': [
        'api/guardian/requirements/',
        'api/guardian/requirements/<str:test_type>/',
        'api/v1/ai-advisor/analysis-plan/',
        'api/v1/ai-advisor/apa-report/',
        'api/v1/ai-advisor/assumption-guidance/',
        'api/v1/ai-advisor/chat/',
        'api/v1/ai-advisor/conversation/<str:conversation_id>/',
        'api/v1/ai-advisor/enhanced-chat/',
        'api/v1/ai-advisor/interpret/',
        'api/v1/ai-advisor/methods-section/',
        'api/v1/ai-advisor/parse-query/',
        'api/v1/ai-advisor/quick-recommend/',
        'api/v1/ai-advisor/status/',
        'api/v1/autonomous/followup/',
        'api/v1/autonomous/next-step/',
        'api/v1/autonomous/profile/',
        'api/v1/autonomous/translate/',
    ],
    'a route that analyses nothing in this version: the server cannot read a question, and every request is answered 501': [
        'api/v1/autonomous/query/',
    ],
    'data in and out: uploads, imports, a transformed column, exported code, stored projects and their records': [
        'api/guardian/transformation/apply/',
        'api/guardian/transformation/export-code/',
        'api/v1/confidence-intervals/data/',
        'api/v1/confidence-intervals/data/(?P<pk>[/.]+)/',
        'api/v1/confidence-intervals/projects/',
        'api/v1/confidence-intervals/projects/(?P<pk>[/.]+)/',
        'api/v1/confidence-intervals/resources/',
        'api/v1/confidence-intervals/resources/(?P<pk>[/.]+)/',
        'api/v1/data/import/',
        'api/v1/data/supported-formats/',
        'api/v1/data/universal-import/',
        'api/v1/pca-analysis/projects/',
        'api/v1/pca-analysis/projects/(?P<pk>[/.]+)/',
        'api/v1/pca-analysis/projects/(?P<project_pk>[/.]+)/genes/',
        'api/v1/pca-analysis/projects/(?P<project_pk>[/.]+)/genes/(?P<pk>[/.]+)/',
        'api/v1/pca-analysis/projects/(?P<project_pk>[/.]+)/groups/',
        'api/v1/pca-analysis/projects/(?P<project_pk>[/.]+)/groups/(?P<pk>[/.]+)/',
        'api/v1/pca-analysis/projects/(?P<project_pk>[/.]+)/samples/',
        'api/v1/pca-analysis/projects/(?P<project_pk>[/.]+)/samples/(?P<pk>[/.]+)/',
        'api/v1/pca-analysis/projects/create_demo/',
        'api/v1/pca-analysis/projects/upload_data/',
        'api/v1/probability-distributions/create/',
        'api/v1/probability-distributions/distributions/',
        'api/v1/probability-distributions/distributions/(?P<pk>[/.]+)/',
        'api/v1/probability-distributions/projects/',
        'api/v1/probability-distributions/projects/(?P<pk>[/.]+)/',
        'api/v1/probability-distributions/projects/(?P<pk>[/.]+)/duplicate/',
    ],
    'the manuscript check: it reads a text and compares reported numbers with each other; it holds no data': [
        'api/v1/journal/analytics/comparison/',
        'api/v1/journal/analytics/issues/',
        'api/v1/journal/analytics/overview/',
        'api/v1/journal/analytics/trends/',
        'api/v1/manuscript/analyze/',
        'api/v1/manuscript/batch-status/<str:batch_id>/',
        'api/v1/manuscript/batch-submit/',
        'api/v1/manuscript/claims/',
        'api/v1/manuscript/consistency/',
        'api/v1/manuscript/journal/submit/',
        'api/v1/manuscript/parse/',
        'api/v1/manuscript/report/<uuid:submission_id>/',
        'api/v1/sqs/analyze-text/',
        'api/v1/sqs/analyze/',
        'api/v1/sqs/categories/',
        'api/v1/sqs/fields/',
        'api/v1/sqs/quick-check/',
        'api/v1/sqs/rules/',
    ],
    'probability calculators, random samples and simulations': [
        'api/v1/confidence-intervals/simulations/',
        'api/v1/confidence-intervals/simulations/(?P<pk>[/.]+)/',
        'api/v1/pca-analysis/demo/',
        'api/v1/pca-analysis/simulation/',
        'api/v1/probability-distributions/approximations/',
        'api/v1/probability-distributions/calculate/',
        'api/v1/probability-distributions/distributions/(?P<pk>[/.]+)/calculate_cdf/',
        'api/v1/probability-distributions/distributions/(?P<pk>[/.]+)/calculate_pmf_pdf/',
        'api/v1/probability-distributions/distributions/(?P<pk>[/.]+)/calculate_probability/',
        'api/v1/probability-distributions/distributions/(?P<pk>[/.]+)/generate_random_sample/',
        'api/v1/probability-distributions/examples/',
        'api/v1/probability-distributions/poisson-process/',
        'api/v1/probability-distributions/sample/',
        'api/v1/probability-distributions/utilities/binomial_approximation/',
        'api/v1/probability-distributions/utilities/clinical_trial_simulation/',
        'api/v1/probability-distributions/utilities/poisson_process/',
        'api/v1/sqc-analysis/demo/',
        'api/v1/sqc-analysis/simulation/',
    ],
    'descriptive statistics: values that describe the data and rest on no assumption about them': [
        'api/v1/stats/descriptive/',
    ],
    'lessons, examples, lists of what a module offers': [
        'api/v1/confidence-intervals/',
        'api/v1/doe-analysis/examples/',
        'api/v1/factor/availability/',
        'api/v1/factor/tutorial/',
        'api/v1/pca-analysis/',
        'api/v1/power/info/',
        'api/v1/probability-distributions/',
        'api/workflow/',
    ],
    'the steps of a workflow and the forms of a preregistration': [
        'api/preregistration/create/',
        'api/preregistration/hypothesis/',
        'api/preregistration/templates/',
        'api/preregistration/templates/<str:template_name>/',
        'api/workflow/context/',
        'api/workflow/navigation/actions/(?P<workflow_id>[/]+)/(?P<step_id>[/]+)/',
        'api/workflow/navigation/decide/',
        'api/workflow/navigation/initialize/',
        'api/workflow/navigation/load/(?P<workflow_id>[/]+)/(?P<state_id>[/]+)/',
        'api/workflow/navigation/navigate/',
        'api/workflow/navigation/recommendations/',
        'api/workflow/navigation/save/',
        'api/workflow/navigation/validate/',
        'api/workflow/quick/initialize/<str:workflow_id>/',
        'api/workflow/quick/navigate/<str:workflow_id>/<str:step_id>/',
    ],
}


def every_route():
    """(path, callback) for every route of the URL configuration; the path without the anchors of its patterns."""
    found = []

    def walk(patterns, prefix):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            else:
                found.append(((prefix + str(pattern.pattern)).replace("^", "").replace("$", ""), pattern.callback))

    walk(get_resolver().url_patterns, "")
    return found


def base(path):
    """The route without the format suffix a DRF router adds to a second copy of it."""
    return re.sub(r"\\\.\(\?P<format>\[a-z0-9\]\+\)/\?", "/", path).replace("<drf_format_suffix:format>", "")


def writes_the_marker_itself(callback):
    """One of the thirteen views of core.api_views that call the helper in their own code."""
    view = getattr(callback, "view_class", None)
    return bool(view) and view.__module__ == api_views.__name__ and "_result_marked_not_assessed(" in inspect.getsource(view)


ASSESSED = ASKS_GUARDIAN | NOT_YET
NOT_ANALYSES = {path for paths in NOT_AN_ANALYSIS.values() for path in paths}
ONE_DESIGN_OUTSIDE_THE_REGISTRY = "api/v1/multivariate/manova/"


BY_PREFIX = ("admin/", "media/")


def not_an_analysis(path):
    return path in NOT_ANALYSES or path.startswith(BY_PREFIX)


class EveryRouteIsSortedTest(SimpleTestCase):
    def test_every_route_is_in_exactly_one_list(self):
        routes = sorted({base(path) for path, _ in every_route()})
        nowhere = [path for path in routes if path not in ASSESSED and path not in ASKS_THE_DESIGN_CHECK and path not in MARKED
                   and not not_an_analysis(path)]
        self.assertEqual(nowhere, [], "sort these routes by the rule at the top of this file")
        twice = [path for path in routes
                 if (path in ASSESSED) + (path in ASKS_THE_DESIGN_CHECK) + (path in MARKED) + not_an_analysis(path) > 1]
        self.assertEqual(twice, [])
        self.assertEqual(ASKS_GUARDIAN & NOT_YET, set())
        # no list names a route that does not exist
        listed = ASSESSED | ASKS_THE_DESIGN_CHECK | set(MARKED) | NOT_ANALYSES
        self.assertEqual(sorted(listed - set(routes)), [])
        # a reason holds no route twice, and no route stands under two reasons
        self.assertEqual(sum(len(paths) for paths in NOT_AN_ANALYSIS.values()), len(NOT_ANALYSES))
        admin = [path for path in routes if path.startswith("admin/")]
        files = [path for path in routes if path.startswith("media/")]
        self.assertLessEqual(len(files), 1)
        self.assertEqual((len(every_route()) - len(files), len(routes) - len(files), len(ASKS_GUARDIAN), len(NOT_YET),
                          len(ASKS_THE_DESIGN_CHECK), len(MARKED), len(NOT_ANALYSES), len(admin)), (507, 452, 15, 13, 2, 140, 175, 107))
        self.assertEqual(len(ASSESSED) + len(ASKS_THE_DESIGN_CHECK) + len(MARKED) + len(NOT_ANALYSES) + len(admin), 452)

    def test_the_routes_of_the_design_check_ask_it_through_the_bridge_and_carry_no_marker(self):
        found = {base(path): callback for path, callback in every_route() if base(path) in ASKS_THE_DESIGN_CHECK}
        self.assertEqual(set(found), ASKS_THE_DESIGN_CHECK)
        asking = {}
        self.assertEqual(set(THE_ADDRESS_OF_A_JOB) | set(THE_ADDRESS_OF_A_JOB.values()), ASKS_THE_DESIGN_CHECK)
        for path, of in THE_ADDRESS_OF_A_JOB.items():
            # the address of a job asks nothing: it gives again what its request was answered, Guardian's two statements among it
            callback = found.pop(path)
            module = inspect.getmodule(callback.cls)
            self.assertIs(module, inspect.getmodule(found[of].cls))
            source = inspect.getsource(module)
            view = source[source.index(f"def {callback.cls.__name__}(request"):]
            self.assertNotIn("ask_about_a_design", view)
            self.assertIn("count_model_jobs.answer_of(job)", view)
            self.assertIn('"guardian"', inspect.getsource(module.count_model_jobs.create))
            self.assertIsNone(scope.marked_analysis(callback), path)
        for path, callback in found.items():
            module = inspect.getmodule(callback.cls)           # a function view: the module that defines the function
            self.assertIs(module.ask_about_a_design, guardian_first.ask_about_a_design, path)
            source = inspect.getsource(module)
            view = source[source.index(f"def {callback.cls.__name__}(request"):]
            view = view[:view.index("\n\n\n")] if "\n\n\n" in view else view
            self.assertEqual(view.count("ask_about_a_design(read)"), 1, path)
            asking[str(Path(module.__file__).relative_to(settings.BASE_DIR))] = 1
            # what such a route fits is no procedure of the registry, and its answers are not those of a marked route
            self.assertIsNone(scope.marked_analysis(callback), path)
            self.assertNotIn("not_assessed_view", source[max(0, source.index(view) - 200):source.index(view)])
        # no other code of the server asks it: a route that does is sorted into this list
        calls = {}
        for file in sorted(Path(settings.BASE_DIR).rglob("*.py")):
            relative = file.relative_to(settings.BASE_DIR)
            if relative.parts[0] in ("tests", "staticfiles", "media") or "tests" in relative.parts:
                continue
            count = file.read_text(encoding="utf-8").count("ask_about_a_design(")
            if count:
                calls[str(relative)] = count
        self.assertEqual(calls, {"api/v1/guardian_first.py": 1, **asking})     # the bridge defines it, and each such route calls it once
        # the bridge leads to Guardian's one function, and the registry holds no count model
        self.assertIn("return design_check.check_the_design(request)", inspect.getsource(guardian_first.ask_about_a_design))
        self.assertFalse(scope.is_procedure("count_model"))

    def test_the_marked_routes_carry_the_marker_and_no_other_route_does(self):
        for path, callback in every_route():
            carried = scope.marked_analysis(callback) or ("(writes it itself)" if writes_the_marker_itself(callback) else None)
            if base(path) == ONE_DESIGN_OUTSIDE_THE_REGISTRY:
                self.assertIsNone(carried)
                self.assertEqual(callback.view_initkwargs, {"route_anova_type": "manova"})
                self.assertEqual(scope.other_analyses(callback)["manova"], MARKED[base(path)])
            elif base(path) in MARKED:
                self.assertEqual(carried, MARKED[base(path)], path)
                self.assertFalse(scope.is_procedure(carried), (path, carried))
            else:
                self.assertIsNone(carried, path)
        # the views that write the marker themselves are the thirteen that did before
        self.assertEqual(sum(1 for analysis in MARKED.values() if analysis == "(writes it itself)"), 13)

    def test_the_two_views_of_both_kinds(self):
        both = {base(path): scope.other_analyses(callback) for path, callback in every_route() if scope.other_analyses(callback)}
        anova = {"two_way": "two_way_anova", "manova": "manova"}
        regression = {kind: f"{kind}_regression" for kind in ("polynomial", "logistic", "ridge", "lasso", "robust", "quantile", "stepwise")}
        self.assertEqual(both, {
            "api/v1/stats/anova/": anova, "api/v1/anova/repeated-measures/": anova, "api/v1/multivariate/manova/": anova,
            "api/v1/stats/regression/": regression, "api/v1/regression/": regression, "api/v1/regression/linear/": regression,
            "api/v1/regression/multiple/": regression, "api/v1/regression/polynomial/": regression,
            "api/v1/regression/logistic/": regression, "api/v1/regression/ridge/": regression, "api/v1/regression/lasso/": regression,
        })
        # each stands in the first list, but for the route that is named after the design outside the registry
        self.assertEqual({path for path in both if path not in NOT_YET}, {ONE_DESIGN_OUTSIDE_THE_REGISTRY})
        # what they compute and do not mark is a procedure of the registry
        for name in ("one_way_anova", "repeated_measures_anova", "linear_regression"):
            self.assertIn(name, procedures.REGISTRY)
        for analysis in list(anova.values()) + list(regression.values()):
            self.assertFalse(scope.is_procedure(analysis), analysis)

    def test_a_view_of_both_kinds_cannot_name_a_procedure_as_its_other_kind(self):
        for key in procedures.REGISTRY:
            with self.assertRaisesRegex(ValueError, "is a procedure of the Guardian registry"):
                type("View", (scope.MarksItsOtherAnalysesMixin,), {"guardian_other_analyses": {"named": key}})
        with self.assertRaisesRegex(ValueError, "the marker needs the name of the analysis"):
            type("View", (scope.MarksItsOtherAnalysesMixin,), {"guardian_other_analyses": {"named": ""}})
        # a class that names analyses outside the registry is made, and says what a request names
        view = type("View", (scope.MarksItsOtherAnalysesMixin,), {"guardian_other_analyses": {"named": "two_way_anova"}})
        with self.assertRaises(NotImplementedError):
            view().guardian_named(None)

    def test_known_issues_names_every_route_that_does_not_ask_guardian_itself_yet(self):
        # the condition under which version 1.3.0 may be tagged while NOT_YET holds a route
        text = (Path(settings.BASE_DIR).parent / "KNOWN_ISSUES.md").read_text(encoding="utf-8")
        entry = text[text.index("### Routes that compute a procedure of the registry and do not ask Guardian themselves"):]
        where = entry[entry.index("- **Where:**"):entry.index("- **What happens:**")]
        self.assertIn(f"- **Where:** {len(NOT_YET)} routes:", where)
        self.assertEqual(set(re.findall(r"`POST /(api/[^`]+)`", where)), NOT_YET)
        self.assertEqual(len(re.findall(r"`POST /", where)), len(NOT_YET))

    def test_the_rule_stands_at_the_top_of_this_file(self):
        self.assertIn(RULE, __doc__)
        for name in ("ASKS_GUARDIAN", "NOT_YET", "ASKS_THE_DESIGN_CHECK", "MARKED", "NOT AN ANALYSIS"):
            self.assertIn(name, __doc__)


GROUPS_3 = [[1.0, 2.0, 3.0, 4.0, 5.0, 6.0], [2.0, 3.0, 4.0, 5.0, 6.0, 7.0], [5.0, 6.0, 7.0, 8.0, 9.0, 10.0]]
GROUPS_4 = [[1.0, 2.0, 3.0, 4.0], [2.0, 3.0, 4.0, 5.0], [3.0, 4.0, 5.0, 6.0], [4.0, 5.0, 6.0, 7.0]]
GROUPS_RM = [[12.0, 9.0, 14.0, 11.0, 13.0, 10.0], [14.0, 10.0, 13.0, 12.0, 16.0, 11.0], [18.0, 13.0, 17.0, 15.0, 20.0, 14.0]]
TWO_WAY = {"anova_type": "two_way", "groups": GROUPS_4, "factor1_levels": ["a", "b"], "factor2_levels": ["x", "y"]}
MANOVA = {"anova_type": "manova", "groups": GROUPS_3, "dependent_variables": [
    [12.0, 9.0, 14.0, 11.0, 13.0, 10.0, 15.0, 12.0, 16.0, 13.0, 17.0, 14.0, 18.0, 15.0, 19.0, 16.0, 20.0, 17.0],
    [5.0, 7.0, 6.0, 8.0, 5.0, 9.0, 7.0, 6.0, 9.0, 8.0, 7.0, 10.0, 8.0, 11.0, 9.0, 12.0, 10.0, 13.0]]}
X_1D = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
Y = [2.1, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1, 18.0, 20.2, 22.1, 23.9]
X_2D = [[v, v * v] for v in X_1D]
REGRESSIONS = {
    "simple_linear": {"X": X_1D, "y": Y}, "multiple_linear": {"X": X_2D, "y": Y},
    "polynomial": {"X": X_1D, "y": Y, "parameters": {"degree": 2}}, "ridge": {"X": X_1D, "y": Y}, "lasso": {"X": X_1D, "y": Y},
    "robust": {"X": X_1D, "y": Y}, "quantile": {"X": X_1D, "y": Y, "parameters": {"quantile": 0.5}}, "stepwise": {"X": X_2D, "y": Y},
}


@override_settings(SECURE_SSL_REDIRECT=False)
class AnAnswerOfTheOtherKindIsMarkedTest(APITestCase):
    """What the two views of both kinds answer, as a caller of the API sees it."""

    def setUp(self):
        cache.clear()

    def _post(self, path, body):
        response = self.client.post(path, body, format="json")
        return response.status_code, response.json()

    def test_an_anova_of_the_registry_carries_no_marker_and_a_design_outside_it_does(self):
        for body in ({"anova_type": "one_way", "groups": GROUPS_3}, {"groups": GROUPS_3},
                     {"anova_type": "repeated_measures", "groups": GROUPS_RM}):
            status, answer = self._post("/api/v1/stats/anova/", body)
            self.assertEqual(status, 200, answer)
            self.assertNotIn("guardian", answer)
        status, answer = self._post("/api/v1/anova/repeated-measures/", {"anova_type": "repeated_measures", "groups": GROUPS_RM})
        self.assertEqual(status, 200, answer)
        self.assertNotIn("guardian", answer)
        for path, body, analysis in (("/api/v1/stats/anova/", TWO_WAY, "two_way_anova"), ("/api/v1/stats/anova/", MANOVA, "manova"),
                                     ("/api/v1/multivariate/manova/", MANOVA, "manova"),
                                     ("/api/v1/stats/anova/", {**TWO_WAY, "anova_type": "Two-Way"}, "two_way_anova"),
                                     ("/api/v1/stats/anova/", {**TWO_WAY, "anova_type": "2way"}, "two_way_anova")):
            status, answer = self._post(path, body)
            self.assertEqual(status, 200, answer)
            self.assertEqual(answer["guardian"], scope.not_assessed(analysis)["guardian"], path)
            for field in scope.GUARDIAN_FIELDS:
                self.assertNotIn(field, answer)

    def test_an_answer_taken_from_the_cache_is_marked_as_the_first_one_was(self):
        for path, body, analysis in (("/api/v1/stats/anova/", TWO_WAY, "two_way_anova"),
                                     ("/api/v1/regression/", {"type": "ridge", **REGRESSIONS["ridge"]}, "ridge_regression")):
            status, first = self._post(path, body)
            self.assertEqual(status, 200, first)
            status, again = self._post(path, body)
            self.assertEqual(status, 200, again)
            # the second answer says that it came from the cache, and is otherwise the first
            self.assertEqual((first["_cache_hit"], again["_cache_hit"]), (False, True), path)
            self.assertEqual({**again, "_cache_hit": False}, first)
            self.assertEqual(again["guardian"], scope.not_assessed(analysis)["guardian"])

    def test_a_refused_request_carries_no_marker(self):
        status, answer = self._post("/api/v1/stats/anova/", {"anova_type": "two_way", "groups": GROUPS_3})
        self.assertEqual(status, 400, answer)
        self.assertNotIn("guardian", answer)
        status, answer = self._post("/api/v1/regression/", {"type": "ridge", "X": X_1D, "y": Y[:5]})
        self.assertEqual(status, 400, answer)
        self.assertNotIn("guardian", answer)

    def test_ordinary_least_squares_carries_no_marker_and_every_other_kind_of_regression_does(self):
        routes = ("/api/v1/regression/", "/api/v1/stats/regression/", "/api/v1/regression/ridge/", "/api/v1/regression/linear/")
        for path in routes:
            for kind, body in REGRESSIONS.items():
                status, answer = self._post(path, {"type": kind, **body})
                self.assertEqual(status, 200, (path, kind, answer))
                if kind in ("simple_linear", "multiple_linear"):
                    self.assertNotIn("guardian", answer, (path, kind))
                else:
                    self.assertEqual(answer["guardian"], scope.not_assessed(f"{kind}_regression")["guardian"], (path, kind))

    def test_sixty_requests_drawn_at_random(self):
        rng = np.random.default_rng(20261119)
        kinds = list(REGRESSIONS)
        marked = 0
        for _ in range(60):
            kind = kinds[int(rng.integers(len(kinds)))]
            n = int(rng.integers(12, 30))
            x = rng.normal(size=n).round(4)
            y = (1.5 * x + rng.normal(scale=0.5, size=n)).round(4)
            two = kind in ("multiple_linear", "stepwise")
            body = {"type": kind, "X": [[float(v), float(v * v)] for v in x] if two else [float(v) for v in x], "y": [float(v) for v in y],
                    "parameters": REGRESSIONS[kind].get("parameters", {})}
            status, answer = self._post("/api/v1/regression/", body)
            self.assertEqual(status, 200, (kind, json.dumps(answer)[:200]))
            outside = kind not in ("simple_linear", "multiple_linear")
            self.assertEqual("guardian" in answer, outside, kind)
            marked += outside
        self.assertGreater(marked, 20)
        self.assertLess(marked, 60)


class TheFormForOneActionTest(SimpleTestCase):
    """scope.not_assessed_action marks one action of a view set and leaves the others alone."""

    def test_two_actions_of_one_view_set_are_marked_and_three_are_not(self):
        found = {}
        for path, callback in every_route():
            if base(path).startswith("api/v1/probability-distributions/utilities/"):
                found[base(path).rsplit("/", 2)[1]] = scope.marked_analysis(callback)
        self.assertEqual(found, {"binomial_approximation": None, "clinical_trial_simulation": None, "poisson_process": None,
                                 "fit_distribution": "distribution_fit", "process_capability": "process_capability"})

    def test_a_route_of_a_view_set_counts_as_marked_only_when_every_action_it_leads_to_is(self):
        @scope.not_assessed_action("distribution_fit")
        def fit(self, request):
            return None

        @scope.not_assessed_action("process_capability")
        def capability(self, request):
            return None

        def listing(self, request):
            return None

        view = type("ViewSet", (), {"fit": fit, "capability": capability, "listing": listing})

        def route(**actions):
            callback = type("Callback", (), {})()
            callback.cls, callback.actions = view, actions
            return scope.marked_analysis(callback)

        self.assertEqual(route(post="fit"), "distribution_fit")
        self.assertIsNone(route(get="listing"))
        self.assertIsNone(route(get="listing", post="fit"))          # one action of the route is not an analysis
        self.assertIsNone(route(get="capability", post="fit"))       # two analyses: no one name for the route
        self.assertEqual(route(get="fit", post="fit"), "distribution_fit")

    def test_the_form_refuses_a_procedure_and_keeps_the_name_of_the_action(self):
        for key in procedures.REGISTRY:
            with self.assertRaisesRegex(ValueError, "is a procedure of the Guardian registry"):
                scope.not_assessed_action(key)

        class Answer:
            def __init__(self, data, status_code=200):
                self.data, self.status_code = data, status_code

        @scope.not_assessed_action("distribution_fit")
        def fit_distribution(self, request):
            return Answer(request)

        self.assertEqual(fit_distribution.__name__, "fit_distribution")
        self.assertEqual(fit_distribution(None, {"best": "normal"}).data, {"best": "normal", **scope.not_assessed("distribution_fit")})
        self.assertEqual(fit_distribution(None, [1, 2]).data, [1, 2])
        refused = Answer({"error": "no data"}, 400)
        self.assertEqual(scope._marked(refused, "distribution_fit").data, {"error": "no data"})
