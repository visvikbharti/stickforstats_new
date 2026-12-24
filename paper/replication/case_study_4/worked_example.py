#!/usr/bin/env python3
"""
A worked genomics example: from a GEO accession to the exported script
=======================================================================

    python worked_example.py http://localhost:8000

The steps, each against a running StickForStats server (the address is the first argument):

  1. The accession. GSE271517: the count file of its supplementary files, as it is in data/ (the
     script checks its MD5), and the sample sheet built from the characteristics of its 91 sample
     records (data/GSE271517_sample_assignment.csv: accession, sample title, patient, tissue).
  2. The two files that are uploaded, as they are: the count table, gzipped as it was downloaded,
     and the sample sheet. The form names the columns of the sheet: the sample, the condition
     (the tissue) and, from step 4 on, the subject (the patient).
  3. The form without the patients. The unit of analysis is not declared, and nothing is run.
  4. The form with the patient of every sample, and no design named. The patients gave unequal
     sets of samples, so the answer offers two designs and says how many samples and patients
     each uses.
  5. The form that names the paired design. Guardian's design check is passed in its five
     checks, and the request becomes a job. The example asks the job's address until the job has
     ended: edgeR is run by a worker of the site, and the address then holds the results of
     every gene, the diagnostics and the versions.
  6. The export. The answer holds the script of the analysis and the sample sheet as the script
     reads it (samples.csv: the columns that the form named, under the names sample, condition
     and subject). Both are saved beside the count table as it was uploaded, under the name
     counts.csv and still gzipped, and the script is run by Rscript, outside the site. Its
     results are compared with those of the job, gene by gene, and with the results that are
     stored for this analysis. Two runs of it are stored, and the note of 15 December 2026 under
     the plan says why: the run of the article (outputs/count_models/A_edger_paired/), made with
     the environment of environment.yml, and the first run (outputs/count_models_first_run/
     A_edger_paired/), made with other versions of the packages. The results are compared with
     the run whose versions the site names; with other versions than both, the example says so
     and compares with neither.

Steps 5 and 6 need R with edgeR, limma, DESeq2 and jsonlite: step 5 on a server that runs count
models (the setting COUNT_MODELS_RUN_HERE), step 6 here. On a server that does not run them the
answer of step 5 says that the analysis was not run there, and still holds the design check, the
design and the script.
"""

import csv
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
COUNTS = DATA / "GSE271517_Sample_Counts.csv.gz"
COUNTS_MD5 = "305be1592dd5f00670aab55c6c0375c9"
SHEET = DATA / "GSE271517_sample_assignment.csv"
OUTPUTS = Path(__file__).resolve().parent / "outputs"
# The two stored runs of this analysis: the run of the article first, then the first run.
STORED_RUNS = (OUTPUTS / "count_models" / "A_edger_paired", OUTPUTS / "count_models_first_run" / "A_edger_paired")


def the_stored_run_with(versions):
    """The stored run of this analysis that names these versions of R and of the packages (the lines of the job's answer), or None."""
    for folder in STORED_RUNS:
        if (folder / "session_info.txt").read_text(encoding="utf-8").splitlines()[1:4] == versions:
            return folder / "results.csv.gz"
    return None
ROUTE = "/api/v1/genomics/count-models/"
# The columns of the sample sheet, as the form names them.
COLUMNS = {"sample_column": "sample_title", "condition_column": "tumor_type"}
THE_PATIENT = {"subject_column": "patient_id"}
SECONDS_BETWEEN_TWO_LOOKS = 5


def _answer(request):
    try:
        with urllib.request.urlopen(request, timeout=1800) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as refused:
        return refused.code, json.loads(refused.read())


def ask(server, fields, files):
    """Send the form: `fields` (name and value) and `files` (name, and the file's own name and bytes)."""
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8") for name, value in fields.items()]
    for name, (called, data) in files.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{called}"\r\n'
                     "Content-Type: application/octet-stream\r\n\r\n".encode("utf-8") + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return _answer(urllib.request.Request(server.rstrip("/") + ROUTE, data=b"".join(parts), method="POST",
                                          headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}))


