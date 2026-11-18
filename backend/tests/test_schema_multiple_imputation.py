"""The API schema says what the multiple-imputation route returns.

Its summary read "Multiple imputation with pooled estimates". The route returns the completed tables and
no estimate, pooled or otherwise: whoever wants one fits a model on each table and combines the results.
"""
import json
import warnings

from django.test import Client, SimpleTestCase, override_settings

from api.v1.schema_views import build_openapi_spec

PATH = "/missing-data/multiple-imputation/"
ROWS = [[1.0, 2.1, None], [2.0, None, 5.2], [3.1, 3.9, 6.1], [4.2, 5.1, None], [5.0, 6.2, 9.8], [6.1, 6.8, 11.5],
        [7.0, None, 13.1], [8.2, 9.1, 15.2]]


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False)
class TheSchemaAndTheRouteTest(SimpleTestCase):
    def test_the_summary_promises_no_pooled_estimates(self):
        summary = build_openapi_spec()["paths"][PATH]["post"]["summary"]
        self.assertEqual(summary, "Multiple imputation by chained equations: the completed tables, with no pooled estimates")

    def test_no_summary_of_the_schema_promises_pooled_estimates_of_an_imputation(self):
        for path, methods in build_openapi_spec()["paths"].items():
            for method, described in methods.items():
                text = f"{described.get('summary', '')} {described.get('description', '')}".lower()
                if "imput" in path or "imput" in text:
                    self.assertFalse("pooled" in text and "no pooled" not in text, (path, method, text))

    def test_the_route_returns_the_completed_tables_and_no_estimate(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            response = Client().post("/api/v1" + PATH, json.dumps({"data": ROWS, "n_imputations": 3, "random_state": 1}),
                                     content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        results = response.json()["results"]
        self.assertEqual(sorted(results), ["converged", "convergence", "imputations", "iterations", "method", "n_imputations"])
        self.assertEqual((results["n_imputations"], len(results["imputations"])), (3, 3))
        for table in results["imputations"]:
            self.assertEqual(len(table), len(ROWS))
            self.assertNotIn(None, [value for row in table for value in (row.values() if isinstance(row, dict) else row)])
        self.assertNotIn("pool", json.dumps(results).lower())
        self.assertNotIn("estimate", json.dumps(sorted(results)).lower())
