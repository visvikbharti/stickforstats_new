#!/usr/bin/env python3
"""
A worked genomics example: from a GEO accession to the exported script
=======================================================================

    python worked_example.py http://localhost:8000

The steps, each against a running StickForStats server (the address is the first argument):

  1. The accession. GSE271517: the count file of its supplementary files, as it is in data/ (the
     script checks its MD5), and the sample sheet built from the characteristics of its 91 sample
     records (data/GSE271517_sample_assignment.csv: accession, sample title, patient, tissue).
  2. The two files that a user of the site holds: counts.csv (a line of sample names, then a line
     for every gene) and samples.csv (sample, condition, subject). They are written into a folder.
  3. The request without the patients. The unit of analysis is not declared, and nothing is run.
  4. The request with the patient of every sample, and no design named. The patients gave unequal
     sets of samples, so the answer offers two designs and says how many samples and patients
     each uses.
  5. The request that names the paired design. Guardian's design check is passed in its five
     checks, edgeR is run, and the answer holds the results of every gene, the diagnostics, the
     versions and the script.
  6. The export. The script of the answer is saved beside the two files and run by Rscript, outside
     the site. Its results are compared with those of the answer, gene by gene.

Steps 5 and 6 need R with edgeR, limma, DESeq2 and jsonlite: step 5 on the server, step 6 here. On
a server without R the answer of step 5 says that the analysis was not run there, and still holds
the design check, the design and the script.
"""

import csv
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
COUNTS = DATA / "GSE271517_Sample_Counts.csv.gz"
COUNTS_MD5 = "305be1592dd5f00670aab55c6c0375c9"
SHEET = DATA / "GSE271517_sample_assignment.csv"
ROUTE = "/api/v1/genomics/count-models/"


def ask(server, body):
    request = urllib.request.Request(server.rstrip("/") + ROUTE, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=1800) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as refused:
        return refused.code, json.loads(refused.read())


def main(server):
    print("1. The accession: GSE271517")
    found = hashlib.md5(COUNTS.read_bytes()).hexdigest()
    if found != COUNTS_MD5:
        raise SystemExit(f"{COUNTS.name} has the MD5 {found}, not {COUNTS_MD5}.")
    with gzip.open(COUNTS, "rt", newline="") as handle:
        rows = list(csv.reader(handle))
    with open(SHEET, newline="", encoding="utf-8") as handle:
        sheet = list(csv.DictReader(handle))
    genes, titles = [row[0] for row in rows[1:]], rows[0][1:]
    counts = [[int(cell) for cell in row[1:]] for row in rows[1:]]
    if titles != [row["sample_title"] for row in sheet]:
        raise SystemExit("The samples of the count file are not those of the sample sheet, in its order.")
    print(f"   {COUNTS.name}: {len(genes)} genes by {len(titles)} samples (MD5 {found})")
    print(f"   {SHEET.name}: {len(sheet)} samples of {len({row['patient_id'] for row in sheet})} patients")

    with tempfile.TemporaryDirectory(prefix="worked_example_") as folder:
        folder = Path(folder)
        print("2. The two files")
        with open(folder / "counts.csv", "w", newline="") as handle:
            csv.writer(handle, lineterminator="\n").writerows([["gene"] + titles] + [[gene] + row for gene, row in zip(genes, counts)])
        with open(folder / "samples.csv", "w", newline="") as handle:
            csv.writer(handle, lineterminator="\n").writerows(
                [["sample", "condition", "subject"]] + [[row["sample_title"], row["tumor_type"], row["patient_id"]] for row in sheet])
        print("   counts.csv and samples.csv (sample, condition, subject)")

        request = {"gene_names": genes, "sample_names": titles, "counts": counts, "conditions": [row["tumor_type"] for row in sheet],
                   "contrast": {"level": "Metastasis", "against": "Primary_tumor"}}
        print("3. The request without the patients")
        status, answer = ask(server, request)
        print(f"   status {status}; stopped by the check {answer.get('stopped_by')}: {answer.get('sentence')}")
        if (status, answer.get("stopped_by")) != (422, "unit_of_analysis"):
            raise SystemExit("FAILED: a request that declares no unit was not stopped by the third check.")

        request["subjects"] = [row["patient_id"] for row in sheet]
        print("4. The request with the patient of every sample, and no design named")
        status, answer = ask(server, request)
        print(f"   status {status}; stopped by the check {answer.get('stopped_by')}: {answer.get('sentence')}")
        offered = [(offer["design"], offer["samples"], offer["subjects"]) for offer in (answer.get("design") or {}).get("offered") or []]
        if (status, answer.get("stopped_by"), offered) != (422, "design", [("random_block", 91, 55), ("paired", 35, 10)]):
            raise SystemExit("FAILED: the two designs were not offered with 91 samples of 55 patients and 35 samples of 10 patients.")

        request["design"] = "paired"
        print("5. The request that names the paired design")
        status, answer = ask(server, request)
        said = answer["guardian"]
        print(f"   {said['design_check']['status']}: {said['design_check']['outcome']}")
        for check in said["design_check"]["checks"]:
            print(f"   {check['check']}: {check['outcome']}. {check['sentence']}")
        print(f"   the count model itself: {said['count_model']['status']}")
        print(f"   status {status}; {answer['status']}; the engine {answer['design']['engine']}, the design {answer['design']['design']}, "
              f"{answer['design']['samples']} samples of {answer['design']['subjects']} patients")
        if answer["status"] != "ran":
            print(f"   {answer['sentence']}")
            print("   The design check, the design and the script are in the answer. Steps 5 and 6 need R on the server and here.")
            return 0
        print(f"   {answer['summary']}")
        print("   " + "; ".join(answer["versions"].splitlines()[1:4]))

        print("6. The export")
        (folder / answer["script_name"]).write_text(answer["script"], encoding="utf-8")
        rscript = shutil.which("Rscript")
        if rscript is None:
            print(f"   {answer['script_name']} is written; Rscript is not installed here, so it was not run.")
            return 0
        done = subprocess.run([rscript, "--vanilla", answer["script_name"]], cwd=folder, capture_output=True, text=True)
        if done.returncode != 0:
            raise SystemExit(f"FAILED: the script ended with status {done.returncode}.\n{done.stderr[-1500:]}")
        with open(folder / "results.csv", newline="") as handle:
            mine = [{"gene": row["gene"], **{key: (None if row[key] == "" else float(row[key])) for key in row if key != "gene"}}
                    for row in csv.DictReader(handle)]
        print(f"   Rscript --vanilla {answer['script_name']}: {len(mine)} genes in results.csv")
        if mine != answer["results"]:
            raise SystemExit("FAILED: the results of the script are not those of the answer.")
        print("   The script gives the results of the answer for every gene.")
    print("DONE")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python worked_example.py http://localhost:8000")
    sys.exit(main(sys.argv[1]))
