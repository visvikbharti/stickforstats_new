"""
The client installs with a plain ``npm ci``.

react-scripts 5.0.1 asks for TypeScript 3 or 4 as a peer, and the client has TypeScript 5, which
i18next asks for. A plain ``npm install`` or ``npm ci`` therefore stopped with ERESOLVE, as the
README's own instruction did for a reader. The CI and the image passed ``--legacy-peer-deps``,
which hides every such conflict, this one and any later one.

The manifest now tells npm which TypeScript react-scripts gets (``overrides``), the lock file is
written without the flag, and the CI and the image install with ``npm ci`` alone, so a new
conflict between peers stops the build. These tests hold the files to that. They do not run npm:
the install itself is the first step of the CI's three client jobs and of the image's build.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
LOCK = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
WHERE_THE_CLIENT_IS_INSTALLED = (".github/workflows/ci.yml", "frontend/Dockerfile", "README.md", "docs/PROJECT_ONBOARDING_2026-06-27.md")


def major(version):
    return int(re.match(r"\D*(\d+)", version).group(1))


class TheClientInstallsWithoutAFlag(unittest.TestCase):

    def test_no_install_command_hides_a_conflict_between_peers(self):
        for name in WHERE_THE_CLIENT_IS_INSTALLED:
            text = (ROOT / name).read_text(encoding="utf-8")
            for flag in ("--legacy-peer-deps", "npm ci --force", "npm install --force", "legacy-peer-deps=true"):
                self.assertNotIn(flag, text, name)
        self.assertFalse((ROOT / "frontend" / ".npmrc").exists() and "legacy-peer-deps" in (ROOT / "frontend" / ".npmrc").read_text())

    def test_the_three_client_jobs_of_the_ci_and_the_image_install_with_npm_ci_alone(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        # The fourth install of the workflow is that of the end-to-end tests, in their own folder.
        self.assertEqual(re.findall(r"^\s*run: (npm (?:ci|install)\b.*)$", ci, flags=re.MULTILINE), ["npm ci"] * 3 + ["npm install"])
        self.assertEqual(len(re.findall(r"working-directory: e2e\n\s*run: npm install$", ci, flags=re.MULTILINE)), 1)
        image = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^RUN (npm (?:ci|install)\b.*)$", image, flags=re.MULTILINE), ["npm ci"])

    def test_the_manifest_says_which_typescript_react_scripts_gets(self):
        self.assertEqual(MANIFEST.get("overrides"), {"react-scripts": {"typescript": "$typescript"}})
        self.assertEqual(major(MANIFEST["devDependencies"]["typescript"]), 5)

    def test_the_override_is_for_the_one_conflict_there_is(self):
        packages = LOCK["packages"]
        asked_by_react_scripts = packages["node_modules/react-scripts"]["peerDependencies"]["typescript"]
        self.assertEqual(asked_by_react_scripts, "^3.2.1 || ^4")
        self.assertEqual(packages["node_modules/i18next"]["peerDependencies"]["typescript"], "^5")
        installed = packages["node_modules/typescript"]["version"]
        self.assertEqual(major(installed), 5)
        self.assertNotIn(str(major(installed)), re.findall(r"\^(\d+)", asked_by_react_scripts))

    def test_the_lock_file_is_the_manifests(self):
        root = LOCK["packages"][""]
        self.assertEqual(root["dependencies"], MANIFEST["dependencies"])
        self.assertEqual(root["devDependencies"], MANIFEST["devDependencies"])
        self.assertEqual(LOCK["lockfileVersion"], 3)

    def test_the_peers_that_the_flag_left_out_are_in_the_lock_file(self):
        # Without the flag npm installs the peers that packages of the client ask for.
        for peer in ("node_modules/@testing-library/dom", "node_modules/mapbox-gl"):
            self.assertIn(peer, LOCK["packages"])
            self.assertTrue(LOCK["packages"][peer].get("peer"), peer)


if __name__ == "__main__":
    unittest.main()
