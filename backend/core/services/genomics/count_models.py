"""
Count models for a table of RNA-seq counts: the request, the design, the script and the run
===========================================================================================

A request holds a table of raw counts (genes by samples) and, for every sample, its condition
and the subject it comes from (the patient, the animal, the culture). ``read`` reads it. Before
any model, Guardian's design check is made (``core.guardian.design_check``: five checks, in their
order; a route asks it through the bridge, ``api.v1.guardian_first.ask_about_a_design``). This
module makes no check of its own: it takes what the design check found, and from it builds the
answer, the analysis as the runner takes it, and the script.

The design is chosen from what was declared. No model is chosen by a test on the data.

No model is run inside a request. Where the site runs count models (the setting
``COUNT_MODELS_RUN_HERE``, and R with the three packages installed), a request that passes the
design check becomes a job (``count_model_jobs``), and the count-model runner
(``count_model_runner.R``: edgeR, DESeq2 or limma-voom) is run for it by a worker. Where the site
does not, the answer holds the design check, the design and the script, and says that the
analysis was not run here. In both cases the answer carries the script of the analysis: the
runner as the site runs it, with the design of the request written into it. Beside the two files
(counts.csv and samples.csv) it gives the same results outside the site.

Nothing of a request becomes part of the script or of a file name but names that hold letters,
digits, dots, dashes and underscores only, and numbers.
"""

import csv
import functools
import io
import json
import re
import shutil
import subprocess
from pathlib import Path

from core.guardian.design_check import DESIGNS

RUNNER = Path(__file__).with_name("count_model_runner.R")
SCRIPT_NAME = "count_model_analysis.R"
# The sample sheet of an analysis under the name by which the exported script reads it.
SAMPLE_SHEET_NAME = "samples.csv"
ENGINES = ("edger_ql", "deseq2", "limma_voom")
PACKAGES = ("edgeR", "limma", "DESeq2", "jsonlite")
A_NAME = re.compile(r"[A-Za-z0-9._-]+")

THE_SCRIPT_RUNS_IT = "The script in this answer runs it outside the site, beside counts.csv and samples.csv."
NOT_RUN_HERE = {
    "not_run_on_this_server": "The analysis was not run here: count models are not run on this server. " + THE_SCRIPT_RUNS_IT,
    "r_is_not_installed": ("The analysis was not run here: R with the packages edgeR, limma and DESeq2 is not installed on this server. "
                           + THE_SCRIPT_RUNS_IT),
}


class Unreadable(ValueError):
    """A request that cannot be read: the caller's to correct, before any check."""


class Stopped(Exception):
    """What the runner refuses, in its own sentence. The analysis does not run."""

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
    with open(folder / SAMPLE_SHEET_NAME, "w", newline="", encoding="utf-8") as handle:
        handle.write(sample_sheet(analysis))
    (folder / "design.json").write_text(design_json(analysis) + "\n", encoding="utf-8")


def sample_sheet(analysis):
    """The sample sheet of an analysis as the runner and the exported script read it: the text of samples.csv.

    It is made from the columns that the request named: whatever the columns of the uploaded sheet are called, here
    they are `sample`, `condition` and `subject`, and `batch` where the analysis has one. It holds the samples that
    the design uses, in the order of the analysis.
    """
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(analysis["columns"])
    for row in analysis["sheet"]:
        writer.writerow([row[column] for column in analysis["columns"]])
    return text.getvalue()


def _number(text):
    return None if text == "" else float(text)


def run_the_runner(asked, answered, seconds):
    """The runner's three outputs for the files of one analysis, or Stopped with the runner's own sentence.

    `asked` holds counts.csv, samples.csv and design.json (`write_the_files`); the runner writes into
    `answered`. After `seconds` the runner is stopped, and subprocess.TimeoutExpired is raised.
    """
    asked, answered = Path(asked), Path(answered)
    done = subprocess.run([shutil.which("Rscript"), "--vanilla", str(RUNNER), str(asked), str(answered)],
                          capture_output=True, text=True, timeout=seconds)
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

