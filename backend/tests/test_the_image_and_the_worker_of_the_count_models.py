"""
The image and the worker of the count models for RNA-seq counts.

A count model runs as a job of a worker with R, never inside a request. This file holds the
pieces that put that worker on a site to one another and to the code:

- The image of the backend holds R and the three packages beside the application. They are made
  from the lock of the environment, so nothing is solved and nothing is compiled when the image
  is built. Rscript is on the PATH, and the folder of the jobs exists and belongs to the user of
  the application.
- The compose file has a worker for the queue of the count models alone, with one process and a
  memory cap of 2.5 GB. The count models are switched on for it and for the backend, a job is
  handed to the worker and not run inside the request, and the two share the folder of the jobs.
- The removal of the expired jobs runs on the same queue, where the folder is.
- The client's nginx lets the one route of the count models take 50 MB, and no other route.

The image itself is not built by a test: it is built and run by hand, and the report of the day
says what was seen.
"""

import re
from pathlib import Path

import yaml
from django.conf import settings
from django.test import SimpleTestCase
from django.urls import resolve

from stickforstats.celery import app as celery_app
from tests import test_every_route_is_sorted as routes

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
DOCKERFILE = BACKEND / "Dockerfile"
COMPOSE = ROOT / "docker-compose.yml"
LOCK_IN_THE_IMAGE = "core/services/genomics/environment.linux-64.lock"
ROUTE = "/api/v1/genomics/count-models/"
FOLDER = "/app/count_model_jobs"
WORKER = "celery-count-models"


def the_settings_of(service):
    """The environment of a service of the compose file: {name: value as written}."""
    return dict(entry.split("=", 1) for entry in service["environment"])


def switched_on(value):
    """What a value of the compose file gives where nothing is set in .env: "${NAME:-true}" gives "true"."""
    default = re.fullmatch(r"\$\{[A-Z_]+:-([^}]*)\}", value)
    return (default.group(1) if default else value).lower() == "true"


