"""
Count models for a table of RNA-seq counts: five checks, the design, and the script
====================================================================================

A request holds a table of raw counts (genes by samples) and, for every sample, its condition
and the subject it comes from (the patient, the animal, the culture). Before any model, five
checks are made, in this order:

    1. raw_counts        The table holds raw counts: whole numbers, none negative.
    2. replicates        Every condition has at least two samples. Fewer than three is a caveat.
    3. unit_of_analysis  The unit is declared: a subject for every sample, or the statement that
                         every sample is another subject.
    4. design            Repeated subjects are in the design. Every subject gave every condition:
                         the paired design. Subjects gave unequal sets of samples: two designs
                         take that into account, and the request names one of them. The
                         independent design is never fitted to repeated subjects.
    5. estimable         The design can be estimated: it has full rank, and the condition is not
                         confounded with the batch. (With the subject it cannot be confounded
                         here: check 4 gives the paired design only to subjects who gave every
                         condition.)

The design is chosen from what was declared. No model is chosen by a test on the data.

Then the count-model runner (``count_model_runner.R``: edgeR, DESeq2 or limma-voom) is run where
R and the three packages are installed. Where they are not, the answer holds the checks, the
design and the script, and says that the analysis was not run here. In both cases the answer
carries the script of the analysis: the runner as the site runs it, with the design of the
request written into it. Beside the two files (counts.csv and samples.csv) it gives the same
results outside the site.

Nothing of a request becomes part of the script or of a file name but names that hold letters,
digits, dots, dashes and underscores only, and numbers.
"""

import csv
import functools
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

RUNNER = Path(__file__).with_name("count_model_runner.R")
SCRIPT_NAME = "count_model_analysis.R"
ENGINES = ("edger_ql", "deseq2", "limma_voom")
DESIGNS = ("independent", "paired", "random_block")
CHECKS = ("raw_counts", "replicates", "unit_of_analysis", "design", "estimable")
PACKAGES = ("edgeR", "limma", "DESeq2", "jsonlite")
A_NAME = re.compile(r"[A-Za-z0-9._-]+")
LARGEST_COUNT = 2 ** 31 - 1
SECONDS_FOR_THE_RUNNER = 900

NOT_COUNTS = "Counts per million, TPM, FPKM and logarithms are not counts."
FROM_VERY_LITTLE = "With fewer than three in a condition the variation between samples is estimated from very little."
HOW_TO_DECLARE = (
    'Send "subjects": the patient, animal or culture that each sample comes from, one for every sample, in '
    'the order of the samples. If every sample comes from another one, send "declared_independent": true instead.'
)
NOT_RUN_HERE = (
    "The analysis was not run here: R with the packages edgeR, limma and DESeq2 is not installed on this server. "
    "The script in this answer runs it outside the site, beside counts.csv and samples.csv."
)


class Unreadable(ValueError):
    """A request that cannot be read: the caller's to correct, before any check."""


class Stopped(Exception):
    """A check that the data or the design do not pass. The analysis does not run."""

    def __init__(self, check, sentence, **more):
        super().__init__(sentence)
        self.check, self.sentence, self.more = check, sentence, more


# -------------------------------------------------------------------------------------------------
# Reading the request
# -------------------------------------------------------------------------------------------------

def _names(data, key, what, needed=True):
    values = data.get(key)
    if values is None and not needed:
        return None
    if not isinstance(values, (list, tuple)) or not values or not all(isinstance(value, str) for value in values):
        raise Unreadable(f'"{key}" must be a list of names: {what}.')
    bad = [index for index, value in enumerate(values) if not A_NAME.fullmatch(value)]
    if bad:
        raise Unreadable(
            f'A name may hold letters (A to Z, a to z), digits, dots, dashes and underscores, and nothing else. Entry {bad[0] + 1} '
            f'of "{key}" does not' + ("." if len(bad) == 1 else f"; it is the first of {len(bad)}."))
    return list(values)


