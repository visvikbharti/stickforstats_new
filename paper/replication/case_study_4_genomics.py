#!/usr/bin/env python3
"""
The RNA-seq study (GSE271517) by four count-model analyses
==========================================================

Carries out the analysis plan in case_study_4/ANALYSIS_PLAN_2026-12-14.md, which was fixed before
any of the four analyses was run, and nothing else.

    python case_study_4_genomics.py          # holds every reported number to the stored results
    python case_study_4_genomics.py --run    # runs the four analyses again, then does the same
    python case_study_4_genomics.py --run --in-the-image IMAGE
                                             # the same, with the R of a Docker image (the image of
                                             # the site, which holds the environment of the article)

The data are GSE271517 (Chen Y et al. 2024, Adv Sci 11(41):e2404510, PMID 39257029): raw RNA-seq
counts of 91 synovial-sarcoma samples from 55 patients. The contrast is metastasis against primary
tumour.

    A   the samples of the patients who gave both tissues   edgeR, paired (patient and tissue)
    B   all samples                                         limma-voom, the patient as a random block
    C   one sample of each patient who gave one tissue      edgeR, independent
        (the first by accession)
    D   as A                                                DESeq2, paired

The four analyses were run twice, and the note of 15 December 2026 under the plan says why. The
first run used the R of the machine on which it was run (R 4.4.1, edgeR 4.2.2, limma 3.60.6,
DESeq2 1.44.0); its results are kept, unchanged, in case_study_4/outputs/count_models_first_run/.
The run of the article used the environment of case_study_4/environment.yml, in the image of the
site (R 4.4.1, edgeR 4.4.0, limma 3.62.0, DESeq2 1.46.0); its results are in
case_study_4/outputs/count_models/, and the numbers of the article are computed from them.

With --run (it needs R with edgeR, limma, DESeq2 and jsonlite): for each analysis Guardian's design
check (backend/core/guardian/design_check.py) makes its five checks on the request and chooses the
design from the patients of the sample sheet, and the genomics service of the site
(backend/core/services/genomics/count_models.py) writes the script of the analysis. That script is run by Rscript beside the two files of the study, counts.csv and
samples.csv, as a user of the site would run it. Its results, its diagnostics, the versions and
the script itself are stored in case_study_4/outputs/count_models/.

In both cases the numbers that the paper reports are then computed from the stored results of
each gene and held to case_study_4/outputs/count_models/summary.json: the genes read, kept and
called in each analysis; Spearman's rho of the log2 fold changes for each pair of analyses, over
the genes kept in both; the genes that both analyses of a pair call, with what each of the two
calls among the genes kept in both and what both would call if the two lists were unrelated; the
most samples that one patient gives to an analysis; and how many calls of the old per-gene tests
(outputs/D_guardian_vs_naive.csv) keep their call in A and in B. The script ends with status 0 if
all of them agree.

With --write-summary no analysis is run: summary.json is written again from the stored results.
It is for a number that is added to the summary after the analyses were run, as the genes called
by both analyses of a pair were (the note of 14 December 2026 under the plan says so, and its
line of 15 December 2026 names the number that was added then).
"""

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from scipy import stats

REPLICATION = Path(__file__).resolve().parent
STUDY = REPLICATION / "case_study_4"
OUTPUTS = STUDY / "outputs" / "count_models"                        # the run of the article
FIRST_RUN = STUDY / "outputs" / "count_models_first_run"            # the first run, kept as it was
BACKEND = REPLICATION.parent.parent / "backend"
SERVICE = BACKEND / "core" / "services" / "genomics" / "count_models.py"

COUNTS_URL = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE271nnn/GSE271517/suppl/GSE271517_Sample_Counts.csv.gz"
COUNTS = STUDY / "data" / "GSE271517_Sample_Counts.csv.gz"
COUNTS_MD5 = "305be1592dd5f00670aab55c6c0375c9"
SHEET = STUDY / "data" / "GSE271517_sample_assignment.csv"
OLD = STUDY / "outputs" / "D_guardian_vs_naive.csv"

