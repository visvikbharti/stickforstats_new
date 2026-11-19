"""No part of the platform recommends a test from a test of the data.

Version 1.2.0 had a module that took a set of values, ran a normality test on them and recommended a
t-test or its rank counterpart by the outcome (core/automatic_test_selector.py, served at
/api/v1/stats/recommend/). No page called the route; the profiler of an upload ran the module and
returned what it said under "recommendations". The module, its route and that call are gone.
"""
import importlib
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.urls import Resolver404, resolve
from rest_framework.test import APITestCase

BACKEND = Path(settings.BASE_DIR)
ROOT = BACKEND.parent
HERE = Path(__file__).name


def sources(folder, pattern):
    return [path for path in folder.rglob(pattern)
            if "node_modules" not in path.parts and "__pycache__" not in path.parts and path.name != HERE]


class TheFirstRecommenderIsGoneTest(SimpleTestCase):
    def test_its_route_does_not_exist(self):
        with self.assertRaises(Resolver404):
            resolve("/api/v1/stats/recommend/")

    def test_its_module_does_not_exist_and_nothing_names_it(self):
        self.assertFalse((BACKEND / "core/automatic_test_selector.py").exists())
        with self.assertRaises(ImportError):
            importlib.import_module("core.automatic_test_selector")
        naming = [str(path.relative_to(BACKEND)) for path in sources(BACKEND, "*.py")
                  if re.search(r"automatic_test_selector|AutomaticTestSelector", path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(naming, [])

    def test_no_file_of_the_client_names_the_route(self):
        client = ROOT / "frontend/src"
        naming = [str(path.relative_to(client)) for pattern in ("*.js", "*.jsx") for path in sources(client, pattern)
                  if re.search(r"stats/recommend|getTestRecommendation\b", path.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(naming, [])

    def test_the_release_notes_say_so(self):
        notes = " ".join((ROOT / "docs/RELEASE_NOTES_v1.3.0.md").read_text(encoding="utf-8").split())
        self.assertIn("`POST /api/v1/stats/recommend/` is removed, with the module behind it.", notes)
        self.assertIn("keeps the key `recommendations`, which that module filled: it is an empty list now", notes)


@override_settings(SECURE_SSL_REDIRECT=False)
class TheProfileOfAnUploadTest(APITestCase):
    VALUES = {"group": ["a"] * 12 + ["b"] * 12,
              "value": [5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0, 5.3, 5.8, 4.7, 6.1,
                        6.9, 7.4, 6.6, 7.8, 7.1, 6.8, 7.5, 7.0, 7.3, 6.7, 7.9, 7.2]}

    def test_the_answer_keeps_the_key_and_the_list_is_empty(self):
        response = self.client.post("/api/v1/autonomous/profile/", {"data": self.VALUES}, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        answer = response.json()
        self.assertEqual(answer["recommendations"], [])
        # the profile itself is as it was: the questions it infers and the variables it describes
        self.assertTrue(answer["inferred_questions"])
        self.assertEqual(set(answer["variables"]), {"group", "value"})
