"""
A count model runs as a job.

POST /api/v1/genomics/count-models/ takes a form with two files (the count table, plain or
gzipped; the sample sheet) and the declared design. Guardian's design check is made in the
request, and a refusal is answered at once. Where the site runs count models (a setting that is
off unless it is set) a request that passes the check becomes a job: the answer is 202 with the
job's address, the design and the script, and the address gives the job's state (waiting,
running, done, failed, expired) and, when it is done, the results. Where the site does not, the
answer holds the check, the design, the script and the sentence that the analysis was not run
here.

The limits are settings: one job at a time, on a queue of its own; five jobs waiting at most,
and the next request is told that the site is busy and still gets its script; ten minutes for a
job; 50 MB for a request and for the count table unpacked; a number of genes and of samples.
The files and the results of a job are removed 24 hours after it ended.

In these tests the task runs at once, in the request (CELERY_TASK_ALWAYS_EAGER), and the runner
is a stand-in, so that no R is needed. One class at the end runs a job with R itself.
"""

import csv
import gzip
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from celery.exceptions import Retry
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from core import tasks
from core.guardian import design_check
from core.services.genomics import count_model_jobs, count_models
from stickforstats.celery import app as celery_app
from tests.test_genomics_count_models_route import STUDY, STUDY_COUNTS, STUDY_GENES, STUDY_SAMPLES

ROUTE = "/api/v1/genomics/count-models/"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "genomics_count_models"
COUNTS_CSV = (FIXTURE / "counts.csv").read_bytes()
SAMPLES_CSV = (FIXTURE / "samples.csv").read_bytes()
with open(FIXTURE / "counts.csv", newline="") as handle:
    _table = list(csv.reader(handle))
with open(FIXTURE / "samples.csv", newline="") as handle:
    _sheet = list(csv.DictReader(handle))
GENES, SAMPLES = [row[0] for row in _table[1:]], _table[0][1:]
COUNTS = [[int(cell) for cell in row[1:]] for row in _table[1:]]
CONDITIONS, SUBJECTS = [row["condition"] for row in _sheet], [row["subject"] for row in _sheet]
# What the stand-in for the runner gives.
RAN = {"results": [{"gene": "g1", "log2_fold_change": 1.5, "statistic": 9.0, "p_value": 0.001, "adjusted_p_value": 0.002, "mean": 7.0},
                   {"gene": "g2", "log2_fold_change": -0.1, "statistic": 0.2, "p_value": None, "adjusted_p_value": None, "mean": 3.0}],
       "versions": "R version 0.0.0 (a stand-in)", "said_by_the_packages": "-- note: the dispersion trend\n   was not well captured",
       "diagnostics": {"genes_read": 3, "genes_kept": 2, "genes_with_a_p_value": 1, "genes_without_a_p_value": 1, "genes_called": 1,
                       "notes": ["a note of the runner"]}}
ASK_FOR_R = count_models.r_is_here.__wrapped__


def as_json(**changed):
    body = {"gene_names": GENES, "sample_names": SAMPLES, "counts": COUNTS, "conditions": CONDITIONS, "subjects": SUBJECTS,
            "contrast": {"level": "treated", "against": "control"}}
    body.update(changed)
    return {key: value for key, value in body.items() if value is not None}


def as_a_form(counts=COUNTS_CSV, samples=SAMPLES_CSV, counts_name="counts.csv", **fields):
    form = {"level": "treated", "against": "control", "subject_column": "subject"}
    form.update(fields)
    form = {key: value for key, value in form.items() if value is not None}
    if counts is not None:
        form["counts"] = SimpleUploadedFile(counts_name, counts)
    if samples is not None:
        form["samples"] = SimpleUploadedFile("samples.csv", samples)
    return form


@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class Asked(SimpleTestCase):
    """A folder of jobs for each test, and a stand-in for the runner. Count models are not run unless the test says so."""

    RUN_HERE = False
    MORE = {}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        changed = override_settings(COUNT_MODELS_RUN_HERE=self.RUN_HERE, COUNT_MODEL_JOBS_DIR=self.folder, **self.MORE)
        changed.enable()
        self.addCleanup(changed.disable)
        for name, stand_in in (("r_is_here", mock.Mock(return_value=True)), ("run_the_runner", mock.Mock(return_value=RAN))):
            patcher = mock.patch.object(count_models, name, stand_in)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def form(self, status, **form):
        answer = self.client.post(ROUTE, data=as_a_form(**form))
        self.assertEqual(answer.status_code, status, answer.content[:400])
        return answer.json()

    def json(self, status, **body):
        answer = self.client.post(ROUTE, data=json.dumps(as_json(**body)), content_type="application/json")
        self.assertEqual(answer.status_code, status, answer.content[:400])
        return answer.json()

    def job(self, made, status=200):
        answer = self.client.get(made["job"]["address"])
        self.assertEqual(answer.status_code, status, answer.content[:400])
        return answer.json()

    def folders(self):
        return sorted(entry.name for entry in self.folder.iterdir() if entry.is_dir()) if self.folder.is_dir() else []


# -------------------------------------------------------------------------------------------------
# The form with two files
# -------------------------------------------------------------------------------------------------