LEVEL, AGAINST = "Metastasis", "Primary_tumor"
ALPHA = 0.05
# The four analyses of the plan: the engine and the design that the request names. (A request names
# a design only where the patients gave unequal sets of samples; for C they are all different.)
ANALYSES = {
    "A": {"folder": "A_edger_paired", "engine": "edger_ql", "design": "paired", "samples": "of the patients with both tissues"},
    "B": {"folder": "B_limma_voom_random_block", "engine": "limma_voom", "design": "random_block", "samples": "all"},
    "C": {"folder": "C_edger_independent", "engine": "edger_ql", "design": None, "samples": "one of each patient with one tissue"},
    "D": {"folder": "D_deseq2_paired", "engine": "deseq2", "design": "paired", "samples": "of the patients with both tissues"},
}
PAIRS = [("A", "B"), ("A", "C"), ("A", "D"), ("B", "C"), ("B", "D"), ("C", "D")]
# The calls of the old per-gene tests: the column of the adjusted p-value in the old output.
OLD_CALLS = {"the test chosen for each gene": "adjusted_p_value", "the t-test on every gene": "naive_adjusted_p"}
STORED = ("results.csv.gz", "diagnostics.json", "session_info.txt")


# -------------------------------------------------------------------------------------------------
# The data
# -------------------------------------------------------------------------------------------------

def the_counts():
    """The genes, the sample titles and the table of the accession's count file."""
    if not COUNTS.exists():
        print(f"fetching {COUNTS_URL}")
        urllib.request.urlretrieve(COUNTS_URL, COUNTS)
    found = hashlib.md5(COUNTS.read_bytes()).hexdigest()
    if found != COUNTS_MD5:
        raise SystemExit(f"{COUNTS.name} has the MD5 {found}, not {COUNTS_MD5}: it is not the file that was analysed.")
    with gzip.open(COUNTS, "rt", newline="") as handle:
        rows = list(csv.reader(handle))
    return [row[0] for row in rows[1:]], rows[0][1:], [[int(cell) for cell in row[1:]] for row in rows[1:]]


