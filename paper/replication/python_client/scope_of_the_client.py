"""The calls of the Python client that part S1.2.4 of Additional file 1 lists, each tried once against a running server.

    python scope_of_the_client.py http://localhost:8000/api/v1

For each call: RUNS and the beginning of what the client returns, or FAILS and the error. Run it once in an environment
with the client of PyPI (pip install "stickforstats[cli]" numpy) and once with the client of the repository
(pip install "./sdk/python[cli]" numpy). What both printed against a server of version 1.3.0 is in what_they_printed.txt."""
import json
import sys
import numpy as np
from stickforstats import StickForStats

BASE = sys.argv[1]
sfs = StickForStats(base_url=BASE)
rng = np.random.default_rng(20260804)
a = rng.normal(10, 2, 20).round(4).tolist()
b = rng.normal(11, 2, 20).round(4).tolist()
c = rng.normal(12, 2, 20).round(4).tolist()


def said(result):
    for name in ("model_dump", "dict"):
        if hasattr(result, name):
            result = getattr(result, name)()
            break
    text = json.dumps(result, default=str)
    return text[:150]


CALLS = [
    ("stats.ttest", lambda: sfs.stats.ttest({"a": a, "b": b})),
    ("stats.anova", lambda: sfs.stats.anova({"a": a, "b": b, "c": c})),
    ("stats.correlation", lambda: sfs.stats.correlation(a, b)),
    ("power.ttest", lambda: sfs.power.ttest(effect_size=0.5, alpha=0.05, power=0.8)),
    ("power.anova", lambda: sfs.power.anova(effect_size=0.25, alpha=0.05, power=0.8, k=3)),
    ("power.correlation", lambda: sfs.power.correlation(effect_size=0.3, alpha=0.05, power=0.8)),
    ("categorical.chi_square_independence", lambda: sfs.categorical.chi_square_independence([[12, 5], [3, 9]])),
    ("categorical.fishers_exact", lambda: sfs.categorical.fishers_exact([[12, 5], [3, 9]])),
    ("nonparametric.kruskal_wallis", lambda: sfs.nonparametric.kruskal_wallis({"a": a, "b": b, "c": c})),
    ("nonparametric.mann_whitney", lambda: sfs.nonparametric.mann_whitney(group1=a, group2=b)),
    ("nonparametric.wilcoxon", lambda: sfs.nonparametric.wilcoxon(a, b)),
    ("autonomous.cascade", lambda: sfs.autonomous.cascade({"a": a, "b": b}, test="t_test")),
    ("autonomous.profile", lambda: sfs.autonomous.profile({"a": a, "b": b})),
    ("autonomous.query", lambda: sfs.autonomous.query({"a": a, "b": b}, "is a different from b?")),
]
for name, call in CALLS:
    try:
        result = call()
        print(f"{name:38s} RUNS    {said(result)}")
    except TypeError as error:
        print(f"{name:38s} CLIENT  TypeError: {str(error)[:150]}")
    except Exception as error:   # noqa: BLE001 - the error is what is reported
        print(f"{name:38s} FAILS   {type(error).__name__}: {str(error)[:170]}")