class TheFormWithTwoFiles(Asked):

    def test_the_form_is_answered_as_the_same_request_in_json(self):
        in_json = self.json(200)
        self.assertEqual(self.form(200), in_json)
        self.assertEqual((in_json["status"], in_json["design"]["design"], in_json["design"]["samples"], in_json["design"]["subjects"]),
                         ("not_run_here", "paired", 12, 6))
        self.assertEqual(self.form(200, engine="deseq2", alpha="0.01"), self.json(200, engine="deseq2", alpha=0.01))
        self.assertEqual(self.form(200, engine="", design="", alpha=""), in_json)            # a field that is left empty names nothing

    def test_a_gzipped_table_and_a_table_with_tabs_are_read_as_the_plain_one(self):
        plain = self.form(200)
        self.assertEqual(self.form(200, counts=gzip.compress(COUNTS_CSV), counts_name="counts.csv.gz"), plain)
        self.assertEqual(self.form(200, counts=gzip.compress(COUNTS_CSV), counts_name="a_name_that_says_nothing"), plain)
        tabs = "\n".join("\t".join(row) for row in _table).encode()
        self.assertEqual(self.form(200, counts=tabs, counts_name="counts.tsv"), plain)
        self.assertEqual(self.form(200, counts=b"\xef\xbb\xbf" + COUNTS_CSV), plain)         # a byte-order mark before the first name
        self.assertEqual(self.form(200, samples=SAMPLES_CSV.replace(b",", b"\t")), plain)
        self.assertEqual(self.form(200, samples=b"\xef\xbb\xbf" + SAMPLES_CSV), plain)       # and before the name of the first column of the sheet

    def test_the_samples_are_taken_in_the_order_of_the_count_table_whatever_the_order_of_the_sheet(self):
        turned = "\n".join(",".join([row[0]] + row[:0:-1]) for row in _table).encode()            # the columns of the samples, last to first
        answer = self.form(200, counts=turned)
        self.assertEqual(answer, self.json(200, sample_names=SAMPLES[::-1], counts=[row[::-1] for row in COUNTS], conditions=CONDITIONS[::-1],
                                           subjects=SUBJECTS[::-1]))
        self.assertNotEqual(SAMPLES[::-1], sorted(SAMPLES))
        self.assertIn(f'SAMPLES <- c("{SAMPLES[-1]}", "{SAMPLES[-2]}", ', answer["script"])
        lines = SAMPLES_CSV.decode().splitlines()
        self.assertEqual(self.form(200, counts=turned, samples="\n".join([lines[0]] + sorted(lines[1:], key=lambda line: line[::-1])).encode()), answer)

    def test_the_subject_and_the_batch_are_columns_that_the_form_names_and_no_column_is_guessed(self):
        # the sheet has a column "subject": it is the subject of every sample only where the form says so
        nothing = self.form(422, subject_column=None)
        self.assertEqual((nothing["stopped_by"], nothing["how_to_declare"]), ("unit_of_analysis", design_check.HOW_TO_DECLARE))
        apart = self.form(200, subject_column=None, declared_independent="true")
        self.assertEqual((apart["design"]["design"], apart["design"]["subjects"]), ("independent", 12))
        self.assertEqual(apart, self.json(200, subjects=None, declared_independent=True))
        both = self.form(422, declared_independent="true")
        self.assertEqual((both["stopped_by"], both["sentence"]), ("unit_of_analysis", 'Send "subjects" or "declared_independent": true, not both.'))
        self.assertEqual(self.form(422, subject_column=None, declared_independent="false")["stopped_by"], "unit_of_analysis")
        with_a_batch = SAMPLES_CSV.decode().splitlines()
        runs = ["run"] + [f"run{1 + position // 4}" for position in range(12)]
        sheet = "\n".join(f"{line},{run}" for line, run in zip(with_a_batch, runs)).encode()
        self.assertEqual(self.form(200, samples=sheet)["design"]["terms"], ["subject", "condition"])            # the column is there and is not named
        named = self.form(200, samples=sheet, subject_column=None, declared_independent="true", batch_column="run")
        self.assertEqual(named["design"]["terms"], ["batch", "condition"])

    def test_the_columns_of_the_sheet_may_have_other_names(self):
        sheet = SAMPLES_CSV.decode().replace("sample,condition,subject", "sample_title,tumor_type,patient_id", 1).encode()
        self.assertEqual(self.form(200, samples=sheet, sample_column="sample_title", condition_column="tumor_type", subject_column="patient_id"),
                         self.form(200))
        said = self.form(400, samples=sheet)["error"]
        self.assertEqual(said, 'The sample sheet must have the column "sample" once (it is named as the sample of every sample); '
                               'its columns are: sample_title, tumor_type, patient_id.')

    def test_a_cell_that_is_no_whole_number_is_for_guardians_first_check(self):
        lines = COUNTS_CSV.decode().splitlines()
        cells = lines[1].split(",")
        for written in ("12.5", "NA", "", "-3"):
            with self.subTest(written=written):
                table = "\n".join([lines[0], ",".join([cells[0], written] + cells[2:])] + lines[2:]).encode()
                answer = self.form(422, counts=table)
                self.assertEqual(answer["stopped_by"], "raw_counts")
                self.assertIn(f"1 of the 3600 values are not; the first is gene {GENES[0]} in sample {SAMPLES[0]}.", answer["sentence"])
        whole = "\n".join([lines[0], ",".join([cells[0], f"{int(cells[1])}.0", f" {cells[2]} "] + cells[3:])] + lines[2:]).encode()
        self.assertEqual(self.form(200, counts=whole)["guardian"], self.form(200)["guardian"])       # 12.0 is the count 12

    def test_a_form_that_cannot_be_read(self):
        lines = COUNTS_CSV.decode().splitlines()
        sheet = SAMPLES_CSV.decode().splitlines()
        cases = {
            "no count table": (dict(counts=None), 'The form needs two files, "counts" (the count table) and "samples" (the sample sheet): "counts" is not there.'),
            "no sample sheet": (dict(samples=None), '"samples" is not there.'),
            "a table of one line": (dict(counts=lines[0].encode()), "The count table needs a line of names and at least one line under it."),
            "a table without samples": (dict(counts=b"gene\ng1\n"), "The first line of the count table must name the samples"),
            "a line that is too short": (dict(counts="\n".join(lines[:5] + [lines[5].rsplit(",", 1)[0]] + lines[6:]).encode()),
                                         "Every line of the count table needs a gene and a count for each of the 12 samples. Line 6 has 11 counts."),
            "two lines that are too short": (dict(counts="\n".join(lines[:5] + [line.rsplit(",", 1)[0] for line in lines[5:7]] + lines[7:]).encode()),
                                             "Line 6 has 11 counts; it is the first of 2."),
            "bytes that are no text": (dict(counts=b"gene,a,b\ng1,1,\xff\xfe\n"), "The count table is not text in UTF-8."),
            "a gzipped file that breaks off": (dict(counts=gzip.compress(COUNTS_CSV)[:200]), "The count table begins like a gzipped file and cannot be unpacked."),
            "a sample without a line in the sheet": (dict(samples="\n".join(sheet[:-1]).encode()),
                                                     f"1 of the 12 samples of the count table have no line in the sample sheet; the first is {SAMPLES[-1]}."),
            "a sample with two lines": (dict(samples="\n".join(sheet + [sheet[1]]).encode()), f"The sample {SAMPLES[0]} has two lines in the sample sheet."),
            "a sample that the table does not hold": (dict(samples="\n".join(sheet + ["P9_control,control,P9"]).encode()),
                                                      "1 of the 13 samples of the sample sheet are not in the count table; the first is P9_control."),
            "a line of the sheet that is too short": (dict(samples="\n".join(sheet[:-1] + ["P6_treated,treated"]).encode()),
                                                      "Every line of the sample sheet needs a value for each of its 3 columns."),
            "a column that the form names and the sheet lacks": (dict(batch_column="run"), 'The sample sheet must have the column "run" once'),
            "a declaration that is no yes or no": (dict(declared_independent="yes"), '"declared_independent" must be true or false.'),
            "an alpha that is no number": (dict(alpha="five percent"), '"alpha" must be a number above 0 and below 1.'),
            "no contrast": (dict(level=None), '"contrast" needs two different conditions of the samples'),
        }
        for what, (form, said) in cases.items():
            with self.subTest(what=what):
                answer = self.form(400, **form)
                self.assertEqual(list(answer), ["error"])
                self.assertIn(said, answer["error"])
        self.assertEqual(self.folders(), [])


# -------------------------------------------------------------------------------------------------
# Where the analysis is run, and where it is not
# -------------------------------------------------------------------------------------------------

class WhereCountModelsAreNotRun(Asked):

    def test_the_setting_is_off_unless_it_is_set(self):
        import importlib
        import os
        from stickforstats import settings as module
        text = Path(module.__file__).read_text(encoding="utf-8")
        self.assertIn('COUNT_MODELS_RUN_HERE = os.environ.get("COUNT_MODELS_RUN_HERE", "false").lower() == "true"', text)
        self.assertNotIn("COUNT_MODELS_RUN_HERE", os.environ)
        self.assertIs(importlib.import_module("stickforstats.settings").COUNT_MODELS_RUN_HERE, False)

    def test_the_answer_is_the_check_the_design_the_script_and_the_sentence(self):
        answer = self.form(200)
        self.assertEqual((answer["status"], answer["sentence"]), (
            "not_run_here", "The analysis was not run here: count models are not run on this server. The script in this answer runs it "
                            "outside the site, beside counts.csv and samples.csv."))
        self.assertEqual([check["outcome"] for check in answer["guardian"]["design_check"]["checks"]], ["passed"] * 5)
        self.assertEqual((answer["design"]["design"], answer["script_name"]), ("paired", "count_model_analysis.R"))
        self.assertIn("this_analysis <- function(folder)", answer["script"])
        self.assertNotIn("job", answer)
        self.assertEqual(self.folders(), [])                    # no job is made
        self.r_is_here.assert_not_called()                      # and R is not even looked for
        self.run_the_runner.assert_not_called()

    def test_a_refusal_of_the_design_check_is_answered_at_once_and_makes_no_job_whatever_the_setting(self):
        for run_here in (False, True):
            with self.subTest(run_here=run_here), override_settings(COUNT_MODELS_RUN_HERE=run_here):
                answer = self.form(422, subject_column=None)
                self.assertEqual((answer["status"], answer["stopped_by"], answer["script"]), ("stopped", "unit_of_analysis", None))
                self.assertNotIn("job", answer)
        self.assertEqual(self.folders(), [])
        self.run_the_runner.assert_not_called()