def the_sheet():
    with open(SHEET, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def tissues_of(sheet):
    tissues = {}
    for row in sheet:
        tissues.setdefault(row["patient_id"], set()).add(row["tumor_type"])
    return tissues


def samples_of(letter, sheet):
    """The sample titles that the request of an analysis holds, in the order of the sheet."""
    if ANALYSES[letter]["samples"] != "one of each patient with one tissue":
        return [row["sample_title"] for row in sheet]         # the service takes those of the design
    tissues = tissues_of(sheet)
    first = {}
    for row in sheet:
        if len(tissues[row["patient_id"]]) == 1:
            accession = int(re.fullmatch(r"GSM([0-9]+)", row["gsm"]).group(1))
            if row["patient_id"] not in first or accession < first[row["patient_id"]][0]:
                first[row["patient_id"]] = (accession, row["sample_title"])
    chosen = {title for _accession, title in first.values()}
    return [row["sample_title"] for row in sheet if row["sample_title"] in chosen]


# -------------------------------------------------------------------------------------------------
# The four analyses, each by the script that the service writes
# -------------------------------------------------------------------------------------------------

def the_service():
    """The genomics service of the site, and Guardian's design check, which comes before it.

    The service is loaded by its file: the package around it belongs to the site and needs the
    site's settings, and this script runs without them.
    """
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    from core.guardian import design_check
    spec = importlib.util.spec_from_file_location("count_models_of_the_site", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, design_check


def the_answer(letter, service, guardian, genes, titles, table, sheet):
    """What Guardian's design check and the service answer for one analysis of the plan: the checks,
    the design and the script. No model is run."""
    by_title = {row["sample_title"]: row for row in sheet}
    asked = samples_of(letter, sheet)
    columns = [titles.index(title) for title in asked]
    request = {"gene_names": genes, "sample_names": asked, "counts": [[row[column] for column in columns] for row in table],
               "conditions": [by_title[title]["tumor_type"] for title in asked],
               "subjects": [by_title[title]["patient_id"] for title in asked],
               "contrast": {"level": LEVEL, "against": AGAINST}, "engine": ANALYSES[letter]["engine"], "alpha": ALPHA}
    if ANALYSES[letter]["design"]:
        request["design"] = ANALYSES[letter]["design"]
    read = service.read(request)
    del request
    answer, _analysis = service.prepare(read, guardian.check_the_design(read))
    return answer


def run_the_four(image=None):
    """Run the four analyses and store their results. With `image`, each script is run by the Rscript of that Docker
    image, in a container with the memory of the site's worker; otherwise by the Rscript of this machine."""
    service, guardian = the_service()
    if image is None and not service.r_is_here():
        raise SystemExit("R with the packages edgeR, limma, DESeq2 and jsonlite is needed to run the analyses.")
    genes, titles, table = the_counts()
    sheet = the_sheet()
    if titles != [row["sample_title"] for row in sheet]:
        raise SystemExit("The samples of the count file are not those of the sample sheet, in its order.")
    with tempfile.TemporaryDirectory(prefix="case_study_4_") as work:
        work = Path(work)
        # The two files of the study, as a user of the site would hold them: every sample.
        with open(work / "counts.csv", "w", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["gene"] + titles)
            writer.writerows([gene] + row for gene, row in zip(genes, table))
        with open(work / "samples.csv", "w", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["sample", "condition", "subject"])
            writer.writerows([row["sample_title"], row["tumor_type"], row["patient_id"]] for row in sheet)
        for letter, analysis in ANALYSES.items():
            answer = the_answer(letter, service, guardian, genes, titles, table, sheet)
            if answer["status"] == "stopped":
                raise SystemExit(f"Analysis {letter} was stopped by the check {answer['stopped_by']}: {answer['sentence']}")
            print(f"{letter}: Guardian's design check is passed in its five checks. {answer['design']['why']}")
            for caveat in answer["caveats"]:
                print(f"   caveat: {caveat}")
            folder = work / letter
            folder.mkdir()
            for name in ("counts.csv", "samples.csv"):
                os.symlink(Path("..") / name, folder / name)          # relative, so that it holds inside a container too
            (folder / answer["script_name"]).write_text(answer["script"], encoding="utf-8")
            command = [shutil.which("Rscript"), "--vanilla", answer["script_name"]] if image is None else [
                "docker", "run", "--rm", "--platform", "linux/amd64", "--memory", "2500m", "--volume", f"{work}:/work",
                "--workdir", f"/work/{letter}", image, "Rscript", "--vanilla", answer["script_name"]]
            began = time.monotonic()
            done = subprocess.run(command, cwd=folder, capture_output=True, text=True)
            print(f"   the script ran {time.monotonic() - began:.0f} seconds" + ("" if image is None else f" in the image {image}"))
            if done.returncode != 0:
                raise SystemExit(f"Analysis {letter}: the script ended with status {done.returncode}.\n{done.stderr[-2000:]}")
            if done.stderr.strip():
                print("   the packages said: " + " ".join(done.stderr.split())[:600])
            stored = OUTPUTS / analysis["folder"]
            stored.mkdir(parents=True, exist_ok=True)
            with open(folder / "results.csv", "rb") as source, open(stored / "results.csv.gz", "wb") as target:
                with gzip.GzipFile(filename="", fileobj=target, mode="wb", mtime=0) as packed:
                    packed.write(source.read())
            for name in ("diagnostics.json", "session_info.txt", answer["script_name"]):
                shutil.copyfile(folder / name, stored / name)
            print(f"   stored in {stored.relative_to(REPLICATION)}")


# -------------------------------------------------------------------------------------------------
# The numbers that are reported, from the stored results of each gene
# -------------------------------------------------------------------------------------------------

def results_of(letter):
    """The stored results of an analysis: for every gene kept, its log2 fold change and its adjusted p-value (or None)."""
    with gzip.open(OUTPUTS / ANALYSES[letter]["folder"] / "results.csv.gz", "rt", newline="") as handle:
        return {row["gene"]: (float(row["log2_fold_change"]), None if row["adjusted_p_value"] == "" else float(row["adjusted_p_value"]),
                              row["p_value"] != "")
                for row in csv.DictReader(handle)}


def samples_in(letter):
    """The samples of an analysis: those that its stored script names."""
    script = (OUTPUTS / ANALYSES[letter]["folder"] / "count_model_analysis.R").read_text(encoding="utf-8")
    return re.findall(r'"([^"]+)"', re.search(r"^SAMPLES <- c\((.*)\)$", script, re.M).group(1))


def called(result):
    return result[1] is not None and result[1] < ALPHA


def same_direction(new, old):
    """True where two log2 fold changes have the same sign, and neither is zero."""
    return (new > 0 and old > 0) or (new < 0 and old < 0)


def versions_of(letter):
    lines = (OUTPUTS / ANALYSES[letter]["folder"] / "session_info.txt").read_text(encoding="utf-8").splitlines()
    return lines[:lines.index("")]


def summary():
    sheet = the_sheet()
    results = {letter: results_of(letter) for letter in ANALYSES}
    analyses = {}
    patient_of = {row["sample_title"]: row["patient_id"] for row in sheet}
    for letter, analysis in ANALYSES.items():
        diagnostics = json.loads((OUTPUTS / analysis["folder"] / "diagnostics.json").read_text(encoding="utf-8"))
        kept = results[letter]
        patients = [patient_of[title] for title in samples_in(letter)]
        if (len(patients), len(set(patients))) != (diagnostics["samples"], diagnostics["subjects"]):
            raise SystemExit(f"Analysis {letter}: the stored script does not name the samples that the diagnostics count.")
        analyses[letter] = {
            "engine": diagnostics["engine"], "design": diagnostics["design"], "samples": diagnostics["samples"], "patients": diagnostics["subjects"],
            "samples_of_each_tissue": diagnostics["samples_of_each_condition"], "genes_read": diagnostics["genes_read"], "genes_kept": len(kept),
            "genes_with_a_p_value": sum(result[2] for result in kept.values()),
            "genes_without_a_p_value": sum(not result[2] for result in kept.values()),
            "genes_called": sum(called(result) for result in kept.values()),
            "consensus_correlation": diagnostics["consensus_correlation"],
            "most_samples_of_one_patient": max(patients.count(patient) for patient in set(patients)),
            "versions": versions_of(letter),
        }
        counted = {key: diagnostics[key] for key in ("genes_kept", "genes_with_a_p_value", "genes_without_a_p_value", "genes_called")}
        if counted != {key: analyses[letter][key] for key in counted}:
            raise SystemExit(f"Analysis {letter}: the diagnostics count {counted}, and the stored results give other numbers.")
    agreement = {}
    for first, second in PAIRS:
        both = sorted(set(results[first]) & set(results[second]))
        rho = stats.spearmanr([results[first][gene][0] for gene in both], [results[second][gene][0] for gene in both]).statistic
        agreement[f"{first} and {second}"] = {"genes_kept_in_both": len(both), "spearman_rho": round(float(rho), 6)}
    # Not named in the plan before the results were seen (the note of 14 December 2026 under it): the genes that both
    # analyses of a pair call, and how many of them change in the same direction in both.
    overlap = {}
    for first, second in PAIRS:
        kept = [gene for gene in results[first] if gene in results[second]]
        by_first = [gene for gene in kept if called(results[first][gene])]
        by_second = [gene for gene in kept if called(results[second][gene])]
        both = [gene for gene in by_first if called(results[second][gene])]
        overlap[f"{first} and {second}"] = {
            "called_in_both": len(both),
            "in_the_same_direction": sum(same_direction(results[first][gene][0], results[second][gene][0]) for gene in both),
            # Added on 15 December 2026 (the line of that day in the note under the plan): what each of the two calls among the
            # genes kept in both, and the number that both would call if the two lists were unrelated: the two counts,
            # multiplied, and divided by the number of genes kept in both.
            "called_by_the_first": len(by_first), "called_by_the_second": len(by_second),
            "expected_in_both_if_unrelated": round(len(by_first) * len(by_second) / len(kept), 1)}
    with open(OLD, newline="", encoding="utf-8") as handle:
        old = list(csv.DictReader(handle))
    old_calls = {}
    for name, column in OLD_CALLS.items():
        calls = {row["ensembl_gene_id"]: float(row["log2_fold_change"]) for row in old if float(row[column]) < ALPHA}
        old_calls[name] = {"calls": len(calls)}
        for letter in ("A", "B"):
            tested = [gene for gene in calls if gene in results[letter]]
            again = [gene for gene in tested if called(results[letter][gene])]
            old_calls[name][letter] = {
                "tested": len(tested), "called": len(again),
                "keep_their_call": sum(same_direction(results[letter][gene][0], calls[gene]) for gene in again)}
    tissues = tissues_of(sheet)
    return {
        "data": {"accession": "GSE271517", "file": COUNTS.name, "md5": COUNTS_MD5, "samples": len(sheet), "patients": len(tissues),
                 "patients_with_both_tissues": sum(len(of) == 2 for of in tissues.values()),
                 "patients_with_a_primary_only": sum(of == {AGAINST} for of in tissues.values()),
                 "patients_with_a_metastasis_only": sum(of == {LEVEL} for of in tissues.values())},
        "contrast": {"level": LEVEL, "against": AGAINST}, "alpha": ALPHA,
        "analyses": analyses, "agreement_of_the_log2_fold_changes": agreement, "genes_called_by_both_analyses_of_a_pair": overlap,
        "calls_of_the_old_per_gene_tests": old_calls,
    }


def as_text(numbers):
    return json.dumps(numbers, indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description="The RNA-seq study (GSE271517) by four count-model analyses.")
    parser.add_argument("--run", action="store_true", help="run the four analyses again (needs R with edgeR, limma, DESeq2 and jsonlite)")
    parser.add_argument("--write-summary", action="store_true", help="write summary.json again from the stored results; no analysis is run")
    parser.add_argument("--in-the-image", metavar="IMAGE", help="with --run: run each script by the Rscript of this Docker image")
    arguments = parser.parse_args()
    if arguments.run and arguments.write_summary:
        parser.error("--write-summary runs no analysis: give it without --run")
    if arguments.in_the_image and not arguments.run:
        parser.error("--in-the-image is given with --run")
    if arguments.run:
        before = {letter: results_of(letter) for letter in ANALYSES} if all(
            (OUTPUTS / analysis["folder"] / "results.csv.gz").exists() for analysis in ANALYSES.values()) else None
        run_the_four(arguments.in_the_image)
        if before is not None:
            same = all(before[letter] == results_of(letter) for letter in ANALYSES)
            print("The results of every gene are those that were stored before." if same else
                  "THE RESULTS DIFFER from those that were stored before: see the versions in session_info.txt.")
    numbers = summary()
    file = OUTPUTS / "summary.json"
    if arguments.write_summary or (arguments.run and not file.exists()):
        file.write_text(as_text(numbers), encoding="utf-8")
        print(f"written: {file.relative_to(REPLICATION)}")
    print(f"\n{'':3}{'engine':11}{'design':14}{'samples':>8}{'patients':>9}{'genes kept':>11}{'called':>8}{'no p-value':>11}")
    for letter, row in numbers["analyses"].items():
        print(f"{letter:3}{row['engine']:11}{row['design']:14}{row['samples']:>8}{row['patients']:>9}{row['genes_kept']:>11}"
              f"{row['genes_called']:>8}{row['genes_without_a_p_value']:>11}")
    print("\nSpearman's rho of the log2 fold changes, over the genes kept in both:")
    for pair, row in numbers["agreement_of_the_log2_fold_changes"].items():
        print(f"   {pair}: {row['spearman_rho']:.3f} ({row['genes_kept_in_both']} genes)")
    print("\nThe genes that both analyses of a pair call:")
    for pair, row in numbers["genes_called_by_both_analyses_of_a_pair"].items():
        print(f"   {pair}: {row['called_in_both']} ({row['in_the_same_direction']} of them in the same direction)")
    print("\nAmong the genes kept in both, what each of the two calls, and what both would call if the two lists were unrelated:")
    for pair, row in numbers["genes_called_by_both_analyses_of_a_pair"].items():
        print(f"   {pair}: {row['called_by_the_first']} and {row['called_by_the_second']}; {row['expected_in_both_if_unrelated']} if unrelated")
    print("\nThe most samples that one patient gives: " + ", ".join(
        f"{letter} {row['most_samples_of_one_patient']} of {row['samples']}" for letter, row in numbers["analyses"].items()))
    print("\nThe calls of the old per-gene tests:")
    for name, row in numbers["calls_of_the_old_per_gene_tests"].items():
        for letter in ("A", "B"):
            print(f"   {name}, {row['calls']} calls; in {letter}: {row[letter]['tested']} tested, {row[letter]['called']} called, "
                  f"{row[letter]['keep_their_call']} keep their call")
    if as_text(numbers) != file.read_text(encoding="utf-8"):
        print(f"\nFAILED: these numbers are not those of {file.relative_to(REPLICATION)}.")
        return 1
    print(f"\nVERIFIED: every number is that of {file.relative_to(REPLICATION)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