def read(data):
    """The request as a dictionary of checked pieces. Raises Unreadable."""
    if not isinstance(data, dict):
        raise Unreadable("The request must be one object.")
    genes = _names(data, "gene_names", "one for every row of the table")
    samples = _names(data, "sample_names", "one for every column of the table")
    for key, values in (("gene_names", genes), ("sample_names", samples)):
        if len(set(values)) != len(values):
            raise Unreadable(f'A name occurs twice in "{key}".')
    counts = data.get("counts")
    if (not isinstance(counts, (list, tuple)) or len(counts) != len(genes)
            or not all(isinstance(row, (list, tuple)) and len(row) == len(samples) for row in counts)):
        raise Unreadable('"counts" must be a table with a row for every gene and a value for every sample.')

    sheet = {"condition": _names(data, "conditions", "the condition of every sample")}
    for key, column in (("subjects", "subject"), ("batches", "batch")):
        values = _names(data, key, f"the {column} of every sample", needed=False)
        if values is not None:
            sheet[column] = values
    for column, values in sheet.items():
        if len(values) != len(samples):
            raise Unreadable(f"There must be one {column} for every sample: {len(samples)} samples, {len(values)} given.")

    declared = data.get("declared_independent")
    if declared is not None and not isinstance(declared, bool):
        raise Unreadable('"declared_independent" must be true or false.')

    contrast = data.get("contrast")
    if (not isinstance(contrast, dict) or set(contrast) != {"level", "against"}
            or not all(isinstance(contrast[key], str) for key in contrast)):
        raise Unreadable('"contrast" must name two conditions: {"level": one, "against": the other}.')
    # (the conditions of the samples are names, so a contrast of two of them holds names)
    if contrast["level"] == contrast["against"] or not {contrast["level"], contrast["against"]} <= set(sheet["condition"]):
        raise Unreadable('"contrast" needs two different conditions of the samples, one as "level" and one as "against".')

    engine = data.get("engine")
    if engine is not None and engine not in ENGINES:
        raise Unreadable('"engine" must be edger_ql, deseq2 or limma_voom.')
    design = data.get("design")
    if design is not None and design not in DESIGNS:
        raise Unreadable('"design" must be independent, paired or random_block.')
    alpha = data.get("alpha", 0.05)
    if not isinstance(alpha, (int, float)) or not 0 < alpha < 1:
        raise Unreadable('"alpha" must be a number above 0 and below 1.')

    return {"genes": genes, "samples": samples, "counts": counts, "sheet": sheet, "declared_independent": declared,
            "contrast": {"level": contrast["level"], "against": contrast["against"]}, "engine": engine, "design": design,
            "alpha": float(alpha)}


# -------------------------------------------------------------------------------------------------
# The five checks
# -------------------------------------------------------------------------------------------------

def _is_a_count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    # (a value that is not a number, which JSON can hold as NaN, is in no range)
    return 0 <= value <= LARGEST_COUNT and float(value).is_integer()


def check_raw_counts(request):
    genes, samples, counts = request["genes"], request["samples"], request["counts"]
    bad = [(row, column) for row, values in enumerate(counts) for column, value in enumerate(values) if not _is_a_count(value)]
    if bad:
        row, column = bad[0]
        raise Stopped("raw_counts", (
            f"A count model needs raw counts: whole numbers of zero or more. {len(bad)} of the {len(genes) * len(samples)} values are "
            f"not; the first is gene {genes[row]} in sample {samples[column]}. {NOT_COUNTS}"))
    empty = [name for column, name in enumerate(samples) if not any(values[column] for values in counts)]
    if empty:
        raise Stopped("raw_counts", (
            f"Every sample needs reads, and {len(empty)} of the {len(samples)} samples have none: all their counts are 0. "
            f"The first is sample {empty[0]}."))
    return f"The table holds raw counts: {len(genes)} genes by {len(samples)} samples, whole numbers of zero or more."


def check_replicates(request, caveats):
    sizes = {}
    for condition in request["sheet"]["condition"]:
        sizes[condition] = sizes.get(condition, 0) + 1
    alone = [condition for condition, size in sizes.items() if size < 2]
    if alone:
        raise Stopped("replicates", f"Every condition needs at least two samples, and the condition {alone[0]} has one.")
    for condition, size in sizes.items():
        if size < 3:
            caveats.append(f"The condition {condition} has two samples. " + FROM_VERY_LITTLE)
    return "Every condition has at least two samples: " + ", ".join(f"{condition} {size}" for condition, size in sizes.items()) + "."