class WhereCountModelsAreRun(Asked):
    RUN_HERE = True

    def test_a_request_that_passes_the_check_becomes_a_job(self):
        made = self.form(202)
        self.assertEqual(list(made)[:2], ["status", "guardian"])
        job = made["job"]
        self.assertEqual(sorted(job), ["address", "id", "kept_for", "state"])
        self.assertRegex(job["id"], r"^[0-9a-f]{32}$")
        self.assertEqual(job["address"], f"{ROUTE}jobs/{job['id']}/")
        self.assertEqual(job["kept_for"], "The files and the results of a job are removed 24 hours after it ends.")
        self.assertEqual((made["design"]["design"], made["script_name"]), ("paired", "count_model_analysis.R"))
        self.assertIn("this_analysis <- function(folder)", made["script"])
        self.assertEqual([check["outcome"] for check in made["guardian"]["design_check"]["checks"]], ["passed"] * 5)
        # no model is run in the request: the answer of the request holds no results, also where the job has ended by then
        self.assertEqual((made["results"], made["diagnostics"], made["versions"], made["summary"]), (None, None, None, None))
        self.assertEqual(self.folders(), [job["id"]])
        (asked, answered, seconds), named = self.run_the_runner.call_args
        self.assertEqual((asked, answered, seconds, named), (self.folder / job["id"] / "asked", self.folder / job["id"] / "answered", 600, {}))
        self.assertEqual(sorted(path.name for path in asked.iterdir()), ["counts.csv", "design.json", "samples.csv"])
        self.assertEqual(json.loads((asked / "design.json").read_text()), {"engine": "edger_ql", "design": "paired",
                                                                           "contrast": {"level": "treated", "against": "control"}, "alpha": 0.05})
        self.assertEqual((asked / "counts.csv").read_bytes(), COUNTS_CSV)
        self.assertEqual((asked / "samples.csv").read_bytes(), SAMPLES_CSV)

    def test_the_address_of_a_job_that_is_done_gives_the_results_the_diagnostics_and_the_versions(self):
        made = self.form(202)
        self.assertEqual(json.loads((self.folder / made["job"]["id"] / "results.json").read_text()), RAN)      # what the runner gave, kept as it came
        answer = self.job(made)
        self.assertEqual((answer["status"], answer["job"]["state"]), ("done", "done"))
        self.assertEqual((made["status"], made["job"]["state"]), ("done", "done"))             # the task ran at once: the request says what the job had become
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"]), (RAN["results"], RAN["diagnostics"], RAN["versions"]))
        self.assertEqual(answer["summary"], {"genes_read": 3, "genes_kept": 2, "genes_with_a_p_value": 1, "genes_without_a_p_value": 1, "genes_called": 1})
        self.assertEqual(answer["caveats"], ["The packages said: -- note: the dispersion trend was not well captured", "a note of the runner"])
        self.assertEqual({key: answer[key] for key in ("guardian", "design", "script", "script_name", "contrast", "alpha")},
                         {key: made[key] for key in ("guardian", "design", "script", "script_name", "contrast", "alpha")})
        self.assertEqual(list(answer["guardian"]), ["design_check", "count_model"])
        self.assertNotIn("clear", json.dumps(answer["guardian"]).lower())
        job = answer["job"]
        self.assertEqual(sorted(job), ["created", "ended", "id", "kept_for", "removed_after", "started", "state"])
        created, started, ended, removed_after = (datetime.fromisoformat(job[key]) for key in ("created", "started", "ended", "removed_after"))
        self.assertLessEqual(created, started)
        self.assertLessEqual(started, ended)
        self.assertEqual(removed_after - ended, timedelta(hours=24))
        self.assertEqual(self.job(made), answer)                                  # asked again, the same answer

    def test_a_name_that_is_not_that_of_a_job(self):
        made = self.form(202)
        for name in ("0" * 32, made["job"]["id"][:-1], made["job"]["id"].upper(), "..", "a-name", made["job"]["id"] + "0"):
            with self.subTest(name=name):
                answer = self.client.get(f"{ROUTE}jobs/{name}/")
                self.assertEqual((answer.status_code, answer.json()), (404, {"error": "There is no such job."}))
        self.assertIsNone(count_model_jobs.folder_of("../" + made["job"]["id"]))
        # a name that only begins like that of a job leads to no folder: not to the job's own, and not out of the folder of the jobs
        self.assertIsNone(count_model_jobs.state_of(made["job"]["id"] + "/."))
        self.assertIsNone(count_model_jobs.folder_of(made["job"]["id"] + "/../" + made["job"]["id"]))
        self.assertIsNotNone(count_model_jobs.state_of(made["job"]["id"]))
        self.assertIsNone(count_model_jobs.folder_of(None))
        self.assertEqual(self.client.post(made["job"]["address"]).status_code, 405)

    def test_where_r_is_not_installed_the_answer_says_so_and_no_job_is_made(self):
        self.r_is_here.return_value = False
        answer = self.form(200)
        self.assertEqual((answer["status"], answer["sentence"]), (
            "not_run_here", "The analysis was not run here: R with the packages edgeR, limma and DESeq2 is not installed on this server. "
                            "The script in this answer runs it outside the site, beside counts.csv and samples.csv."))
        self.assertIsNotNone(answer["script"])
        self.assertEqual(self.folders(), [])

    def test_r_is_looked_for_and_not_assumed(self):
        with mock.patch.object(count_models.shutil, "which", return_value=None), mock.patch.object(count_models.subprocess, "run") as run:
            self.assertIs(ASK_FOR_R(), False)
            run.assert_not_called()


# -------------------------------------------------------------------------------------------------
# The states of a job
# -------------------------------------------------------------------------------------------------

