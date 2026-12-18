"""What the typed call of the client shows of Guardian's answer for the request of part S1.2.2 of Additional file 1,
beside the answer itself.

    python the_typed_summary.py http://localhost:8000/api/v1
"""
import sys

import numpy as np
from stickforstats import StickForStats

rng = np.random.default_rng(20260804)
a = rng.exponential(scale=1.0, size=20).round(6).tolist()
b = rng.exponential(scale=2.0, size=20).round(6).tolist()
sfs = StickForStats(base_url=sys.argv[1])
raw = sfs.post("autonomous/cascade/", json={"data": {"a": a, "b": b}, "test": "t_test", "alpha": 0.05})
print("the answer itself     : status =", raw["guardian_report"]["status"], "| assumptions_satisfied =", raw["assumptions_satisfied"],
      "| confidence_score =", raw["confidence_score"])
typed = sfs.autonomous.cascade({"a": a, "b": b}, test="t_test")
g = typed.guardian_report
print("the typed summary     : passed =", g.passed, "| confidence =", g.confidence, "| status =", getattr(g, "status", "(no such field)"))