def check_unit_of_analysis(request):
    subjects, declared = request["sheet"].get("subject"), request["declared_independent"]
    if subjects is not None and declared:
        raise Stopped("unit_of_analysis", 'Send "subjects" or "declared_independent": true, not both.')
    if subjects is None and not declared:
        raise Stopped("unit_of_analysis", "The unit of analysis is not declared, so no model is fitted. " + HOW_TO_DECLARE,
                      how_to_declare=HOW_TO_DECLARE)
    if subjects is None:
        return "Every sample is another subject: declared with the request."
    return f"The subject of every sample is given: {len(set(subjects))} subjects for {len(subjects)} samples."


def _offered(request):
    """The two designs that take unequal sets of samples into account, each with what it uses."""
    sheet = request["sheet"]
    subjects, conditions = sheet["subject"], sheet["condition"]
    every = set(conditions)
    gave = {}
    for subject, condition in zip(subjects, conditions):
        gave.setdefault(subject, set()).add(condition)
    complete = {subject for subject in gave if gave[subject] == every}
    use = [index for index, subject in enumerate(subjects) if subject in complete]
    offered = [{"design": "random_block", "engine": "limma_voom", "samples": len(subjects), "subjects": len(gave),
                "what": "all samples, with the subject as a random block"}]
    if len(complete) >= 2:
        offered.append({"design": "paired", "engine": "edger_ql, deseq2 or limma_voom", "samples": len(use), "subjects": len(complete),
                        "what": "the samples of the subjects who gave every condition, with the subject and the condition in the model"})
    return offered, use


def check_design(request):
    """The design that follows from what was declared, the samples it uses, and the sentence."""
    sheet, named, engine = request["sheet"], request["design"], request["engine"]
    everyone = list(range(len(request["samples"])))
    subjects = sheet.get("subject")
    if subjects is None or len(set(subjects)) == len(subjects):
        why = ("Every sample is another subject (declared): the independent design." if subjects is None else
               "The subjects are all different: the independent design.")
        chosen, use, offered = "independent", everyone, None
    else:
        repeated = sum(1 for subject in set(subjects) if subjects.count(subject) > 1)
        offered, complete = _offered(request)
        if len(complete) == len(subjects):
            chosen, use, offered = "paired", everyone, None
            why = "Every subject gave every condition: the paired design, with the subject and the condition in the model."
        else:
            if named == "independent":
                raise Stopped("design", (
                    f"The independent design is not fitted to subjects who gave more than one sample: {repeated} of the "
                    f"{len(set(subjects))} subjects did."), offered=offered)
            if named not in [offer["design"] for offer in offered]:
                says = " ".join(f'"{offer["design"]}": {offer["what"]} ({offer["samples"]} samples of {offer["subjects"]} subjects).'
                                for offer in offered)
                raise Stopped("design", (
                    f'Subjects gave unequal sets of samples, so the request names the design in "design". {says}'
                    + ("" if len(offered) == 2 else " No two subjects gave every condition, so there is no paired design.")),
                    offered=offered)
            chosen = named
            use = everyone if named == "random_block" else complete
            picked = next(offer for offer in offered if offer["design"] == named)
            why = (f"Subjects gave unequal sets of samples. The request names the design: {picked['what']} "
                   f"({picked['samples']} samples of {picked['subjects']} subjects).")
    if named is not None and named != chosen:
        raise Stopped("design", (
            f'The design follows from what was declared, and it is {chosen}: {why} Leave "design" out, or name that one.'),
            offered=offered)
    if chosen == "random_block" and engine not in (None, "limma_voom"):
        raise Stopped("design", "A random block is fitted by limma_voom only. Leave \"engine\" out, or name limma_voom.", offered=offered)
    return chosen, use, why, offered


def _columns(values):
    levels = list(dict.fromkeys(values))
    return [[1.0 if value == level else 0.0 for level in levels[1:]] for value in values]


def _full_rank(*blocks):
    rows = [[1.0] + [x for block in blocks for x in block[index]] for index in range(len(blocks[0]))]
    model = np.array(rows, dtype=float)
    return int(np.linalg.matrix_rank(model)) == model.shape[1], model.shape