class TheStatesOfAJob(Asked):
    RUN_HERE = True

    def waiting_job(self, **form):
        """A job that no worker has taken: the task is not run."""
        with mock.patch.object(tasks.run_count_model_job, "delay") as handed_over:
            made = self.form(202, **form)
        handed_over.assert_called_once_with(made["job"]["id"])
        return made

    def test_the_five_states_are_the_ones_that_are_named(self):
        self.assertEqual(count_model_jobs.STATES, ("waiting", "running", "done", "failed", "expired"))

    def test_waiting(self):
        made = self.waiting_job()
        answer = self.job(made)
        self.assertEqual((made["status"], made["job"]["state"], answer["status"], answer["job"]["state"]), ("waiting",) * 4)
        self.assertEqual((answer["job"]["started"], answer["job"]["ended"], answer["job"]["removed_after"]), (None, None, None))
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"], answer["summary"]), (None, None, None, None))
        self.assertEqual(answer["script"], made["script"])
        self.assertEqual(count_model_jobs.waiting(), 1)
        self.run_the_runner.assert_not_called()

    def test_running_and_then_done(self):
        made = self.waiting_job()
        seen = []

        def runner(asked, answered, seconds):
            seen.append(self.job(made))                      # asked at its address while the runner is at work
            seen.append(count_model_jobs.waiting())
            return RAN

        self.run_the_runner.side_effect = runner
        self.assertEqual(tasks.run_count_model_job.apply(args=[made["job"]["id"]]).get(), "done")
        during, waiting = seen
        self.assertEqual((during["status"], during["job"]["state"], during["job"]["ended"], during["results"]), ("running", "running", None, None))
        self.assertIsNotNone(during["job"]["started"])
        self.assertEqual(waiting, 0)
        self.assertEqual(self.job(made)["status"], "done")
        # a job that has ended is not run a second time
        self.assertEqual(tasks.run_count_model_job.apply(args=[made["job"]["id"]]).get(), "done")
        self.assertEqual(self.run_the_runner.call_count, 1)
        self.assertIsNone(tasks.run_count_model_job.apply(args=["0" * 32]).get())

    def test_failed_where_the_runner_refuses_the_analysis(self):
        self.run_the_runner.side_effect = count_models.Stopped("runner", "No gene has enough reads to be tested.", refused="no_gene_kept")
        made = self.form(202)
        self.assertEqual((made["status"], made["sentence"]), ("failed", "No gene has enough reads to be tested."))
        answer = self.job(made)
        self.assertEqual((answer["status"], answer["job"]["state"], answer["sentence"], answer["refused_by_the_runner"]),
                         ("failed", "failed", "No gene has enough reads to be tested.", "no_gene_kept"))
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"], answer["summary"]), (None, None, None, None))
        self.assertEqual(answer["guardian"]["design_check"]["outcome"], "passed")        # the design passed: it is the runner that refused
        self.assertIsNotNone(answer["job"]["ended"])
        self.assertIsNotNone(answer["script"])

    def test_failed_where_the_runner_breaks(self):
        self.run_the_runner.side_effect = RuntimeError("the count-model runner stopped: Error in a package")
        answer = self.job(self.form(202))
        self.assertEqual((answer["status"], answer["sentence"], answer["refused_by_the_runner"]),
                         ("failed", "The analysis did not end: the count-model runner stopped: Error in a package", None))

    def test_failed_at_once_where_the_job_cannot_be_handed_to_a_worker(self):
        with mock.patch.object(tasks.run_count_model_job, "delay", side_effect=ConnectionError("no broker")):
            made = self.form(202)
        answer = self.job(made)
        self.assertEqual((made["status"], answer["status"]), ("failed", "failed"))
        self.assertEqual(answer["sentence"], "The job could not be handed to a worker (ConnectionError). Send the request again later.")
        self.assertEqual(count_model_jobs.waiting(), 0)                   # it does not stand in the way of the next request
        self.assertIsNotNone(answer["job"]["removed_after"])

    def test_expired(self):
        made = self.form(202)
        ended = datetime.fromisoformat(self.job(made)["job"]["ended"])
        folder = self.folder / made["job"]["id"]
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["asked", "job.json", "results.json"])
        self.assertEqual(count_model_jobs.remove_what_has_expired(ended + timedelta(hours=23, minutes=59)), {"expired": 0, "records_removed": 0})
        self.assertEqual(self.job(made)["status"], "done")
        there = []
        with mock.patch.object(count_model_jobs, "_set", side_effect=lambda job, **changed: there.append((folder / "job.json").is_file())
                               or SET(job, **changed)):
            self.assertEqual(count_model_jobs.remove_what_has_expired(ended + timedelta(hours=24, seconds=1)), {"expired": 1, "records_removed": 0})
        self.assertEqual(there, [True])                   # the state of the job is never away: it is written over, not removed and made again
        self.assertEqual([path.name for path in folder.iterdir()], ["job.json"])           # the files and the results are gone
        self.assertEqual(count_model_jobs.state_of(made["job"]["id"])["state"], "expired")
        answer = self.job(made)
        self.assertEqual((answer["status"], answer["job"]["state"]), ("expired", "expired"))
        self.assertEqual(answer["sentence"], "The files and the results of this job were removed 24 hours after it ended. Send the request again to run it again.")
        self.assertEqual((answer["results"], answer["diagnostics"], answer["versions"], answer["summary"], answer["script"]), (None,) * 5)
        self.assertIsNone(answer["sample_sheet"])                    # the sheet names the samples and the subjects of the request: it goes too
        self.assertEqual(answer["guardian"], made["guardian"])
        self.assertEqual(datetime.fromisoformat(answer["job"]["removed_after"]), ended + timedelta(hours=24))
        # the record of what became of it stays for 30 days more, and then the address is unknown
        self.assertEqual(count_model_jobs.DAYS_FOR_THE_RECORD_OF_AN_EXPIRED_JOB, 30)
        self.assertEqual(count_model_jobs.remove_what_has_expired(ended + timedelta(hours=24, days=30)), {"expired": 0, "records_removed": 0})
        self.assertEqual(self.job(made)["status"], "expired")
        self.assertEqual(count_model_jobs.remove_what_has_expired(ended + timedelta(hours=24, days=30, seconds=1)), {"expired": 0, "records_removed": 1})
        self.assertEqual(self.folders(), [])
        self.job(made, 404)


# -------------------------------------------------------------------------------------------------
# The limits
# -------------------------------------------------------------------------------------------------

