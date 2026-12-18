"""
Count models as jobs
====================

A count model for a whole RNA-seq study takes a minute or more, so no model is fitted inside a
request. A request that passes Guardian's design check becomes a job: its files are written
into a folder of its own, a worker runs the count-model runner on them, and the address of the
job gives its state and, when it is done, its results.

    waiting   the job is made, and no worker has taken it yet
    running   the runner is at work on it
    done      the results, the diagnostics and the versions are there
    failed    the runner refused the analysis, or it was stopped at the limit of time, or it broke
    expired   the files and the results were removed, a fixed number of hours after the job ended

The limits are settings, each with a default (``stickforstats/settings.py``):

    COUNT_MODELS_RUN_HERE              whether count models are run on this machine; off unless it is set
    COUNT_MODEL_JOBS_AT_A_TIME         jobs that run at the same time (1)
    COUNT_MODEL_JOBS_WAITING_AT_MOST   jobs that may wait; the next request is told that the site is busy (5)
    COUNT_MODEL_JOB_SECONDS            seconds for the runner, after which it is stopped (600)
    COUNT_MODEL_UPLOAD_BYTES           the size of a request, and of the count table unpacked (50 MB)
    COUNT_MODEL_GENES_AT_MOST          genes of a table that is run here
    COUNT_MODEL_SAMPLES_AT_MOST        samples of a table that is run here
    COUNT_MODEL_JOB_KEPT_HOURS         hours after its end for which a job's files and results are kept (24)
    COUNT_MODEL_JOBS_DIR               the folder of the jobs, which the worker shares with the site

The state of a job is one small file in its folder, written whole and put in its place by a
rename, so that a reader never meets half of it. The folder of the jobs is the only thing that
the site and the worker share. A job is known by its name alone: 32 hexadecimal digits, which is
what its address holds. The name is drawn by the cryptographic generator of the operating system
(``secrets.token_hex``): whoever holds the address reads the results, so the name is not to be guessed.

``read_the_form`` reads a request that is sent as a form with two files: the count table (plain
or gzipped; commas or tabs) and the sample sheet. It gives the request as the JSON form of the
route holds it, so that both forms are read, checked and answered by the same code.
"""

import csv
import fcntl
import gzip
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from django.conf import settings

from . import count_models
from .count_models import Unreadable

STATES = ("waiting", "running", "done", "failed", "expired")
A_JOB = re.compile(r"[0-9a-f]{32}")
STATE_FILE, RESULTS_FILE = "job.json", "results.json"
A_WHOLE_NUMBER = re.compile(r"[0-9]+")
#: An expired job keeps its small state file, so that its address still says what became of it. After this
#: many days that file goes too, and the address is unknown.
DAYS_FOR_THE_RECORD_OF_AN_EXPIRED_JOB = 30


class TooLarge(ValueError):
    """A request, or a count table, above the size that the site reads."""


def limits():
    """The limits, read when they are asked for (a test sets them for itself)."""
    return {
        "run_here": bool(settings.COUNT_MODELS_RUN_HERE),
        "at_a_time": int(settings.COUNT_MODEL_JOBS_AT_A_TIME),
        "waiting_at_most": int(settings.COUNT_MODEL_JOBS_WAITING_AT_MOST),
        "seconds": int(settings.COUNT_MODEL_JOB_SECONDS),
        "upload_bytes": int(settings.COUNT_MODEL_UPLOAD_BYTES),
        "genes_at_most": int(settings.COUNT_MODEL_GENES_AT_MOST),
        "samples_at_most": int(settings.COUNT_MODEL_SAMPLES_AT_MOST),
        "kept_hours": int(settings.COUNT_MODEL_JOB_KEPT_HOURS),
        "folder": Path(settings.COUNT_MODEL_JOBS_DIR),
    }


def megabytes(size):
    return f"{size / (1024 * 1024):g} MB"


def kept_for():
    hours = limits()["kept_hours"]
    return f"The files and the results of a job are removed {hours} hours after it ends."


# -------------------------------------------------------------------------------------------------
# A request that is sent as a form with two files
# -------------------------------------------------------------------------------------------------

