"""A trial on one machine starts with one command, with no file of settings and no secret.

The compose file of a site (docker-compose.yml) refuses to start until six variables are set, and the README gave
"docker-compose up --build" as the way to start the whole stack. docker-compose.local.yml is the file for a trial: four
containers, no variable, the server with its debug switch on. This file holds what that start rests on; the start
itself was executed from a clean export, and what it printed is kept with the project's records.
"""
import re
from pathlib import Path

import yaml
from django.conf import settings
from django.test import SimpleTestCase
from django.urls import resolve

ROOT = Path(settings.BASE_DIR).parent
LOCAL = ROOT / "docker-compose.local.yml"
SITE = ROOT / "docker-compose.yml"
SIX = {"DB_PASSWORD", "REDIS_PASSWORD", "SECRET_KEY", "JWT_SECRET", "GRAFANA_PASSWORD", "KEYCLOAK_ADMIN_PASSWORD"}


def settings_of(service):
    return dict(entry.split("=", 1) for entry in service.get("environment", []))


class TheLocalStartTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.text = LOCAL.read_text(encoding="utf-8")
        cls.file = yaml.safe_load(cls.text)
        cls.services = cls.file["services"]

    def test_it_reads_no_variable_and_holds_no_key(self):
        self.assertNotIn("${", self.text)                       # nothing is taken from the environment or from a file
        self.assertNotIn("env_file", self.text)
        self.assertEqual(sorted(self.services), ["backend", "frontend", "postgres", "redis"])
        names = {name for service in self.services.values() for name in settings_of(service)}
        self.assertEqual(sorted(name for name in names if re.search(r"SECRET|JWT|KEY|TOKEN", name)), [])
        # the one password is that of the database of this file, which no port publishes
        self.assertEqual(sorted(name for name in names if "PASSWORD" in name), ["POSTGRES_PASSWORD"])
        for name in ("postgres", "redis"):
            self.assertNotIn("ports", self.services[name], name)
        password = settings_of(self.services["postgres"])["POSTGRES_PASSWORD"]
        self.assertEqual(settings_of(self.services["backend"])["DATABASE_URL"],
                         f"postgresql://stickforstats:{password}@postgres:5432/stickforstats")

    def test_the_server_starts_with_its_debug_switch_on_which_is_what_needs_no_signing_key(self):
        server = settings_of(self.services["backend"])
        self.assertEqual(server["DJANGO_DEBUG"], "True")
        source = (Path(settings.BASE_DIR) / "stickforstats" / "settings.py").read_text(encoding="utf-8")
        self.assertIn('DEBUG = os.environ.get("DJANGO_DEBUG", "False") == "True"', source)
        self.assertIn("DJANGO_SECRET_KEY must be set when serving in production (DEBUG=False).", source)
        self.assertNotIn("DJANGO_SECRET_KEY", server)
        # the database is initialised at every start, before the server answers
        # (the command is a list of three words, the third on one line: a command that is folded over several lines is
        # cut where a line is indented, and the server then starts without its application)
        shell, flag, command = self.services["backend"]["command"]
        self.assertEqual((shell, flag), ("sh", "-c"))
        self.assertNotIn("\n", command)
        self.assertTrue(command.startswith("python manage.py migrate --noinput && gunicorn --bind 0.0.0.0:8000 "), command)
        self.assertTrue(command.endswith(" stickforstats.wsgi:application"), command)
        self.assertEqual(self.services["backend"]["platform"], "linux/amd64")

    def test_count_models_are_no_part_of_it_and_nothing_waits_for_a_worker(self):
        server = settings_of(self.services["backend"])
        self.assertEqual((server["COUNT_MODELS_RUN_HERE"], server["CELERY_TASK_ALWAYS_EAGER"]), ("false", "True"))
        self.assertFalse(any("celery" in name for name in self.services))
        # what such a site answers for a request that passes the design check, and what the README says of it
        from core.services.genomics import count_models

        self.assertEqual(count_models.NOT_RUN_HERE["not_run_on_this_server"],
                         "The analysis was not run here: count models are not run on this server. The script in this answer runs it "
                         "outside the site, beside counts.csv and samples.csv.")
        readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("Count models for RNA-seq counts are no part of this start: the genomics page then makes the design check and offers "
                      "the script, and says that the analysis was not run here.", readme)
        # the client's image asks for a heap of 4,096 MB, which is what the README's sentence on memory rests on
        client = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn('ENV NODE_OPTIONS="--max-old-space-size=4096"', client)
        self.assertIn("Docker needs about 4 GB of memory for the build of the client's image", readme)

    def test_the_health_check_and_the_client_ask_routes_that_exist(self):
        check = self.services["backend"]["healthcheck"]["test"]
        address = [word for word in check if word.startswith("http")]
        self.assertEqual(address, ["http://localhost:8000/api/v1/health/"])
        self.assertEqual(resolve("/api/v1/health/").url_name, "health-check")
        # the client asks the server through its own web server, under /api
        self.assertEqual(self.services["frontend"]["build"]["args"]["REACT_APP_API_URL"], "/api")
        proxy = (ROOT / "frontend" / "default.conf").read_text(encoding="utf-8")
        under_api = proxy[proxy.index("location /api {"):]
        self.assertIn("proxy_pass http://backend:8000;", under_api[:under_api.index("}")])
        self.assertEqual(self.services["frontend"]["ports"], ["3000:80"])
        self.assertEqual(self.services["backend"]["ports"], ["8000:8000"])
        self.assertEqual(self.services["frontend"]["depends_on"], {"backend": {"condition": "service_healthy"}})

    def test_the_file_of_a_site_refuses_to_start_without_its_six_secrets_and_the_example_names_every_variable(self):
        site = SITE.read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"\$\{([A-Z_]+):\?", site)), SIX)
        example = (ROOT / ".env.example").read_text(encoding="utf-8")
        named = set(re.findall(r"(?m)^#?\s*([A-Z][A-Z0-9_]+)=", example))
        read = set(re.findall(r"\$\{([A-Z_]+):[-?]", site))
        self.assertEqual(sorted(read - named), [])
        for name in sorted(SIX):
            self.assertIn(name, " ".join(example.split()[:120]), name)          # the head of the example names the six

    def test_the_readme_gives_the_command_and_says_what_the_file_is_for(self):
        readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("docker compose -f docker-compose.local.yml up --build", readme)
        self.assertIn("http://localhost:3000", readme)
        self.assertIn("It needs no file of settings and holds no secret", readme)
        self.assertIn("`docker-compose.yml` is the file of a site. It refuses to start until six variables are set", readme)
        self.assertNotIn("docker-compose up --build", readme)