class TheLimits(TheStatesOfAJob):

    def test_each_is_a_setting_with_its_default(self):
        from stickforstats import settings as module
        text = Path(module.__file__).read_text(encoding="utf-8")
        for name, default in (("COUNT_MODEL_JOBS_AT_A_TIME", 1), ("COUNT_MODEL_JOBS_WAITING_AT_MOST", 5), ("COUNT_MODEL_JOB_SECONDS", 600),
                              ("COUNT_MODEL_GENES_AT_MOST", 100000), ("COUNT_MODEL_SAMPLES_AT_MOST", 200), ("COUNT_MODEL_JOB_KEPT_HOURS", 24)):
            self.assertIn(f'{name} = int(os.environ.get("{name}", "{default}"))', text)
            self.assertEqual(getattr(module, name), default)
        self.assertIn('COUNT_MODEL_UPLOAD_BYTES = int(os.environ.get("COUNT_MODEL_UPLOAD_MB", "50")) * 1024 * 1024', text)
        self.assertEqual(module.COUNT_MODEL_UPLOAD_BYTES, 50 * 1024 * 1024)
        self.assertEqual(module.COUNT_MODEL_QUEUE, "count_models")
        limits = count_model_jobs.limits()
        self.assertEqual({key: limits[key] for key in limits if key not in ("folder", "run_here")},
                         {"at_a_time": 1, "waiting_at_most": 5, "seconds": 600, "upload_bytes": 50 * 1024 * 1024, "genes_at_most": 100000,
                          "samples_at_most": 200, "kept_hours": 24})
        self.assertEqual(limits["folder"], self.folder)

    def test_a_queue_of_its_own_and_the_periodic_task(self):
        routes = celery_app.conf.task_routes
        self.assertEqual(routes["core.tasks.run_count_model_job"], {"queue": settings.COUNT_MODEL_QUEUE})
        # the removal of the expired jobs goes to the same queue: its worker is the one that shares the folder of the jobs
        self.assertEqual(routes["core.tasks.remove_expired_count_model_jobs"], {"queue": settings.COUNT_MODEL_QUEUE})
        self.assertEqual(sorted(name for name, route in routes.items() if route["queue"] == "count_models"),
                         ["core.tasks.remove_expired_count_model_jobs", "core.tasks.run_count_model_job"])
        self.assertEqual(tasks.run_count_model_job.name, "core.tasks.run_count_model_job")
        self.assertIn("remove-expired-count-model-jobs-hourly", celery_app.conf.beat_schedule)
        scheduled = celery_app.conf.beat_schedule["remove-expired-count-model-jobs-hourly"]
        self.assertEqual(scheduled["task"], tasks.remove_expired_count_model_jobs.name)
        self.assertEqual(str(scheduled["schedule"]), "<crontab: 30 * * * * (m/h/dM/MY/d)>")
        # the limits of the task lie above the seconds at which the service stops the runner
        self.assertEqual((tasks.run_count_model_job.soft_time_limit, tasks.run_count_model_job.time_limit), (660, 720))

    def test_one_job_at_a_time(self):
        first, second = self.waiting_job(), self.waiting_job()
        seen = []

        def runner(asked, answered, seconds):
            with self.assertRaises(count_model_jobs.NoPlaceFree):
                count_model_jobs.run(second["job"]["id"])            # another worker takes the second job meanwhile
            seen.append(self.job(second)["status"])
            with self.assertRaises(Retry):
                tasks.run_count_model_job.apply(args=[second["job"]["id"]], throw=True)    # the task puts it back, to be tried again
            return RAN

        self.run_the_runner.side_effect = runner
        self.assertEqual(count_model_jobs.run(first["job"]["id"])["state"], "done")
        self.assertEqual(seen, ["waiting"])
        self.assertEqual(self.run_the_runner.call_count, 1)
        self.run_the_runner.side_effect = None
        self.assertEqual(count_model_jobs.run(second["job"]["id"])["state"], "done")       # the place is free again

    def test_two_at_a_time_where_the_setting_says_two(self):
        first, second = self.waiting_job(), self.waiting_job()
        states, at_work = [], []

        def runner(asked, answered, seconds):
            at_work.append(asked.parent.name)
            if len(at_work) == 1:                       # while the first job runs, another worker takes the second
                states.append(count_model_jobs.run(second["job"]["id"])["state"])
            return RAN

        self.run_the_runner.side_effect = runner
        with override_settings(COUNT_MODEL_JOBS_AT_A_TIME=2):
            self.assertEqual(count_model_jobs.run(first["job"]["id"])["state"], "done")
        self.assertEqual((states, at_work), (["done"], [first["job"]["id"], second["job"]["id"]]))

    def test_five_jobs_wait_and_the_next_request_is_told_that_the_site_is_busy_and_still_gets_its_script(self):
        made = [self.waiting_job() for _ in range(5)]
        self.assertEqual(count_model_jobs.waiting(), 5)
        with mock.patch.object(tasks.run_count_model_job, "delay") as handed_over:
            answer = self.client.post(ROUTE, data=as_a_form())
        handed_over.assert_not_called()
        self.assertEqual(answer.status_code, 503)
        self.assertEqual(answer.headers.get("Retry-After"), "60")
        answer = answer.json()
        self.assertEqual((answer["status"], answer["sentence"]), (
            "busy", "The site is busy: 5 analyses are waiting, and no more are taken. Send the request again in a few minutes. The script in "
                    "this answer runs it outside the site, beside counts.csv and samples.csv."))
        self.assertNotIn("job", answer)
        self.assertEqual((answer["script"], answer["design"], answer["guardian"]), (made[0]["script"], made[0]["design"], made[0]["guardian"]))
        self.assertEqual(len(self.folders()), 5)
        # a refusal of the design check is answered at once all the same
        self.assertEqual(self.form(422, subject_column=None)["stopped_by"], "unit_of_analysis")
        # one of the five is taken by a worker: the next request becomes a job again
        count_model_jobs.run(made[0]["job"]["id"])
        self.assertEqual(self.waiting_job()["status"], "waiting")
        with override_settings(COUNT_MODEL_JOBS_WAITING_AT_MOST=7):
            self.assertEqual(self.waiting_job()["status"], "waiting")
            self.assertEqual(count_model_jobs.waiting(), 6)

    def test_ten_minutes_for_a_job_after_which_it_is_stopped_and_says_so(self):
        self.run_the_runner.side_effect = subprocess.TimeoutExpired(cmd="Rscript", timeout=600)
        answer = self.job(self.form(202))
        self.assertEqual((answer["status"], answer["sentence"]), (
            "failed", "The analysis was stopped after 10 minutes, the most that a job may take on this site. The script of the request runs it "
                      "outside the site, beside counts.csv and samples.csv."))
        self.assertIsNotNone(answer["script"])
        with override_settings(COUNT_MODEL_JOB_SECONDS=90):
            self.assertEqual(self.job(self.form(202))["sentence"][:42], "The analysis was stopped after 1.5 minutes")
            self.assertEqual(self.run_the_runner.call_args.args[2], 90)

    def test_the_runner_itself_is_stopped_at_the_seconds_it_is_given(self):
        # the function behind the stand-in: it hands the seconds to the process as its limit, and what stops it is not caught there
        runner = self.run_the_runner
        for patcher in (mock.patch.object(count_models, "run_the_runner", RUN_THE_RUNNER), mock.patch.object(count_models.shutil, "which", return_value="Rscript")):
            patcher.start()
            self.addCleanup(patcher.stop)
        with mock.patch.object(count_models.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="Rscript", timeout=7)) as process:
            with self.assertRaises(subprocess.TimeoutExpired):
                count_models.run_the_runner(self.folder / "asked", self.folder / "answered", 7)
        (command,), named = process.call_args
        self.assertEqual(command, ["Rscript", "--vanilla", str(count_models.RUNNER), str(self.folder / "asked"), str(self.folder / "answered")])
        self.assertEqual(named.get("timeout"), 7)
        runner.assert_not_called()

    def test_an_upload_of_at_most_50_mb(self):
        with override_settings(COUNT_MODEL_UPLOAD_BYTES=len(COUNTS_CSV) + len(SAMPLES_CSV) - 1):
            answer = self.client.post(ROUTE, data=as_a_form())
            self.assertEqual((answer.status_code, list(answer.json())), (413, ["error"]))
            self.assertRegex(answer.json()["error"], r"^The request is larger than [0-9.e-]+ MB, the most that this site reads\.$")
            # the files are measured themselves, whatever length the request gave for itself
            fields = {"level": "treated", "against": "control", "subject_column": "subject"}
            files = {"counts": SimpleUploadedFile("counts.csv", COUNTS_CSV), "samples": SimpleUploadedFile("samples.csv", SAMPLES_CSV)}
            with self.assertRaisesRegex(count_model_jobs.TooLarge, r"^The two files together are larger than [0-9.e-]+ MB, the most that this site reads\.$"):
                count_model_jobs.read_the_form(fields, files)
        packed = gzip.compress(COUNTS_CSV)
        with override_settings(COUNT_MODEL_UPLOAD_BYTES=len(COUNTS_CSV) - 1):
            self.assertLess(len(packed) + len(SAMPLES_CSV) + 2000, len(COUNTS_CSV) - 1)        # the request itself is under the limit
            answer = self.client.post(ROUTE, data=as_a_form(counts=packed))
            self.assertEqual(answer.status_code, 413)
            self.assertRegex(answer.json()["error"], r"^The count table, unpacked, is larger than [0-9.e-]+ MB, the most that this site reads\.$")
            # and a file is read no further than the limit, whatever size it gave for itself
            files = {"counts": SimpleUploadedFile("counts.csv", COUNTS_CSV), "samples": SimpleUploadedFile("samples.csv", SAMPLES_CSV)}
            files["counts"].size = files["samples"].size = 0
            with self.assertRaisesRegex(count_model_jobs.TooLarge, r"^The count table is larger than [0-9.e-]+ MB, the most that this site reads\.$"):
                count_model_jobs.read_the_form(fields, files)
        with override_settings(COUNT_MODEL_UPLOAD_BYTES=len(COUNTS_CSV)):
            self.assertEqual(self.client.post(ROUTE, data=as_a_form(counts=packed)).status_code, 202)   # at the limit it is read
        self.assertEqual(count_model_jobs.megabytes(50 * 1024 * 1024), "50 MB")
        self.assertEqual(self.client.post(ROUTE, data=as_a_form()).status_code, 202)

    def test_a_table_above_the_number_of_genes_or_of_samples_is_checked_and_not_run(self):
        for setting, most, what, held in (("COUNT_MODEL_GENES_AT_MOST", 299, "genes", 300), ("COUNT_MODEL_SAMPLES_AT_MOST", 11, "samples", 12)):
            with self.subTest(setting=setting), override_settings(**{setting: most}):
                answer = self.form(200)
                self.assertEqual((answer["status"], answer["sentence"]), (
                    "not_run_here", f"The analysis was not run here: the table has {held} {what}, and this site runs a count model for at most "
                                    f"{most}. The script in this answer runs it outside the site, beside counts.csv and samples.csv."))
                self.assertEqual([check["outcome"] for check in answer["guardian"]["design_check"]["checks"]], ["passed"] * 5)
                self.assertIsNotNone(answer["script"])
                self.assertNotIn("job", answer)
            with override_settings(**{setting: most + 1}):
                self.assertEqual(self.form(202)["status"], "done")              # at the limit it is run
        self.assertEqual(len(self.folders()), 2)

    def test_the_files_and_the_results_are_removed_24_hours_after_the_job_ended_by_the_periodic_task(self):
        done, failed, waiting = self.form(202), None, self.waiting_job()
        self.run_the_runner.side_effect = RuntimeError("broke")
        failed = self.form(202)
        self.assertEqual([self.job(made)["status"] for made in (done, failed, waiting)], ["done", "failed", "waiting"])
        self.assertEqual(tasks.remove_expired_count_model_jobs.apply().get(), {"expired": 0, "records_removed": 0})
        later = datetime.now(timezone.utc) + timedelta(hours=24, seconds=5)
        with mock.patch.object(count_model_jobs, "_now", return_value=later):
            self.assertEqual(tasks.remove_expired_count_model_jobs.apply().get(), {"expired": 2, "records_removed": 0})
            self.assertEqual([self.job(made)["status"] for made in (done, failed, waiting)], ["expired", "expired", "waiting"])
        # a job that never ended (its worker died) expires 24 hours after the seconds of a job have passed since it was made
        much_later = later + timedelta(seconds=600)
        with mock.patch.object(count_model_jobs, "_now", return_value=much_later):
            self.assertEqual(tasks.remove_expired_count_model_jobs.apply().get(), {"expired": 1, "records_removed": 0})
            answer = self.job(waiting)
        self.assertEqual((answer["status"], answer["sentence"]), (
            "expired", "The files and the results of this job were removed 24 hours after it ended. It had not ended: no worker finished it. "
                       "Send the request again to run it again."))
        self.assertEqual(count_model_jobs.waiting(), 0)
        for made in (done, failed, waiting):
            self.assertEqual([path.name for path in (self.folder / made["job"]["id"]).iterdir()], ["job.json"])
        with override_settings(COUNT_MODEL_JOB_KEPT_HOURS=2):
            self.assertEqual(count_model_jobs.kept_for(), "The files and the results of a job are removed 2 hours after it ends.")
            fresh = self.form(202) if not self.run_the_runner.side_effect else None
        self.assertIsNone(fresh)

    def test_the_manuscript_gives_the_limits_as_the_settings_have_them(self):
        from stickforstats import settings as module
        manuscript = (Path(__file__).resolve().parents[2] / "paper" / "bmc_bioinformatics" / "manuscript.md").read_text(encoding="utf-8")
        start = manuscript.index("\n**Count models for RNA-seq counts.** ")
        paragraph = manuscript[start:manuscript.index("\n\n", start + 2)]
        megabytes, minutes, hours = module.COUNT_MODEL_UPLOAD_BYTES // (1024 * 1024), module.COUNT_MODEL_JOB_SECONDS // 60, module.COUNT_MODEL_JOB_KEPT_HOURS
        self.assertEqual((megabytes, minutes, hours), (50, 10, 24))
        self.assertIn(f"The request is a form with two files, the count table (plain or gzipped) and the sample sheet, of at most {megabytes} MB together. "
                      "No model is fitted inside a request.", paragraph)
        self.assertIn(f"A job may take ten minutes, and its files and results are removed {hours} hours after it ends.", paragraph)
        self.assertIn("a request that passes the design check becomes a job of a worker with R", paragraph)
        self.assertIn("A site that does not run count models answers with the design check, the design and the script, and says that the analysis "
                      "was not run there.", paragraph)
        for gone in ("On a server without R the answer", "The answer holds the results, the diagnostics"):
            self.assertNotIn(gone, manuscript)

    def test_the_route_keeps_the_permission_of_the_old_route(self):
        from rest_framework.permissions import AllowAny
        from api.v1 import genomics_views
        for view in (genomics_views.count_models, genomics_views.count_model_job):
            self.assertEqual(view.cls.permission_classes, [AllowAny], view.cls.__name__)