def _text_of(upload, what, limit):
    """The text of an uploaded file, unpacked where it is gzipped. Raises TooLarge above `limit` bytes."""
    data = upload.read(limit + 1)
    if len(data) > limit:
        raise TooLarge(f"The {what} is larger than {megabytes(limit)}, the most that this site reads.")
    if data[:2] == b"\x1f\x8b":            # the two bytes with which a gzipped file begins, whatever it is called
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as packed:
                data = packed.read(limit + 1)
        except (OSError, EOFError, zlib.error):
            raise Unreadable(f"The {what} begins like a gzipped file and cannot be unpacked.") from None
        if len(data) > limit:
            raise TooLarge(f"The {what}, unpacked, is larger than {megabytes(limit)}, the most that this site reads.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Unreadable(f"The {what} is not text in UTF-8.") from None


def _rows(text, what):
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        raise Unreadable(f"The {what} needs a line of names and at least one line under it.")
    separator = "\t" if "\t" in lines[0] else ","
    return list(csv.reader(lines, delimiter=separator))


def _a_count(cell):
    """A cell of the count table as a number, or None where it holds none. Whether it is a count is for the design check."""
    cell = cell.strip()
    if A_WHOLE_NUMBER.fullmatch(cell):
        return int(cell)
    try:
        return float(cell)
    except ValueError:
        return None


def _yes_or_no(fields, key):
    value = fields.get(key)
    if value in (None, ""):
        return None
    if value not in ("true", "false"):
        raise Unreadable(f'"{key}" must be true or false.')
    return value == "true"


def read_the_form(fields, files):
    """The request of a form with two files, as the JSON form of the route holds a request.

    Files: "counts", the count table: a line of sample names (its first cell is a heading), then a
    line for every gene, its name and its count in every sample; commas or tabs; plain or gzipped.
    "samples", the sample sheet: a line of column names, then a line for every sample.

    Fields: "level" and "against" (the two conditions that are compared); "sample_column" and
    "condition_column" (the names of these columns of the sheet; "sample" and "condition" where
    they are left out); "subject_column" (the column that holds the subject of every sample) or
    "declared_independent" ("true": every sample is another subject); "batch_column"; "design";
    "engine"; "alpha". A column of the sheet is used only when the form names it: the subject and
    the batch are declared, never guessed from the names of the columns.

    Raises Unreadable for a form that cannot be read, and TooLarge above the size that the site reads.
    """
    limit = limits()["upload_bytes"]
    for name, what in (("counts", "count table"), ("samples", "sample sheet")):
        if name not in files:
            raise Unreadable(f'The form needs two files, "counts" (the count table) and "samples" (the sample sheet): "{name}" is not there.')
    if sum(files[name].size or 0 for name in ("counts", "samples")) > limit:
        raise TooLarge(f"The two files together are larger than {megabytes(limit)}, the most that this site reads.")
    table = _rows(_text_of(files["counts"], "count table", limit), "count table")
    sheet = _rows(_text_of(files["samples"], "sample sheet", limit), "sample sheet")

    samples = [name.strip() for name in table[0][1:]]
    if not samples:
        raise Unreadable("The first line of the count table must name the samples, after one cell for the heading of the genes.")
    short = [number for number, row in enumerate(table[1:], 2) if len(row) != len(table[0])]
    if short:
        raise Unreadable(f"Every line of the count table needs a gene and a count for each of the {len(samples)} samples. "
                         f"Line {short[0]} has {len(table[short[0] - 1]) - 1} counts" + ("." if len(short) == 1 else f"; it is the first of {len(short)}."))
    genes = [row[0].strip() for row in table[1:]]
    counts = [[_a_count(cell) for cell in row[1:]] for row in table[1:]]

    columns = [name.strip() for name in sheet[0]]
    named = {"sample": fields.get("sample_column") or "sample", "condition": fields.get("condition_column") or "condition"}
    for key in ("subject", "batch"):
        if fields.get(f"{key}_column"):
            named[key] = fields[f"{key}_column"]
    for key, column in named.items():
        if columns.count(column) != 1:
            raise Unreadable(f'The sample sheet must have the column "{column}" once (it is named as the {key} of every sample); '
                             f'its columns are: {", ".join(columns)}.')
    if any(len(row) != len(columns) for row in sheet[1:]):
        raise Unreadable(f"Every line of the sample sheet needs a value for each of its {len(columns)} columns.")
    place = {key: columns.index(column) for key, column in named.items()}
    of_the_sample = {}
    for row in sheet[1:]:
        name = row[place["sample"]].strip()
        if name in of_the_sample:
            raise Unreadable(f"The sample {name} has two lines in the sample sheet.")
        of_the_sample[name] = row
    absent = [name for name in samples if name not in of_the_sample]
    if absent:
        raise Unreadable(f"{len(absent)} of the {len(samples)} samples of the count table have no line in the sample sheet; the first is {absent[0]}.")
    others = [name for name in of_the_sample if name not in set(samples)]
    if others:
        raise Unreadable(f"{len(others)} of the {len(of_the_sample)} samples of the sample sheet are not in the count table; the first is {others[0]}.")

    data = {"gene_names": genes, "sample_names": samples, "counts": counts,
            "conditions": [of_the_sample[name][place["condition"]].strip() for name in samples],
            "contrast": {"level": fields.get("level") or "", "against": fields.get("against") or ""}}
    for key, field in (("subject", "subjects"), ("batch", "batches")):
        if key in place:
            data[field] = [of_the_sample[name][place[key]].strip() for name in samples]
    declared = _yes_or_no(fields, "declared_independent")
    if declared is not None:
        data["declared_independent"] = declared
    for key in ("engine", "design"):
        if fields.get(key):
            data[key] = fields[key]
    if fields.get("alpha"):
        try:
            data["alpha"] = float(fields["alpha"])
        except ValueError:
            raise Unreadable('"alpha" must be a number above 0 and below 1.') from None
    return data


# -------------------------------------------------------------------------------------------------
# The state of a job
# -------------------------------------------------------------------------------------------------

def _now():
    return datetime.now(timezone.utc)


def _stamp(moment):
    return moment.isoformat(timespec="seconds")


def folder_of(job_id):
    """The folder of a job, or None for a name that is not that of a job."""
    if not isinstance(job_id, str) or not A_JOB.fullmatch(job_id):
        return None
    return limits()["folder"] / job_id


def _write(folder, name, content):
    part = folder / (name + ".part")
    part.write_text(json.dumps(content), encoding="utf-8")
    os.replace(part, folder / name)


def state_of(job_id):
    """What is known of a job, or None where there is no such job."""
    folder = folder_of(job_id)
    if folder is None or not (folder / STATE_FILE).is_file():
        return None
    return json.loads((folder / STATE_FILE).read_text(encoding="utf-8"))


def _set(job, **changed):
    job.update(changed)
    _write(folder_of(job["id"]), STATE_FILE, job)
    return job


def every_job():
    folder = limits()["folder"]
    if not folder.is_dir():
        return []
    found = (state_of(entry.name) for entry in folder.iterdir() if entry.is_dir())
    return [job for job in found if job is not None]


def waiting():
    """The jobs that no worker has taken yet."""
    return sum(job["state"] == "waiting" for job in every_job())


def why_no_job(request):
    """Why the analysis of a request that passed the design check is not run on this site, or None where it is run.

    "not_run_on_this_server", "r_is_not_installed", or a sentence of its own for a table above the
    number of genes or of samples that is run here.
    """
    limit = limits()
    if not limit["run_here"]:
        return "not_run_on_this_server"
    if not count_models.r_is_here():
        return "r_is_not_installed"
    for what, held, most in (("genes", len(request["genes"]), limit["genes_at_most"]), ("samples", len(request["samples"]), limit["samples_at_most"])):
        if held > most:
            return (f"The analysis was not run here: the table has {held} {what}, and this site runs a count model for at most {most}. "
                    + count_models.THE_SCRIPT_RUNS_IT)
    return None


def create(answer, analysis, request):
    """A job for an analysis that passed the design check: its folder, the three files that the runner reads, and its state."""
    limit = limits()
    job_id = secrets.token_hex(16)
    folder = limit["folder"] / job_id
    (folder / "asked").mkdir(parents=True)
    count_models.write_the_files(folder / "asked", analysis, request)
    job = {"id": job_id, "state": "waiting", "created": _stamp(_now()), "started": None, "ended": None, "removed_after": None,
           "sentence": None, "refused_by_the_runner": None, "seconds": limit["seconds"],
           # what the request was answered, so that the address of the job gives it again
           "answer": {key: answer[key] for key in ("guardian", "caveats", "design", "contrast", "alpha", "script", "script_name",
                                                   "sample_sheet", "sample_sheet_name")}}
    _write(folder, STATE_FILE, job)
    return job


# -------------------------------------------------------------------------------------------------
# Running a job, and removing what it left
# -------------------------------------------------------------------------------------------------

class NoPlaceFree(Exception):
    """As many jobs are running as may run at the same time."""


def _a_place(folder, at_a_time):
    """An open file that this process holds the lock of: one of the places in which a job may run. Raises NoPlaceFree."""
    for number in range(at_a_time):
        handle = open(folder / f".place_{number}", "w")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            handle.close()
    raise NoPlaceFree()


def too_long(seconds):
    minutes = seconds / 60
    return (f"The analysis was stopped after {minutes:g} minutes, the most that a job may take on this site. "
            "The script of the request runs it outside the site, beside counts.csv and samples.csv.")


def run(job_id):
    """Run the count-model runner for a job that waits. Raises NoPlaceFree where as many jobs run as may run at once."""
    job = state_of(job_id)
    if job is None or job["state"] != "waiting":
        return job
    limit = limits()
    folder = folder_of(job_id)
    place = _a_place(limit["folder"], limit["at_a_time"])
    try:
        _set(job, state="running", started=_stamp(_now()))
        try:
            ran = count_models.run_the_runner(folder / "asked", folder / "answered", job["seconds"])
        except count_models.Stopped as stop:
            ended = {"state": "failed", "sentence": stop.sentence, "refused_by_the_runner": stop.more.get("refused")}
        except subprocess.TimeoutExpired:
            ended = {"state": "failed", "sentence": too_long(job["seconds"])}
        except Exception as broke:
            ended = {"state": "failed", "sentence": f"The analysis did not end: {broke}"}
        else:
            _write(folder, RESULTS_FILE, ran)
            ended = {"state": "done"}
        now = _now()
        return _set(job, ended=_stamp(now), removed_after=_stamp(now + timedelta(hours=limit["kept_hours"])), **ended)
    finally:
        place.close()


def could_not_be_handed_over(job_id, why):
    """A job that no worker will take, because it could not be put on the queue: it fails at once, and does not wait."""
    now = _now()
    return _set(state_of(job_id), state="failed", ended=_stamp(now), removed_after=_stamp(now + timedelta(hours=limits()["kept_hours"])),
                sentence=f"The job could not be handed to a worker ({type(why).__name__}). Send the request again later.")


def remove_what_has_expired(now=None):
    """Remove the files and the results of every job that ended more than the hours of the limit ago.

    The small state file stays, with the state "expired", so that the address of the job says what
    became of it; it goes after DAYS_FOR_THE_RECORD_OF_AN_EXPIRED_JOB days. A job that never
    ended (its worker died) is counted from the time it was made, with the seconds of a job added.
    Returns how many jobs expired and how many records were removed.
    """
    now = now or _now()
    limit = limits()
    expired = removed = 0
    for job in every_job():
        folder = folder_of(job["id"])
        ended = datetime.fromisoformat(job["ended"]) if job["ended"] else datetime.fromisoformat(job["created"]) + timedelta(seconds=job["seconds"])
        if job["state"] == "expired":
            if now - ended > timedelta(hours=limit["kept_hours"], days=DAYS_FOR_THE_RECORD_OF_AN_EXPIRED_JOB):
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        elif now - ended > timedelta(hours=limit["kept_hours"]):
            for entry in folder.iterdir():
                if entry.name != STATE_FILE:
                    shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
            was = job["state"]
            _set(job, state="expired", ended=_stamp(ended), removed_after=_stamp(ended + timedelta(hours=limit["kept_hours"])),
                 answer={**job["answer"], "script": None, "sample_sheet": None},
                 sentence=(f"The files and the results of this job were removed {limit['kept_hours']} hours after it ended. "
                           + ("" if was in ("done", "failed") else "It had not ended: no worker finished it. ")
                           + "Send the request again to run it again."))
            expired += 1
    return {"expired": expired, "records_removed": removed}


def answer_of(job):
    """What the address of a job answers: its state and, when it is done, the results."""
    answer = {"status": job["state"],
              "job": {"id": job["id"], "state": job["state"], "created": job["created"], "started": job["started"], "ended": job["ended"],
                      "removed_after": job["removed_after"], "kept_for": kept_for()},
              "sentence": job["sentence"], "refused_by_the_runner": job["refused_by_the_runner"],
              **job["answer"], "summary": None, "results": None, "diagnostics": None, "versions": None}
    answer["caveats"] = list(answer["caveats"])
    if job["state"] == "done":
        ran = json.loads((folder_of(job["id"]) / RESULTS_FILE).read_text(encoding="utf-8"))
        count_models.with_the_results(answer, ran)
        answer["status"] = "done"
    return answer
