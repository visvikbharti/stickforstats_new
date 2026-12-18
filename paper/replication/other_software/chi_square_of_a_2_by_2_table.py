#!/usr/bin/env python3
"""What SciPy's chi2_contingency gives for a 2 x 2 table when nothing is said of the continuity correction, and
with correction=False; and what the route of StickForStats answers for the same table.

    cd <repository root>
    .venv-django/bin/python paper/replication/other_software/chi_square_of_a_2_by_2_table.py

The table is the one of chi_square_of_a_2_by_2_table.R. The route is asked in this process, through Django's test
client; no server has to run.
"""
import inspect
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stickforstats.settings")
os.environ.setdefault("DJANGO_DEBUG", "True")
os.environ["DJANGO_ALLOWED_HOSTS"] = "testserver,localhost,127.0.0.1"

import scipy  # noqa: E402
from scipy.stats import chi2_contingency  # noqa: E402

TABLE = [[30, 20], [15, 35]]
ROUTE = "/api/v1/categorical/chi-square/independence/"


def scipy_lines():
    with_it = chi2_contingency(TABLE)
    without = chi2_contingency(TABLE, correction=False)
    default = inspect.signature(chi2_contingency).parameters["correction"].default
    return [
        f"SciPy {scipy.__version__}",
        "the table, by rows: " + " / ".join(", ".join(str(cell) for cell in row) for row in TABLE),
        f"chi2_contingency(table):                   statistic = {with_it.statistic:.10g}; p = {with_it.pvalue:.6g}",
        f"chi2_contingency(table, correction=False): statistic = {without.statistic:.10g}; p = {without.pvalue:.6g}",
        f"the default of the argument: correction = {default}",
    ]


def the_route_answers(client):
    answer = client.post(ROUTE, data=json.dumps({"contingency_table": TABLE}), content_type="application/json", secure=True)
    if answer.status_code != 200:
        raise SystemExit(f"{ROUTE} answered {answer.status_code}: {answer.content[:300]!r}")
    results = answer.json()["results"]
    return (f"StickForStats, POST {ROUTE} with the table and nothing else: method = \"{results['method']}\"; "
            f"statistic = {float(results['test_statistic']):.10g}; p = {float(results['p_value']):.6g}")


if __name__ == "__main__":
    import django
    django.setup()
    from django.test import Client
    for line in scipy_lines():
        print(line)
    print(the_route_answers(Client()))