# -------------------------------------------------------------------------------------------------
# The sample sheet in the script's form
# -------------------------------------------------------------------------------------------------

class TheSampleSheetInTheScriptsForm(Asked):
    """The exported script reads samples.csv with the columns sample, condition and subject. A sheet as it is uploaded has other
    names for them. The answer holds the sheet as the script reads it, made from the columns that the request named."""

    RUN_HERE = True
    OTHER_NAMES = dict(sample_column="title", condition_column="tissue", subject_column="patient")

    @staticmethod
    def sheet(*more):
        """The sheet of the fixture under other names, with a column that the analysis does not use and, if asked, one more."""
        lines = SAMPLES_CSV.decode().splitlines()
        names = ["title,tissue,patient,age"] + [f"{line},{40 + position}" for position, line in enumerate(lines[1:])]
        for name, values in more:
            names = [f"{line},{value}" for line, value in zip(names, [name] + values)]
        return "\n".join(names).encode() + b"\n"

    def test_the_answer_holds_the_sheet_as_the_script_reads_it(self):
        made = self.form(202, samples=self.sheet(), **self.OTHER_NAMES)
        self.assertEqual((made["sample_sheet_name"], made["script_name"]), ("samples.csv", "count_model_analysis.R"))
        self.assertEqual(made["sample_sheet"].encode(), SAMPLES_CSV)        # the fixture's own sheet has the script's names
        self.assertEqual(made["sample_sheet"].splitlines()[0], "sample,condition,subject")
        self.assertNotIn("age", made["sample_sheet"])
        # it is the file that the model reads, byte for byte
        asked = self.folder / made["job"]["id"] / "asked"
        self.assertEqual((asked / "samples.csv").read_bytes(), made["sample_sheet"].encode())
        # and the address of the job gives it again
        again = self.job(made)
        self.assertEqual((again.get("sample_sheet"), again.get("sample_sheet_name")), (made["sample_sheet"], "samples.csv"))
        self.assertEqual(count_models.SAMPLE_SHEET_NAME, "samples.csv")

    def test_the_script_asks_for_the_columns_that_the_sheet_of_the_answer_has(self):
        made = self.form(202, samples=self.sheet(), **self.OTHER_NAMES)
        columns = re.search(r"^COLUMNS <- c\((.+)\)$", made["script"], re.M).group(1)
        self.assertEqual([name.strip('"') for name in columns.split(", ")], made["sample_sheet"].splitlines()[0].split(","))
        samples = re.search(r"^SAMPLES <- c\((.+)\)$", made["script"], re.M).group(1)
        self.assertEqual([name.strip('"') for name in samples.split(", ")], [line.split(",")[0] for line in made["sample_sheet"].splitlines()[1:]])
        self.assertIn('sheet <- read_a_table(folder, "samples.csv")', made["script"])

    def test_a_batch_is_a_fourth_column_and_a_sample_that_the_design_leaves_out_is_not_in_the_sheet(self):
        runs = [f"run{1 + position // 4}" for position in range(12)]
        with_a_batch = self.form(202, samples=self.sheet(("lane", runs)), sample_column="title", condition_column="tissue",
                                 subject_column=None, declared_independent="true", batch_column="lane")
        lines = with_a_batch["sample_sheet"].splitlines()
        self.assertEqual((lines[0], len(lines)), ("sample,condition,subject,batch", 13))
        self.assertEqual([line.split(",")[3] for line in lines[1:]], runs)
        # two subjects gave one condition only: the paired design uses the ten samples of the five others, and so does the sheet
        kept = [index for index, (subject, condition) in enumerate(zip(SUBJECTS, CONDITIONS)) if subject != "P1" or condition == "control"]
        table = [[row[0]] + [row[1 + index] for index in kept] for row in _table]
        lines = SAMPLES_CSV.decode().splitlines()
        sheet = "\n".join([lines[0]] + [lines[1 + index] for index in kept]).encode() + b"\n"
        counts = "\n".join(",".join(row) for row in table).encode() + b"\n"
        paired = self.form(202, counts=counts, samples=sheet, design="paired")
        self.assertEqual((paired["design"]["samples"], paired["design"]["subjects"]), (10, 5))
        self.assertEqual(len(paired["sample_sheet"].splitlines()), 11)
        self.assertNotIn(",P1\n", paired["sample_sheet"])

    def test_a_request_that_is_stopped_or_refused_has_no_sheet(self):
        stopped = self.form(422, samples=self.sheet(), sample_column="title", condition_column="tissue", subject_column=None)
        self.assertEqual((stopped["sample_sheet"], stopped["sample_sheet_name"], stopped["script"]), (None, None, None))

    def test_where_count_models_are_not_run_the_answer_holds_the_sheet_too(self):
        with override_settings(COUNT_MODELS_RUN_HERE=False):
            answer = self.form(200, samples=self.sheet(), **self.OTHER_NAMES)
        self.assertEqual((answer["status"], answer["sample_sheet"].encode(), answer["sample_sheet_name"]), ("not_run_here", SAMPLES_CSV, "samples.csv"))

    def test_a_cell_with_a_comma_or_a_quote_is_written_as_csv_writes_it(self):
        analysis = {"columns": ["sample", "condition", "subject"],
                    "sheet": [{"sample": "s 1", "condition": "a,b", "subject": 'P"1'}, {"sample": "s2", "condition": "c", "subject": "P2"}]}
        text = count_models.sample_sheet(analysis)
        self.assertEqual(text, 'sample,condition,subject\ns 1,"a,b","P""1"\ns2,c,P2\n')
        self.assertEqual(list(csv.DictReader(text.splitlines())), analysis["sheet"])