def look(server, address):
    """Ask the address of a job."""
    return _answer(urllib.request.Request(server.rstrip("/") + address, method="GET"))


def main(server):
    print("1. The accession: GSE271517")
    packed = COUNTS.read_bytes()
    found = hashlib.md5(packed).hexdigest()
    if found != COUNTS_MD5:
        raise SystemExit(f"{COUNTS.name} has the MD5 {found}, not {COUNTS_MD5}.")
    rows = list(csv.reader(gzip.decompress(packed).decode("utf-8").splitlines()))
    with open(SHEET, newline="", encoding="utf-8") as handle:
        sheet = list(csv.DictReader(handle))
    titles = rows[0][1:]
    if titles != [row["sample_title"] for row in sheet]:
        raise SystemExit("The samples of the count file are not those of the sample sheet, in its order.")
    print(f"   {COUNTS.name}: {len(rows) - 1} genes by {len(titles)} samples (MD5 {found})")
    print(f"   {SHEET.name}: {len(sheet)} samples of {len({row['patient_id'] for row in sheet})} patients")

    print("2. The two files of the form")
    files = {"counts": (COUNTS.name, packed), "samples": (SHEET.name, SHEET.read_bytes())}
    megabytes = sum(len(data) for _called, data in files.values()) / (1024 * 1024)
    print(f"   counts: {COUNTS.name}, gzipped as it was downloaded; samples: {SHEET.name}; {megabytes:.1f} MB together")
    form = {"level": "Metastasis", "against": "Primary_tumor", **COLUMNS}
    print("   the sample is the column " + COLUMNS["sample_column"] + " of the sheet, the condition its column " + COLUMNS["condition_column"])

    print("3. The form without the patients")
    status, answer = ask(server, form, files)
    print(f"   status {status}; stopped by the check {answer.get('stopped_by')}: {answer.get('sentence')}")
    if (status, answer.get("stopped_by")) != (422, "unit_of_analysis"):
        raise SystemExit("FAILED: a request that declares no unit was not stopped by the third check.")

    form.update(THE_PATIENT)
    print("4. The form with the patient of every sample (the column " + THE_PATIENT["subject_column"] + "), and no design named")
    status, answer = ask(server, form, files)
    print(f"   status {status}; stopped by the check {answer.get('stopped_by')}: {answer.get('sentence')}")
    offered = [(offer["design"], offer["samples"], offer["subjects"]) for offer in (answer.get("design") or {}).get("offered") or []]
    if (status, answer.get("stopped_by"), offered) != (422, "design", [("random_block", 91, 55), ("paired", 35, 10)]):
        raise SystemExit("FAILED: the two designs were not offered with 91 samples of 55 patients and 35 samples of 10 patients.")

    form["design"] = "paired"
    print("5. The form that names the paired design")
    status, answer = ask(server, form, files)
    said = answer.get("guardian") or {"design_check": {"status": None, "outcome": None, "checks": []}, "count_model": {"status": None}}
    print(f"   {said['design_check']['status']}: {said['design_check']['outcome']}")
    for check in said["design_check"]["checks"]:
        print(f"   {check['check']}: {check['outcome']}. {check['sentence']}")
    print(f"   the count model itself: {said['count_model']['status']}")
    design = answer.get("design") or {}
    print(f"   status {status}; the engine {design.get('engine')}, the design {design.get('design')}, "
          f"{design.get('samples')} samples of {design.get('subjects')} patients")
    if status == 200 and answer.get("status") == "not_run_here":
        print(f"   {answer['sentence']}")
        print("   The design check, the design and the script are in the answer. Steps 5 and 6 need a server that runs count models, and R here.")
        return 0
    if status != 202:
        raise SystemExit(f"FAILED: the request was answered with status {status}: {answer.get('sentence') or answer.get('error')}")
    print(f"   the request has become a job. {answer['job']['kept_for']}")
    script, script_name, address = answer["script"], answer["script_name"], answer["job"]["address"]
    sample_sheet, sample_sheet_name = answer["sample_sheet"], answer["sample_sheet_name"]
    while True:
        status, answer = look(server, address)
        if status != 200 or answer.get("status") not in ("waiting", "running"):
            break
        time.sleep(SECONDS_BETWEEN_TWO_LOOKS)
    print(f"   the address of the job: status {status}; {answer.get('status')}")
    if (status, answer.get("status")) != (200, "done"):
        raise SystemExit(f"FAILED: the job did not end with results: {answer.get('sentence') or answer.get('error')}")
    print(f"   {answer['summary']}")
    print("   " + "; ".join(answer["versions"].splitlines()[1:4]))

    with tempfile.TemporaryDirectory(prefix="worked_example_") as folder:
        folder = Path(folder)
        print("6. The export")
        (folder / "counts.csv").write_bytes(packed)
        (folder / sample_sheet_name).write_text(sample_sheet, encoding="utf-8")
        lines = sample_sheet.splitlines()
        print(f"   counts.csv: {COUNTS.name} as it was uploaded, still gzipped")
        print(f"   {sample_sheet_name}: the sample sheet of the answer, with the columns {lines[0]} and {len(lines) - 1} samples")
        (folder / script_name).write_text(script, encoding="utf-8")
        rscript = shutil.which("Rscript")
        if rscript is None:
            print(f"   {script_name} is written; Rscript is not installed here, so it was not run.")
            return 0
        done = subprocess.run([rscript, "--vanilla", script_name], cwd=folder, capture_output=True, text=True)
        if done.returncode != 0:
            raise SystemExit(f"FAILED: the script ended with status {done.returncode}.\n{done.stderr[-1500:]}")
        with open(folder / "results.csv", newline="") as handle:
            mine = [{"gene": row["gene"], **{key: (None if row[key] == "" else float(row[key])) for key in row if key != "gene"}}
                    for row in csv.DictReader(handle)]
        print(f"   Rscript --vanilla {script_name}: {len(mine)} genes in results.csv")
        # The R of this machine may hold other versions of the packages than the site. Then the script gives the results
        # of those versions (Additional file 1, Table S1, sets two such runs side by side), and nothing is compared.
        of_the_job = [line for line in answer["versions"].splitlines()[1:4] if line.split(" ")[0] in ("edgeR", "limma")]
        asked = subprocess.run([rscript, "--vanilla", "-e", 'for (p in c("edgeR", "limma")) cat(p, as.character(packageVersion(p)), "\n")'],
                               capture_output=True, text=True)
        here = [line.strip() for line in asked.stdout.splitlines() if line.strip()]
        if here != of_the_job:
            print(f"   The R of this machine has {', '.join(here) or 'no edgeR and limma that it names'}; the job ran with {', '.join(of_the_job)}.")
            print("   The results of the script are those of other versions of the packages and are not compared with the job's.")
            print("DONE, without the comparison of step 6")
            return 0
        if mine != answer["results"]:
            raise SystemExit("FAILED: the results of the script are not those of the job.")
        print("   The script gives the results of the job for every gene.")
        stored = the_stored_run_with(answer["versions"].splitlines()[1:4])
        if stored is None:
            print("   The site names other versions of R or of the packages than the two stored runs of this analysis: no stored file is compared.")
        else:
            if (folder / "results.csv").read_bytes() != gzip.decompress(stored.read_bytes()):
                raise SystemExit(f"FAILED: results.csv is not the file that is stored for this analysis ({stored.parent.parent.name}/{stored.parent.name}).")
            print(f"   results.csv is the stored file of this analysis, byte for byte ({stored.parent.parent.name}/{stored.parent.name}/{stored.name}).")
    print("DONE")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python worked_example.py http://localhost:8000")
    sys.exit(main(sys.argv[1]))
