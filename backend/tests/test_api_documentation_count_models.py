"""
The section of docs/API_DOCUMENTATION.md on the count models for RNA-seq counts, held to the code:
the two routes, the fields of the form, the five checks, what a request is answered and with which
status, the parts of the answer, the states of a job, and the limits with their settings.
"""

import inspect
import os
import re
from pathlib import Path

from django.conf import settings
from django.test import override_settings
from django.urls import resolve

from core.guardian import design_check
from core.services.genomics import count_model_jobs, count_models
from tests.test_genomics_count_model_jobs import ROUTE, Asked, as_a_form, as_json

DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "API_DOCUMENTATION.md"


def cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


class TheSectionOnTheCountModels(Asked):

    RUN_HERE = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        text = DOCUMENT.read_text(encoding="utf-8")
        cls.count = text.count("### Count models for RNA-seq counts\n")
        start = text.index("### Count models for RNA-seq counts\n")
        cls.section = text[start:text.index("\n### ", start + 5)]
        cls.flat = " ".join(cls.section.split())

    def table(self, head):
        """The rows of the table of the section whose first line of cells begins with `head`."""
        lines = self.section.splitlines()
        start = next(number for number, line in enumerate(lines) if line.startswith(f"| {head} |"))
        rows = []
        for line in lines[start + 2:]:
            if not line.startswith("|"):
                break
            rows.append(cells(line))
        return rows

    def test_it_stands_once_and_names_the_two_routes(self):
        self.assertEqual(self.count, 1)
        routes = self.table("Method")
        self.assertEqual([(row[0], row[1]) for row in routes], [("POST", "`/api/v1/genomics/count-models/`"), ("GET", "`/api/v1/genomics/count-models/jobs/<job>/`")])
        self.assertEqual(resolve(ROUTE).url_name, "genomics-count-models")
        self.assertEqual(resolve(ROUTE + "jobs/" + "0" * 32 + "/").url_name, "genomics-count-model-job")
        self.assertIn("No model is fitted inside a request.", self.flat)
        self.assertIn("edgeR, DESeq2 or limma-voom", routes[0][2])
        self.assertEqual(count_models.ENGINES, ("edger_ql", "deseq2", "limma_voom"))

    def test_the_fields_of_the_form_are_those_that_the_form_reader_reads(self):
        rows = self.table("Field of the form")
        fields = [re.fullmatch(r"`(\w+)`", row[0]).group(1) for row in rows]
        self.assertEqual(fields, ["counts", "samples", "level", "against", "sample_column", "condition_column", "subject_column", "declared_independent",
                                  "batch_column", "engine", "design", "alpha"])
        source = inspect.getsource(count_model_jobs.read_the_form)
        read = set(re.findall(r'fields\.get\("(\w+)"\)|fields\.get\(f"\{key\}_(column)"\)|_yes_or_no\(fields, "(\w+)"\)|files\["(\w+)"\]', source))
        named = {name for group in read for name in group if name}
        self.assertEqual(named - {"column"} | {"subject_column", "batch_column", "engine", "design"}, set(fields))
        self.assertIn('for key in ("engine", "design"):', source)
        by_field = dict(zip(fields, rows))
        self.assertEqual((by_field["sample_column"][2], by_field["condition_column"][2]), ("no (default `sample`)", "no (default `condition`)"))
        self.assertIn('fields.get("sample_column") or "sample"', source)
        self.assertIn('fields.get("condition_column") or "condition"', source)
        self.assertEqual(re.findall(r"`(\w+)`", by_field["engine"][1]), list(count_models.ENGINES))
        self.assertEqual(sorted(re.findall(r"`(\w+)`", by_field["design"][1])), sorted(design_check.DESIGNS))
        self.assertEqual(by_field["alpha"][2], "no (default 0.05)")
        self.assertEqual(count_models.read(as_json())["alpha"], 0.05)
        # the same request as JSON: the keys that the text names are the keys that are read
        said = self.flat[self.flat.index("The same request can be sent as JSON"):self.flat.index("**Guardian's design check**")]
        keys = re.findall(r"`(\w+)`", said)
        self.assertEqual(keys, ["gene_names", "sample_names", "counts", "conditions", "subjects", "declared_independent", "batches", "contrast", "level",
                                "against", "engine", "design", "alpha"])
        reader = inspect.getsource(count_models.read) + inspect.getsource(count_models._names)
        for key in keys:
            self.assertIn(f'"{key}"', reader, key)

    def test_a_form_without_a_needed_field_is_not_run(self):
        self.assertEqual(self.form(422, subject_column=None)["stopped_by"], "unit_of_analysis")       # the subject, or the declaration
        self.assertEqual(self.form(400, level=None).get("status"), None)
        self.assertEqual(self.form(400, counts=None).get("status"), None)
        self.assertIn("A column of the sheet is used only when the form names it: the subject and the batch are declared, and no column is guessed.", self.flat)

    def test_the_five_checks_in_their_order(self):
        said = self.flat[self.flat.index("It makes five checks, in this order:"):self.flat.index("A count model is not a procedure")]
        self.assertEqual(tuple(re.findall(r"`(\w+)`", said)), design_check.CHECKS)
        self.assertEqual(len(design_check.CHECKS), 5)
        made = self.form(202)
        self.assertEqual([check["check"] for check in made["guardian"]["design_check"]["checks"]], list(design_check.CHECKS))
        self.assertEqual((made["guardian"]["count_model"]["assessed"], made["guardian"]["design_check"]["status"]), (False, "design checked by Guardian"))

    def test_what_a_request_is_answered_and_with_which_status(self):
        rows = {int(row[0]): row for row in self.table("Status")}
        self.assertEqual(sorted(rows), [200, 202, 400, 413, 422, 503])
        made = self.form(202)
        self.assertEqual(rows[202][1], "`waiting`, or what the job has become by then")
        self.assertIn(made["status"], count_model_jobs.STATES)
        with override_settings(COUNT_MODELS_RUN_HERE=False):
            self.assertEqual((self.form(200)["status"], rows[200][1]), ("not_run_here", "`not_run_here`"))
        self.assertEqual((self.form(422, subject_column=None)["status"], rows[422][1]), ("stopped", "`stopped`"))
        unreadable = self.form(400, samples=b"sample,condition\n")
        self.assertEqual((sorted(unreadable), rows[400][1]), (["error"], "(none)"))
        with override_settings(COUNT_MODEL_UPLOAD_BYTES=10):
            too_large = self.form(413)
        self.assertEqual((sorted(too_large), rows[413][1]), (["error"], "(none)"))
        with override_settings(COUNT_MODEL_JOBS_WAITING_AT_MOST=0):
            busy = self.client.post(ROUTE, data=as_a_form())
        self.assertEqual((busy.status_code, busy.json()["status"], busy["Retry-After"], rows[503][1]), (503, "busy", "60", "`busy`"))
        self.assertIn("the header `Retry-After` gives the seconds to wait", rows[503][2])

    def test_the_parts_of_the_answer_are_the_keys_of_the_answer(self):
        rows = self.table("Part of the answer")
        named = [name for row in rows for name in re.findall(r"`(\w+)`", row[0])]
        made = self.form(202)
        self.assertEqual(sorted(named), sorted(made))
        with override_settings(COUNT_MODELS_RUN_HERE=False):
            self.assertEqual(sorted(set(named) - {"job"}), sorted(self.form(200)))
        by_part = {re.findall(r"`(\w+)`", row[0])[0]: row[1] for row in rows}
        self.assertEqual(sorted(re.findall(r"`(\w+)`", by_part["job"])), sorted(made["job"]))
        self.assertEqual(sorted(set(re.findall(r"`(\w+)`", by_part["design"])) - {"design"} | {"design"}), sorted(made["design"]))
        guardian = re.findall(r"`(\w+)`", by_part["guardian"])
        self.assertEqual(sorted(set(guardian) & set(made["guardian"])), ["count_model", "design_check"])
        self.assertLessEqual(set(made["guardian"]["design_check"]), set(guardian))
        self.assertLessEqual(set(made["guardian"]["count_model"]), set(guardian))
        outcomes = {check["outcome"] for check in self.form(422, subject_column=None)["guardian"]["design_check"]["checks"]}
        self.assertEqual(outcomes, {"passed", "failed", "not_reached"})
        for outcome in outcomes:
            self.assertIn(f"`{outcome}`", by_part["guardian"])
        self.assertEqual((made["sample_sheet_name"], made["script_name"]), ("samples.csv", "count_model_analysis.R"))
        self.assertIn("`samples.csv`", by_part["sample_sheet"])
        self.assertEqual((made["summary"], made["results"], made["diagnostics"], made["versions"]), (None,) * 4)

    def test_the_address_of_a_job_its_states_and_what_it_holds(self):
        said = self.flat[self.flat.index("**The address of a job**"):self.flat.index("**The limits**")]
        states = re.findall(r"`(\w+)`", said[said.index("give the state of the job:"):said.index("The answer holds what the request was answered")])
        self.assertEqual(tuple(states), count_model_jobs.STATES)
        made = self.form(202)
        done = self.job(made)
        self.assertEqual((done["status"], done["job"]["state"]), ("done", "done"))
        summary = re.findall(r"`(\w+)`", said[said.index("`summary` ("):said.index("`results` (")])
        self.assertEqual(sorted(summary[1:]), sorted(done["summary"]))
        results = re.findall(r"`(\w+)`", said[said.index("`results` ("):said.index("`diagnostics` and")])
        self.assertEqual(results[1:], list(done["results"][0]))
        for key in ("diagnostics", "versions"):
            self.assertIsNotNone(done[key])
        self.assertIn("32 hexadecimal digits drawn at random", said)
        self.assertRegex(made["job"]["id"], r"^[0-9a-f]{32}$")
        self.assertIn("A name that is not that of a job is answered with status 404.", said)
        self.job({"job": {"address": ROUTE + "jobs/" + "0" * 32 + "/"}}, 404)

    def test_the_limits_are_the_settings_with_their_defaults(self):
        rows = self.table("Limit")
        limit = count_model_jobs.limits()
        expected = [
            ("no", "COUNT_MODELS_RUN_HERE", "no" if "COUNT_MODELS_RUN_HERE" not in os.environ else None),
            ("1", "COUNT_MODEL_JOBS_AT_A_TIME", str(limit["at_a_time"])),
            ("5", "COUNT_MODEL_JOBS_WAITING_AT_MOST", str(limit["waiting_at_most"])),
            ("600", "COUNT_MODEL_JOB_SECONDS", str(limit["seconds"])),
            ("50 MB", "COUNT_MODEL_UPLOAD_MB", count_model_jobs.megabytes(limit["upload_bytes"])),
            ("100,000", "COUNT_MODEL_GENES_AT_MOST", f"{limit['genes_at_most']:,}"),
            ("200", "COUNT_MODEL_SAMPLES_AT_MOST", str(limit["samples_at_most"])),
            ("24", "COUNT_MODEL_JOB_KEPT_HOURS", str(limit["kept_hours"])),
        ]
        self.assertEqual([(row[1], row[2].strip("`")) for row in rows], [(default, setting) for default, setting, _now in expected])
        source = (Path(settings.BASE_DIR) / "stickforstats" / "settings.py").read_text(encoding="utf-8")
        for default, setting, now in expected:
            self.assertEqual(source.count(f'os.environ.get("{setting}"'), 1, setting)
            if now is not None and setting != "COUNT_MODELS_RUN_HERE":
                self.assertEqual(now, default, setting)
        # the default of the first: off unless it is set
        self.assertIn('COUNT_MODELS_RUN_HERE = os.environ.get("COUNT_MODELS_RUN_HERE", "false").lower() == "true"', source)
        for setting, default in (("COUNT_MODEL_JOBS_AT_A_TIME", "1"), ("COUNT_MODEL_JOBS_WAITING_AT_MOST", "5"), ("COUNT_MODEL_JOB_SECONDS", "600"),
                                 ("COUNT_MODEL_UPLOAD_MB", "50"), ("COUNT_MODEL_GENES_AT_MOST", "100000"), ("COUNT_MODEL_SAMPLES_AT_MOST", "200"),
                                 ("COUNT_MODEL_JOB_KEPT_HOURS", "24")):
            self.assertIn(f'os.environ.get("{setting}", "{default}")', source)
