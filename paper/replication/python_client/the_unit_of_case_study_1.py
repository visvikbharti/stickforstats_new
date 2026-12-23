"""Additional file 1, part S1.2.5: the request of Case Study 1 with the variant of every score in unit_ids.

    python paper/replication/python_client/the_unit_of_case_study_1.py        # needs a running server at port 8000

The Python client of the repository puts the 40 scores of Case Study 1 to Guardian's check route, once for each of
the three tests of the analysis as it was first reported. Its methods for single tests send no identifiers, so the
request goes through its method for any route (post). What it prints is the transcript of part S1.2.5.
"""
import json
from pathlib import Path

from stickforstats import StickForStats

records = json.loads((Path(__file__).resolve().parents[1] / "data" / "crispr_topsis_scores.json").read_text())
variants = list(dict.fromkeys(r["variant_id"] for r in records))
modalities = list(dict.fromkeys(r["modality"] for r in records))
score = {(r["variant_id"], r["modality"]): r["topsis_score"] for r in records}
data = {m: [score[v, m] for v in variants] for m in modalities}
unit_ids = {m: variants for m in modalities}
print("unit_ids      :", ", ".join(variants), "(for each of", len(modalities), "columns)")

sfs = StickForStats(base_url="http://localhost:8000/api")
for test in ("anova", "one_way_anova", "kruskal_wallis"):
    g = sfs.post("guardian/check/", json={"data": data, "test_type": test, "unit_ids": unit_ids})
    print("request       :", test)
    print("  status      :", g["status"], "| can_proceed:", g["can_proceed"])
    print("  named       :", [each["test"] for each in g["recommendations"]])
    print("  note        :", g["notes"][0])