def check_estimable(design, sheet):
    cannot = "The design cannot be estimated: "
    condition = _columns(sheet["condition"])
    if "batch" in sheet and not _full_rank(_columns(sheet["batch"]), condition)[0]:
        raise Stopped("estimable", cannot + "the condition is confounded with the batch, so a difference between the conditions "
                                            "cannot be told from a difference between the batches.")
    blocks = [_columns(sheet["subject"])] if design == "paired" else ([_columns(sheet["batch"])] if "batch" in sheet else [])
    full, (samples, coefficients) = _full_rank(*blocks, condition)
    if not full:
        raise RuntimeError("a design that the checks chose does not have full rank")
    if samples - coefficients < 1:
        raise Stopped("estimable", cannot + "it has as many coefficients as there are samples, so nothing is left from which to "
                                            "estimate the variation between samples.")
    return f"The design can be estimated: {coefficients} coefficients for {samples} samples."


# -------------------------------------------------------------------------------------------------
# The script of the analysis
# -------------------------------------------------------------------------------------------------

def _r_text(value):
    if not A_NAME.fullmatch(value):
        raise ValueError("only a name of letters, digits, dots, dashes and underscores is written into the script")
    return f'"{value}"'


def design_json(analysis):
    return json.dumps({"engine": analysis["engine"], "design": analysis["design"], "contrast": analysis["contrast"],
                       "alpha": analysis["alpha"]})


def exported_script(analysis):
    """The runner as the site runs it, with this analysis written under it."""
    runner = RUNNER.read_text(encoding="utf-8")
    call = "main(commandArgs(trailingOnly = TRUE))\n"
    if not runner.endswith(call) or runner.count(call) != 1:
        raise RuntimeError("the runner does not end in its one call")
    for name in analysis["samples"] + analysis["columns"] + [analysis["engine"], analysis["design"]] + list(analysis["contrast"].values()):
        _r_text(name)
    contrast = analysis["contrast"]
    in_words = {"independent": "the condition" + (" and the batch" if "batch" in analysis["columns"] else ""),
                "paired": "the subject and the condition",
                "random_block": "the condition" + (" and the batch" if "batch" in analysis["columns"] else "") + ", with the subject as a random block"}
    head = f"""#!/usr/bin/env Rscript
# The analysis of one request to StickForStats, to be run outside the site.
#
#     Rscript --vanilla {SCRIPT_NAME} [FOLDER]
#
# FOLDER (the folder it is run in, if none is named) holds two files:
#   counts.csv    A line of sample names, then a line for every gene: its name and its raw count
#                 in every sample.
#   samples.csv   The columns sample and condition, the column subject unless every sample is
#                 another subject, and the column batch if the analysis has one.
# The script writes results.csv, diagnostics.json and session_info.txt into FOLDER, and the three
# files that the model read into FOLDER/count_model_run. The two files may hold more samples than
# this analysis uses, and samples.csv more columns. What the runner refuses, the script refuses:
# it then writes refusal.json, with the sentence, and nothing else.
#
# This analysis: engine {analysis["engine"]}; design {analysis["design"]} ({in_words[analysis["design"]]});
# {contrast["level"]} against {contrast["against"]}; alpha {analysis["alpha"]!r}; {len(analysis["samples"])} samples.
#
# Everything from the next line to the line "This analysis" is the count-model runner of
# StickForStats, as the site runs it.

"""
    tail = f"""
# ---------------------------------------------------------------------------------------------
# This analysis.
# ---------------------------------------------------------------------------------------------

DESIGN <- '{design_json(analysis)}'
SAMPLES <- c({", ".join(_r_text(name) for name in analysis["samples"])})
COLUMNS <- c({", ".join(_r_text(name) for name in analysis["columns"])})
EVERY_SAMPLE_IS_ANOTHER_SUBJECT <- {"TRUE" if analysis["every_sample_is_another_subject"] else "FALSE"}

this_analysis <- function(folder) {{
  output_folder <<- folder
  unlink(file.path(folder, OUTPUTS))
  counts <- read_a_table(folder, "counts.csv")
  sheet <- read_a_table(folder, "samples.csv")
  needed <- if (EVERY_SAMPLE_IS_ANOTHER_SUBJECT) setdiff(COLUMNS, "subject") else COLUMNS
  if (!all(needed %in% names(sheet))) {{
    refuse("columns_of_the_samples", sprintf("samples.csv must have the columns %s.", paste(needed, collapse = ", ")))
  }}
  check_no_name_twice(names(counts)[-1], "A sample occurs twice in counts.csv")
  check_no_name_twice(sheet[["sample"]], "A sample occurs twice in samples.csv")
  absent <- c(sum(!SAMPLES %in% names(counts)[-1]), sum(!SAMPLES %in% sheet[["sample"]]))
  if (any(absent > 0)) {{
    refuse("samples_differ", sprintf(
      "counts.csv and samples.csv must hold the %d samples of this analysis. %d of them are not in counts.csv, and %d are not in samples.csv.",
      length(SAMPLES), absent[1], absent[2]))
  }}
  sheet <- sheet[match(SAMPLES, sheet[["sample"]]), , drop = FALSE]
  if (EVERY_SAMPLE_IS_ANOTHER_SUBJECT) sheet[["subject"]] <- sheet[["sample"]]
  run <- file.path(folder, "count_model_run")
  dir.create(run, showWarnings = FALSE)
  write.csv(counts[c(1, 1 + match(SAMPLES, names(counts)[-1]))], file.path(run, "counts.csv"), row.names = FALSE)
  write.csv(sheet[COLUMNS], file.path(run, "samples.csv"), row.names = FALSE)
  writeLines(DESIGN, file.path(run, "design.json"))
  main(c(run, folder))
}}

arguments <- commandArgs(trailingOnly = TRUE)
this_analysis(if (length(arguments) > 0) arguments[1] else ".")
"""
    return head + runner[: -len(call)] + tail.lstrip("\n")