class TheStepThatAddsCountModelsTest(SimpleTestCase):
    """docker-compose.local.count-models.yml, given beside the local file, adds the worker that runs count models in R."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.text = (ROOT / "docker-compose.local.count-models.yml").read_text(encoding="utf-8")
        cls.more = yaml.safe_load(cls.text)["services"]
        cls.local = yaml.safe_load(LOCAL.read_text(encoding="utf-8"))["services"]
        cls.site = yaml.safe_load(SITE.read_text(encoding="utf-8"))["services"]

    def test_it_reads_no_variable_and_adds_one_container(self):
        self.assertEqual(re.findall(r"\$\{", self.text), [])
        self.assertEqual(sorted(self.more), ["backend", "celery-count-models"])
        self.assertEqual(sorted(set(self.more) - set(self.local)), ["celery-count-models"])
        named = [name for service in self.more.values() for name in settings_of(service)]
        self.assertEqual([name for name in named if re.search("SECRET|PASSWORD|TOKEN|KEY", name)], [])       # no setting is a secret

    def test_the_server_hands_a_job_to_the_worker_and_both_share_the_folder_of_the_jobs(self):
        server, worker = settings_of(self.more["backend"]), settings_of(self.more["celery-count-models"])
        for service in (server, worker):
            self.assertEqual((service["COUNT_MODELS_RUN_HERE"], service["CELERY_TASK_ALWAYS_EAGER"]), ("true", "False"))
            self.assertEqual((service["CELERY_BROKER_URL"], service["CELERY_RESULT_BACKEND"]), ("redis://redis:6379/1", "redis://redis:6379/2"))
        jobs = "local-count-model-jobs:/app/count_model_jobs"
        self.assertEqual((self.more["backend"]["volumes"], self.more["celery-count-models"]["volumes"]), ([jobs], [jobs]))
        # the worker reaches the database and Redis of the local file, with its word, and is built from the server's image
        local = settings_of(self.local["backend"])
        self.assertEqual((worker["DATABASE_URL"], worker["REDIS_URL"]), (local["DATABASE_URL"], local["REDIS_URL"]))
        self.assertEqual(self.more["celery-count-models"]["build"], self.local["backend"]["build"])
        self.assertEqual(self.more["celery-count-models"]["platform"], self.local["backend"]["platform"])
        self.assertEqual(worker["DJANGO_DEBUG"], "True")

    def test_the_worker_is_the_worker_of_a_site(self):
        site, more = self.site["celery-count-models"], self.more["celery-count-models"]
        self.assertEqual(more["command"], site["command"].replace("${LOG_LEVEL:-INFO}", "INFO"))
        self.assertIn("-Q count_models", more["command"])
        self.assertIn("--concurrency=1", more["command"])
        self.assertEqual(more["mem_limit"], site["mem_limit"])
        self.assertEqual(more["healthcheck"]["test"], site["healthcheck"]["test"])

    def test_the_readme_gives_the_step(self):
        readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("docker compose -f docker-compose.local.yml -f docker-compose.local.count-models.yml up --build", readme)
        self.assertIn("It adds a fifth container, a worker that runs the jobs in R; the image of the server holds R and the three packages "
                      "already.", readme)