class TheNameOfAJob(Asked):
    """Whoever holds the address of a job reads its results, so the name is drawn by the cryptographic generator of the system."""

    RUN_HERE = True

    def test_the_name_is_drawn_by_the_secrets_module(self):
        import secrets

        self.assertIs(count_model_jobs.secrets, secrets)
        with mock.patch.object(count_model_jobs.secrets, "token_hex", return_value="0123456789abcdef" * 2) as drawn:
            made = self.form(202)
        drawn.assert_called_once_with(16)                                # 16 bytes: 128 bits, as 32 hexadecimal digits
        self.assertEqual(made["job"]["id"], "0123456789abcdef" * 2)
        self.assertTrue(isinstance(secrets.SystemRandom(), __import__("random").SystemRandom))
        source = Path(count_model_jobs.__file__).read_text(encoding="utf-8")
        for other in ("import uuid", "uuid4", "import random", "random.random", "random.choice", "getrandbits"):
            self.assertNotIn(other, source)

    def test_two_jobs_have_two_names(self):
        names = {self.form(202)["job"]["id"] for _ in range(5)}
        self.assertEqual(len(names), 5)
        for name in names:
            self.assertRegex(name, r"^[0-9a-f]{32}$")


# -------------------------------------------------------------------------------------------------
# The answers that the tests of the page render are the server's own
# -------------------------------------------------------------------------------------------------

class ThePageAndTheServer(TheStatesOfAJob):
    """The tests of the genomics page (frontend/src/pages/__tests__/GenomicsAnalysisPage.countModels.test.jsx) render
    answers that were taken from this route, with the stand-in for the runner. They are taken again here and compared.
    What changes from run to run is written in one way: the name of the job, its hours, and the script.

        WRITE_THE_ANSWERS_OF_THE_PAGE=1 python manage.py test tests.test_genomics_count_model_jobs.ThePageAndTheServer

    writes the file again; without it the test compares."""

    FILE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "pages" / "__tests__" / "fixtures" / "countModelAnswers.json"

    def in_one_way(self, answer):
        answer = json.loads(json.dumps(answer))
        if answer.get("script"):
            answer["script"] = "# the script of the analysis\n"
        job = answer.get("job")
        if job:
            if "address" in job:
                job["address"] = job["address"].replace(job["id"], "j" * 32)
            job["id"] = "j" * 32
            for key, hour in (("created", "2026-12-15T00:00:00+00:00"), ("started", "2026-12-15T00:00:05+00:00"),
                              ("ended", "2026-12-15T00:01:00+00:00"), ("removed_after", "2026-12-16T00:01:00+00:00")):
                if job.get(key):
                    job[key] = hour
        return answer

    def the_answers(self):
        study_counts = "\n".join([",".join(["gene"] + STUDY_SAMPLES)] + [",".join([gene] + [str(count) for count in row])
                                                                        for gene, row in zip(STUDY_GENES, STUDY_COUNTS)]).encode()
        study_sheet = "\n".join(["sample,condition,subject"] + [f"{row['gsm']},{row['tumor_type']},{row['patient_id']}" for row in STUDY]).encode()
        study = dict(counts=study_counts, samples=study_sheet, level="Metastasis", against="Primary_tumor")
        found = {"about": "The answers of POST /api/v1/genomics/count-models/ and of the address of a job, taken by "
                          "backend/tests/test_genomics_count_model_jobs.py (ThePageAndTheServer), which compares them with the route again.",
                 "counts_csv": "\n".join(COUNTS_CSV.decode().splitlines()[:4]) + "\n", "samples_csv": SAMPLES_CSV.decode()}
        found["nothing_declared"] = {"status": 422, "answer": self.in_one_way(self.form(422, subject_column=None))}
        found["two_designs"] = {"status": 422, "answer": self.in_one_way(self.form(422, **study))}
        with override_settings(COUNT_MODELS_RUN_HERE=False):
            found["not_run_here"] = {"status": 200, "answer": self.in_one_way(self.form(200))}
        made = self.waiting_job()
        found["made"] = {"status": 202, "answer": self.in_one_way(made)}
        found["waiting"] = {"status": 200, "answer": self.in_one_way(self.job(made))}
        during = []
        self.run_the_runner.side_effect = lambda *arguments: during.append(self.job(made)) or RAN
        count_model_jobs.run(made["job"]["id"])
        found["running"] = {"status": 200, "answer": self.in_one_way(during[0])}
        found["done"] = {"status": 200, "answer": self.in_one_way(self.job(made))}
        self.run_the_runner.side_effect = count_models.Stopped("runner", "No gene has enough reads to be tested.", refused="no_gene_kept")
        found["failed"] = {"status": 200, "answer": self.in_one_way(self.job(self.form(202)))}
        self.run_the_runner.side_effect = None
        with override_settings(COUNT_MODEL_JOBS_WAITING_AT_MOST=0):
            busy = self.client.post(ROUTE, data=as_a_form())
        found["busy"] = {"status": busy.status_code, "answer": self.in_one_way(busy.json())}
        return found

    def test_the_answers_that_the_page_is_tested_with_are_those_of_the_route(self):
        import os
        found = self.the_answers()
        self.assertEqual([found[name]["status"] for name in ("nothing_declared", "two_designs", "not_run_here", "made", "waiting", "running", "done", "failed", "busy")],
                         [422, 422, 200, 202, 200, 200, 200, 200, 503])
        self.assertEqual([found[name]["answer"]["status"] for name in ("made", "waiting", "running", "done", "failed", "busy")],
                         ["waiting", "waiting", "running", "done", "failed", "busy"])
        if os.environ.get("WRITE_THE_ANSWERS_OF_THE_PAGE"):
            self.FILE.parent.mkdir(parents=True, exist_ok=True)
            self.FILE.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
        self.assertEqual(json.loads(self.FILE.read_text(encoding="utf-8")), found)