class TheImage(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.text = DOCKERFILE.read_text(encoding="utf-8")
        cls.lines = [line for line in cls.text.splitlines() if not line.lstrip().startswith("#")]
        cls.code = "\n".join(cls.lines)

    def test_the_environment_is_made_from_its_lock_in_a_stage_of_its_own(self):
        stages = re.findall(r"(?m)^FROM (\S+) AS (\S+)$", self.code)
        self.assertEqual([name for _image, name in stages], ["builder", "count-models", "production"])
        image = dict((name, image) for image, name in stages)["count-models"]
        self.assertRegex(image, r"^mambaorg/micromamba@sha256:[0-9a-f]{64}$")               # pinned by digest, as the base image is
        stage = self.code[self.code.index("AS count-models"):self.code.index("AS production")]
        self.assertIn(f"COPY {LOCK_IN_THE_IMAGE} /tmp/environment.linux-64.lock", stage)
        self.assertIn("micromamba create --yes --prefix /opt/count-models --file /tmp/environment.linux-64.lock", stage)
        self.assertTrue((BACKEND / LOCK_IN_THE_IMAGE).is_file())
        # nothing is solved from the loose file, and nothing is compiled or installed from R
        for never in ("environment.yml", "install.packages", "BiocManager", "R CMD INSTALL", "conda install", "mamba install"):
            self.assertNotIn(never, self.code, never)

    def test_r_stands_beside_the_application_at_the_path_at_which_it_was_made_and_rscript_is_on_the_path(self):
        production = self.code[self.code.index("AS production"):]
        self.assertIn("COPY --from=count-models /opt/count-models /opt/count-models", production)
        self.assertIn("ln -s /opt/count-models/bin/Rscript /usr/local/bin/Rscript", production)
        self.assertIn("ln -s /opt/count-models/bin/R /usr/local/bin/R", production)
        # the environment is not put on the PATH as a whole: the application keeps its own Python
        self.assertEqual(re.findall(r'PATH="([^"]+)"', production), ["/opt/venv/bin:$PATH"])

    def test_the_folder_of_the_jobs_is_made_and_belongs_to_the_user_of_the_application(self):
        production = self.code[self.code.index("AS production"):]
        made = re.findall(r"RUN mkdir -p ([^&\\]+)", production)
        self.assertEqual(len(made), 1)
        self.assertIn(FOLDER, made[0].split())
        self.assertLess(production.index(f"mkdir -p {made[0].strip()}"), production.index("chown -R appuser:appgroup /app"))
        self.assertLess(production.index("chown -R appuser:appgroup /app"), production.index("USER appuser"))
        # it is the folder that the settings name where nothing else is set: the application lies in /app
        self.assertIn("WORKDIR /app", production)
        self.assertEqual(Path(settings.COUNT_MODEL_JOBS_DIR).name, Path(FOLDER).name)
        self.assertEqual(Path(settings.COUNT_MODEL_JOBS_DIR).parent, Path(settings.BASE_DIR))


class TheWorker(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
        cls.services = cls.compose["services"]

    def test_it_serves_the_queue_of_the_count_models_alone_with_one_process(self):
        worker = self.services[WORKER]
        command = worker["command"].split()
        self.assertEqual(command[:5], ["celery", "-A", "stickforstats", "worker", "-Q"])
        self.assertEqual(command[5], settings.COUNT_MODEL_QUEUE)                            # one queue, and it is the queue of the settings
        self.assertEqual(settings.COUNT_MODEL_QUEUE, "count_models")
        self.assertIn("--concurrency=1", command)
        self.assertEqual(len([word for word in command if word.startswith("--concurrency")]), 1)
        self.assertEqual(settings.COUNT_MODEL_JOBS_AT_A_TIME, 1)
        # no other worker of the file names that queue, so no worker without R takes a job
        for name, service in self.services.items():
            if name != WORKER:
                self.assertNotIn(settings.COUNT_MODEL_QUEUE, str(service.get("command", "")), name)

    def test_its_memory_is_capped_at_two_and_a_half_gigabytes(self):
        self.assertEqual(self.services[WORKER].get("mem_limit"), "2500m")

    def test_it_runs_the_image_of_the_backend(self):
        worker, backend = self.services[WORKER], self.services["backend"]
        self.assertEqual(worker["image"], backend["image"])
        self.assertEqual(worker["build"], backend["build"])
        self.assertEqual(worker["build"], {"context": "./backend", "dockerfile": "Dockerfile"})

    def test_the_count_models_are_on_and_a_job_is_handed_to_the_worker(self):
        for name in (WORKER, "backend"):
            said = the_settings_of(self.services[name])
            self.assertIn("COUNT_MODELS_RUN_HERE", said, name)
            self.assertTrue(switched_on(said["COUNT_MODELS_RUN_HERE"]), name)
            # with the task setting on, a job would be run inside the request; the settings' own default is on
            self.assertEqual(said.get("CELERY_TASK_ALWAYS_EAGER"), "False", name)
        # the worker reads the queue from the broker that the backend writes to
        self.assertEqual(the_settings_of(self.services[WORKER])["CELERY_BROKER_URL"], the_settings_of(self.services["backend"])["CELERY_BROKER_URL"])

    def test_the_backend_and_the_worker_share_the_folder_of_the_jobs(self):
        volume = f"count-model-jobs:{FOLDER}"
        for name in (WORKER, "backend"):
            self.assertIn(volume, self.services[name]["volumes"], name)
        self.assertIn("count-model-jobs", self.compose["volumes"])
        # no other service mounts it
        for name, service in self.services.items():
            if name not in (WORKER, "backend"):
                self.assertNotIn("count-model-jobs", str(service.get("volumes", "")), name)

    def test_the_job_and_the_removal_of_the_expired_jobs_go_to_that_queue(self):
        routes = celery_app.conf.task_routes
        for task in ("core.tasks.run_count_model_job", "core.tasks.remove_expired_count_model_jobs"):
            self.assertEqual(routes[task], {"queue": settings.COUNT_MODEL_QUEUE}, task)
        # the removal is asked for by the schedule
        self.assertIn("core.tasks.remove_expired_count_model_jobs", {entry["task"] for entry in celery_app.conf.beat_schedule.values()})
        # no other task goes to the queue of the count models
        self.assertEqual(sorted(task for task, route in routes.items() if route.get("queue") == settings.COUNT_MODEL_QUEUE),
                         ["core.tasks.remove_expired_count_model_jobs", "core.tasks.run_count_model_job"])


class TheClientsNginx(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.site = (ROOT / "frontend" / "default.conf").read_text(encoding="utf-8")
        cls.whole = (ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")

    def code(self, text):
        return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))

    def test_the_route_of_the_count_models_may_take_fifty_megabytes_and_no_other_route(self):
        site, whole = self.code(self.site), self.code(self.whole)
        self.assertEqual(re.findall(r"client_max_body_size (\S+);", whole), ["10m"])          # every route, where nothing else is said
        self.assertEqual(re.findall(r"client_max_body_size (\S+);", site), ["50m"])           # said once, for one route
        location = re.findall(r"(?s)location = (\S+) \{(.*?)\n    \}", site)
        with_the_size = [(route, body) for route, body in location if "client_max_body_size" in body]
        self.assertEqual([route for route, _body in with_the_size], [ROUTE])
        # it is the route of the URL configuration, and the size is the server's own limit where nothing else is set
        resolve(ROUTE)                                                                      # raises where the server has no such route
        self.assertIn(ROUTE.lstrip("/"), routes.ASKS_THE_DESIGN_CHECK)
        self.assertNotIn(ROUTE.lstrip("/"), routes.THE_ADDRESS_OF_A_JOB)                    # the address of a job takes no upload
        self.assertEqual(settings.COUNT_MODEL_UPLOAD_BYTES, 50 * 1024 * 1024)
        body = with_the_size[0][1]
        self.assertIn("proxy_pass http://backend:8000;", body)
        self.assertIn("proxy_set_header X-Forwarded-Proto $scheme;", body)
        # the server's answer "the site is busy" (503) is passed on as it is
        self.assertEqual(re.findall(r"error_page ([0-9 ]+) /50x\.html;", body), ["502 504"])
        # an exact location: the address of a job, and every other route under /api, keep the 10 MB
        self.assertNotIn("location /api/v1/genomics", site.replace(f"location = {ROUTE}", ""))