def _stopped(answer, by, sentence, more):
    answer.update(status="stopped", stopped_by=by, sentence=sentence, script=None, script_name=None, sample_sheet=None, sample_sheet_name=None)
    if "offered" in more:
        answer["design"] = {"design": None, "offered": more["offered"]}
    if "how_to_declare" in more:
        answer["how_to_declare"] = more["how_to_declare"]
    if "refused" in more:
        answer["refused_by_the_runner"] = more["refused"]


def prepare(request, checked):
    """The answer so far and the analysis of one request, from Guardian's design check of it. No model is run.

    `request` is the request as `read` gives it, and `checked` is what Guardian's design check found
    for that request (``core.guardian.design_check.check_the_design``). Under "guardian" the answer
    holds what Guardian says: the design was checked, with the outcome of each of the five checks,
    and the count model itself is not assessed. Returns the answer so far and the analysis as the
    runner takes it; the analysis is None where a check stopped the request.
    """
    answer = {"status": None, "guardian": checked.report(), "stopped_by": None, "sentence": None, "caveats": list(checked.caveats),
              "design": None, "contrast": request["contrast"], "alpha": request["alpha"], "summary": None, "results": None,
              "diagnostics": None, "versions": None, "script": None, "script_name": None, "sample_sheet": None, "sample_sheet_name": None}
    if not checked.passed:
        _stopped(answer, checked.stopped_by, checked.sentence, checked.more)
        return answer, None
    design, sheet = checked.design, checked.sheet
    names = [request["samples"][index] for index in checked.use]
    columns = ["sample", "condition", "subject"] + (["batch"] if "batch" in sheet else [])
    analysis = {
        "engine": request["engine"] or ("limma_voom" if design == "random_block" else "edger_ql"), "design": design,
        "contrast": request["contrast"], "alpha": request["alpha"], "samples": names, "columns": columns,
        "every_sample_is_another_subject": checked.every_sample_is_another_subject,
        "sheet": [{"sample": name, **{column: sheet[column][position] for column in columns[1:]}} for position, name in enumerate(names)],
    }
    answer["design"] = {"design": design, "engine": analysis["engine"], "why": checked.why, "samples": len(names),
                        "subjects": len(set(sheet["subject"])), "offered": checked.offered,
                        "terms": {"independent": (["batch"] if "batch" in sheet else []) + ["condition"],
                                  "paired": ["subject", "condition"],
                                  "random_block": (["batch"] if "batch" in sheet else []) + ["condition"]}[design],
                        "random_block": "subject" if design == "random_block" else None}
    answer["script"], answer["script_name"] = exported_script(analysis), SCRIPT_NAME
    answer["sample_sheet"], answer["sample_sheet_name"] = sample_sheet(analysis), SAMPLE_SHEET_NAME
    return answer, analysis


def not_run_here(answer, why):
    """The answer of a request whose analysis is not run on this site: the design check, the design and the script, and why."""
    answer["status"], answer["sentence"] = "not_run_here", NOT_RUN_HERE[why]
    return answer


def with_the_results(answer, ran):
    """`answer` with what the runner gave (`run_the_runner`): the results, the diagnostics, the versions and the summary."""
    diagnostics = ran["diagnostics"]
    answer.update(status="ran", results=ran["results"], diagnostics=diagnostics, versions=ran["versions"])
    answer["summary"] = {key: diagnostics[key] for key in ("genes_read", "genes_kept", "genes_with_a_p_value",
                                                           "genes_without_a_p_value", "genes_called")}
    if ran["said_by_the_packages"]:
        answer["caveats"].append("The packages said: " + " ".join(ran["said_by_the_packages"].split()))
    answer["caveats"].extend(diagnostics["notes"])
    return answer


def stopped_by_the_runner(answer, stop):
    """`answer` for an analysis that the runner refused, in the runner's own sentence."""
    _stopped(answer, stop.check, stop.sentence, stop.more)
    return answer
