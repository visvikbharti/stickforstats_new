"""The health checks of the backend ask a route that exists.

The compose file asked ``/api/health``, which no URL pattern matches. Where the redirect to HTTPS is switched on, that
check passed whatever the path: the server redirects a plain request before it looks at the path, and ``curl -f``
counts a redirect as a success. Where the redirect is off, as in a local start, the container was reported unhealthy
while it answered every request. Both checks, the one of the compose file and the one of the image, now ask the route
of the health check and say that the request came over HTTPS.
"""
import re
import shlex
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import Resolver404, resolve

ROOT = Path(settings.BASE_DIR).parent
THE_ROUTE = "/api/v1/health/"
OVER_HTTPS = "X-Forwarded-Proto: https"
# What the settings switch on where the debug switch is off: the redirect, and the header by which a proxy says that
# a request came over HTTPS. A test run may have the debug switch on, so the tests below set the two themselves.
AS_IN_PRODUCTION = {"SECURE_SSL_REDIRECT": True, "SECURE_PROXY_SSL_HEADER": ("HTTP_X_FORWARDED_PROTO", "https")}


def of_the_compose_file():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    return compose["services"]["backend"]["healthcheck"]["test"]


def of_the_image():
    text = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    command = re.search(r"^HEALTHCHECK [^\n]*\\\n\s+CMD (.+?) \|\| exit 1$", text, re.M).group(1)
    return ["CMD", *shlex.split(command)]


class TheHealthChecksOfTheBackendTest(TestCase):
    def test_each_check_asks_the_route_of_the_health_check_as_a_request_over_https(self):
        for name, check in (("docker-compose.yml", of_the_compose_file()), ("backend/Dockerfile", of_the_image())):
            with self.subTest(file=name):
                self.assertEqual(check[:2], ["CMD", "curl"])
                addresses = [urlsplit(word) for word in check if word.startswith("http")]
                self.assertEqual([(a.scheme, a.netloc, a.path, a.query) for a in addresses], [("http", "localhost:8000", THE_ROUTE, "")])
                # the path is a route of the URL configuration
                self.assertEqual(resolve(addresses[0].path).url_name, "health-check")
                # curl fails on a status of 400 and above
                self.assertTrue(any(re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", word) for word in check), check)
                # the request says that it came over HTTPS, so that the server looks at the path and does not redirect
                self.assertIn(OVER_HTTPS, check)
                self.assertEqual(check[check.index(OVER_HTTPS) - 1], "-H")
        # the settings read that header where they redirect
        source = (Path(settings.BASE_DIR) / "stickforstats" / "settings.py").read_text(encoding="utf-8")
        production = source[source.index("if not DEBUG:\n    SECURE_SSL_REDIRECT = True"):]
        self.assertIn('    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")\n', production[:600])

    @override_settings(**AS_IN_PRODUCTION)
    def test_the_route_answers_and_the_path_that_was_asked_before_is_no_route(self):
        answer = self.client.get(THE_ROUTE, HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(answer.status_code, 200)
        self.assertEqual((answer.json()["status"], answer.json()["database"]), ("healthy", "connected"))
        for gone in ("/api/health", "/api/health/"):
            with self.assertRaises(Resolver404):
                resolve(gone)
            self.assertEqual(self.client.get(gone, HTTP_X_FORWARDED_PROTO="https").status_code, 404, gone)

    @override_settings(**AS_IN_PRODUCTION)
    def test_without_the_header_every_path_is_redirected_whether_it_is_a_route_or_not(self):
        # curl -f counts the redirect as a success: a check without the header passes whatever it asks
        for path in (THE_ROUTE, "/api/health", "/no/such/route/"):
            self.assertEqual(self.client.get(path).status_code, 301, path)
        self.assertEqual(self.client.get("/no/such/route/", HTTP_X_FORWARDED_PROTO="https").status_code, 404)

    @override_settings(SECURE_SSL_REDIRECT=False)
    def test_where_nothing_is_redirected_the_route_answers_and_the_old_path_does_not(self):
        # a local start with the debug switch on: the check of the compose file reported a server that answered as unhealthy
        self.assertEqual(self.client.get(THE_ROUTE, HTTP_X_FORWARDED_PROTO="https").status_code, 200)
        self.assertEqual(self.client.get(THE_ROUTE).status_code, 200)
        self.assertEqual(self.client.get("/api/health").status_code, 404)

    def test_no_other_service_of_the_compose_file_asks_the_backend_for_a_path_that_is_no_route(self):
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        asked = {}
        for name, service in compose["services"].items():
            check = (service.get("healthcheck") or {}).get("test") or []
            words = check if isinstance(check, list) else shlex.split(check)
            for word in words:
                if ":8000" in word:
                    asked[name] = urlsplit(word).path
        self.assertEqual(asked, {"backend": THE_ROUTE})