RUN_THE_RUNNER = count_models.run_the_runner
SET = count_model_jobs._set


@unittest.skipUnless(ASK_FOR_R(), "R with edgeR, limma, DESeq2 and jsonlite is not installed here")
@override_settings(SECURE_SSL_REDIRECT=False, RATE_LIMIT_ENABLED=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class AJobWithRItself(SimpleTestCase):
    """The form with a gzipped table, the job, and the exported script beside the two uploaded files: the same results."""

    def test_the_job_of_a_form_gives_the_results_of_the_script_beside_the_two_files(self):
        with tempfile.TemporaryDirectory() as jobs, override_settings(COUNT_MODELS_RUN_HERE=True, COUNT_MODEL_JOBS_DIR=Path(jobs)):
            made = self.client.post(ROUTE, data=as_a_form(counts=gzip.compress(COUNTS_CSV), counts_name="counts.csv.gz", engine="limma_voom"))
            self.assertEqual(made.status_code, 202, made.content[:300])
            made = made.json()
            answer = self.client.get(made["job"]["address"]).json()
            self.assertEqual((answer["status"], answer["design"]["design"], answer["design"]["engine"]), ("done", "paired", "limma_voom"))
            self.assertEqual((answer["summary"]["genes_read"], answer["summary"]["genes_kept"], len(answer["results"])), (300, 280, 280))
            self.assertIn("R version ", answer["versions"])
            self.assertEqual(sorted(path.name for path in (Path(jobs) / made["job"]["id"]).iterdir()), ["answered", "asked", "job.json", "results.json"])
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "counts.csv").write_bytes(COUNTS_CSV)
            (folder / "samples.csv").write_bytes(SAMPLES_CSV)
            (folder / answer["script_name"]).write_text(answer["script"], encoding="utf-8")
            done = subprocess.run([shutil.which("Rscript"), "--vanilla", answer["script_name"]], cwd=folder, capture_output=True, text=True, timeout=600)
            self.assertEqual(done.returncode, 0, done.stderr[-600:])
            with open(folder / "results.csv", newline="") as handle:
                rows = [{"gene": row["gene"], **{key: (None if row[key] == "" else float(row[key])) for key in row if key != "gene"}}
                        for row in csv.DictReader(handle)]
        self.assertEqual(rows, answer["results"])

    def test_the_script_runs_beside_the_count_table_as_it_was_uploaded_and_the_sheet_of_the_answer(self):
        """The sheet is uploaded under other names and the table gzipped. Beside the table as it was uploaded, saved as counts.csv,
        and the sample sheet of the answer, the script gives the results of the job."""
        sheet = TheSampleSheetInTheScriptsForm.sheet()
        packed = gzip.compress(COUNTS_CSV)
        with tempfile.TemporaryDirectory() as jobs, override_settings(COUNT_MODELS_RUN_HERE=True, COUNT_MODEL_JOBS_DIR=Path(jobs)):
            made = self.client.post(ROUTE, data=as_a_form(counts=packed, counts_name="counts.csv.gz", samples=sheet,
                                                          **TheSampleSheetInTheScriptsForm.OTHER_NAMES))
            self.assertEqual(made.status_code, 202, made.content[:300])
            made = made.json()
            answer = self.client.get(made["job"]["address"]).json()
            self.assertEqual((answer["status"], answer["design"]["design"]), ("done", "paired"))
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "counts.csv").write_bytes(packed)                                        # still gzipped
            (folder / made["sample_sheet_name"]).write_text(made["sample_sheet"], encoding="utf-8")
            (folder / made["script_name"]).write_text(made["script"], encoding="utf-8")
            done = subprocess.run([shutil.which("Rscript"), "--vanilla", made["script_name"]], cwd=folder, capture_output=True, text=True, timeout=600)
            self.assertEqual(done.returncode, 0, done.stderr[-600:])
            with open(folder / "results.csv", newline="") as handle:
                rows = [{"gene": row["gene"], **{key: (None if row[key] == "" else float(row[key])) for key in row if key != "gene"}}
                        for row in csv.DictReader(handle)]
            self.assertEqual(rows, answer["results"])
            # the sheet as it was uploaded has not the names that the script reads, and the script says so
            (folder / "samples.csv").write_bytes(sheet)
            refused = subprocess.run([shutil.which("Rscript"), "--vanilla", made["script_name"]], cwd=folder, capture_output=True, text=True, timeout=600)
            self.assertNotEqual(refused.returncode, 0)
            self.assertEqual(json.loads((folder / "refusal.json").read_text())["sentence"],
                             "samples.csv must have the columns sample, condition, subject.")
            # a count table with tabs between its cells is read by the script as the site reads it, and gives the same results
            (folder / "samples.csv").write_text(made["sample_sheet"], encoding="utf-8")
            (folder / "counts.csv").write_bytes(COUNTS_CSV.replace(b",", b"\t"))
            with_tabs = subprocess.run([shutil.which("Rscript"), "--vanilla", made["script_name"]], cwd=folder, capture_output=True, text=True, timeout=600)
            self.assertEqual(with_tabs.returncode, 0, with_tabs.stderr[-600:])
            self.assertFalse((folder / "refusal.json").exists())
            with open(folder / "results.csv", newline="") as handle:
                again = [{"gene": row["gene"], **{key: (None if row[key] == "" else float(row[key])) for key in row if key != "gene"}}
                         for row in csv.DictReader(handle)]
            self.assertEqual(again, answer["results"])