# -------------------------------------------------------------------------------------------------
# Running the runner
# -------------------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def r_is_here():
    """True where Rscript and the packages of the runner are installed. Asked once."""
    rscript = shutil.which("Rscript")
    if rscript is None:
        return False
    asked = subprocess.run(
        [rscript, "--vanilla", "-e", "cat(all(vapply(commandArgs(TRUE), function(p) length(find.package(p, quiet = TRUE)) > 0, TRUE)))",
         *PACKAGES], capture_output=True, text=True, timeout=120)
    return asked.returncode == 0 and asked.stdout.strip() == "TRUE"


def write_the_files(folder, analysis, request):
    """counts.csv, samples.csv and design.json of the analysis, as the runner reads them."""
    folder = Path(folder)
    columns = [request["samples"].index(name) for name in analysis["samples"]]
    with open(folder / "counts.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["gene"] + analysis["samples"])
        for gene, values in zip(request["genes"], request["counts"]):
            writer.writerow([gene] + [values[column] for column in columns])
    with open(folder / "samples.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(analysis["columns"])
        for row in analysis["sheet"]:
            writer.writerow([row[column] for column in analysis["columns"]])
    (folder / "design.json").write_text(design_json(analysis) + "\n", encoding="utf-8")


def _number(text):
    return None if text == "" else float(text)


def run_the_runner(analysis, request):
    """The runner's three outputs, or Stopped with the runner's own sentence."""
    with tempfile.TemporaryDirectory(prefix="count_models_") as work:
        asked, answered = Path(work) / "asked", Path(work) / "answered"
        asked.mkdir()
        write_the_files(asked, analysis, request)
        done = subprocess.run([shutil.which("Rscript"), "--vanilla", str(RUNNER), str(asked), str(answered)],
                              capture_output=True, text=True, timeout=SECONDS_FOR_THE_RUNNER)
        if done.returncode == 2:
            refusal = json.loads((answered / "refusal.json").read_text(encoding="utf-8"))
            raise Stopped("runner", refusal["sentence"], refused=refusal["refused"])
        if done.returncode != 0:
            raise RuntimeError("the count-model runner stopped: " + " ".join(done.stderr.strip().splitlines()[-3:]))
        with open(answered / "results.csv", newline="", encoding="utf-8") as handle:
            results = [{"gene": row["gene"], **{key: _number(row[key]) for key in row if key != "gene"}} for row in csv.DictReader(handle)]
        return {"results": results,
                "diagnostics": json.loads((answered / "diagnostics.json").read_text(encoding="utf-8")),
                "versions": (answered / "session_info.txt").read_text(encoding="utf-8"),
                "said_by_the_packages": done.stderr.strip() or None}


# -------------------------------------------------------------------------------------------------
# One request
# -------------------------------------------------------------------------------------------------

def _stopped(answer, stop):
    answer.update(status="stopped", stopped_by=stop.check, sentence=stop.sentence, script=None, script_name=None)
    if "offered" in stop.more:
        answer["design"] = {"design": None, "offered": stop.more["offered"]}
    if "how_to_declare" in stop.more:
        answer["how_to_declare"] = stop.more["how_to_declare"]
    if "refused" in stop.more:
        answer["refused_by_the_runner"] = stop.more["refused"]


def prepare(data):
    """The five checks, the design and the script of one request. No model is run.

    Returns the answer so far, and the analysis and the request as the runner takes them; the
    analysis is None where a check stopped the request. Raises Unreadable for a request that
    cannot be read.
    """
    request = read(data)
    answer = {"status": None, "checks": [], "stopped_by": None, "sentence": None, "caveats": [], "design": None,
              "contrast": request["contrast"], "alpha": request["alpha"], "summary": None, "results": None, "diagnostics": None,
              "versions": None, "script": None, "script_name": None}
    done, analysis = {}, None
    try:
        done["raw_counts"] = check_raw_counts(request)
        done["replicates"] = check_replicates(request, answer["caveats"])
        done["unit_of_analysis"] = check_unit_of_analysis(request)
        design, use, why, offered = check_design(request)
        done["design"] = why
        names = [request["samples"][index] for index in use]
        sheet = {column: [values[index] for index in use] for column, values in request["sheet"].items()}
        for condition in dict.fromkeys(sheet["condition"]):
            # (said already by the second check where the request has no more of them)
            if sheet["condition"].count(condition) < 3 and request["sheet"]["condition"].count(condition) >= 3:
                answer["caveats"].append(f"Of the {len(use)} samples that this design uses, the condition {condition} has two. " + FROM_VERY_LITTLE)
        every_sample_is_another_subject = "subject" not in sheet
        if every_sample_is_another_subject:
            sheet["subject"] = list(names)
        done["estimable"] = check_estimable(design, sheet)
        columns = ["sample", "condition", "subject"] + (["batch"] if "batch" in sheet else [])
        analysis = {
            "engine": request["engine"] or ("limma_voom" if design == "random_block" else "edger_ql"), "design": design,
            "contrast": request["contrast"], "alpha": request["alpha"], "samples": names, "columns": columns,
            "every_sample_is_another_subject": every_sample_is_another_subject,
            "sheet": [{"sample": name, **{column: sheet[column][position] for column in columns[1:]}} for position, name in enumerate(names)],
        }
        answer["design"] = {"design": design, "engine": analysis["engine"], "why": why, "samples": len(names),
                            "subjects": len(set(sheet["subject"])), "offered": offered,
                            "terms": {"independent": (["batch"] if "batch" in sheet else []) + ["condition"],
                                      "paired": ["subject", "condition"],
                                      "random_block": (["batch"] if "batch" in sheet else []) + ["condition"]}[design],
                            "random_block": "subject" if design == "random_block" else None}
        answer["script"], answer["script_name"] = exported_script(analysis), SCRIPT_NAME
    except Stopped as stop:
        _stopped(answer, stop)
    for check in CHECKS:
        if check in done:
            answer["checks"].append({"check": check, "outcome": "passed", "sentence": done[check]})
        elif answer["stopped_by"] == check:
            answer["checks"].append({"check": check, "outcome": "failed", "sentence": answer["sentence"]})
        else:
            answer["checks"].append({"check": check, "outcome": "not_reached", "sentence": None})
    return answer, analysis, request


def analyse(data):
    """The answer to one request: the checks, the design and the script, and the analysis where R
    is installed. Raises Unreadable for a request that cannot be read."""
    answer, analysis, request = prepare(data)
    if analysis is None:
        return answer
    if not r_is_here():
        answer["status"], answer["sentence"] = "not_run_here", NOT_RUN_HERE
        return answer
    try:
        ran = run_the_runner(analysis, request)
    except Stopped as stop:
        _stopped(answer, stop)
        return answer
    diagnostics = ran["diagnostics"]
    answer.update(status="ran", results=ran["results"], diagnostics=diagnostics, versions=ran["versions"])
    answer["summary"] = {key: diagnostics[key] for key in ("genes_read", "genes_kept", "genes_with_a_p_value",
                                                           "genes_without_a_p_value", "genes_called")}
    if ran["said_by_the_packages"]:
        answer["caveats"].append("The packages said: " + " ".join(ran["said_by_the_packages"].split()))
    answer["caveats"].extend(diagnostics["notes"])
    return answer
