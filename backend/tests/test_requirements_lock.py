"""The lock file and the list it is compiled from must agree.

`requirements.in` says what the project needs, as version ranges. `requirements.txt` is compiled from it and is
what the Dockerfile, CI and the README install: every package pinned to one version, with hashes. Before the
lock existed, each of those installed from a list of ranges with no upper bound, so the same commit ran a
different SciPy depending on the day and the Python version, and the paper named versions its numbers were not
computed with.

These tests read the two files only; they do not look at what is installed.
"""

import re
from pathlib import Path

from django.test import SimpleTestCase
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

BACKEND = Path(__file__).resolve().parent.parent
LOOSE = BACKEND / "requirements.in"
LOCK = BACKEND / "requirements.txt"

PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([^\s;\\]+)")


def read_loose(path=LOOSE):
    """The requirements a person wrote: one `Requirement` per non-comment line."""
    found = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            found.append(Requirement(line))
    return found


def read_lock(path=LOCK):
    """The lock as {canonical name: (version, number of hashes)}, plus the lines that pin nothing."""
    pins, unpinned = {}, []
    current = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("--hash="):
            if current is None:
                unpinned.append(line)
            else:
                version, hashes = pins[current]
                pins[current] = (version, hashes + 1)
            continue
        match = PIN.match(line)
        if match is None:
            unpinned.append(line)
            current = None
            continue
        current = canonicalize_name(match.group(1))
        pins[current] = (Version(match.group(2)), 0)
    return pins, unpinned


class RequirementsLockTest(SimpleTestCase):
    def test_the_stale_pinned_file_is_gone(self):
        # It pinned SciPy 1.11.3 and nothing installed it; a second list of versions can only disagree.
        self.assertFalse((BACKEND / "requirements-pinned.txt").exists())

    def test_every_line_of_the_lock_is_an_exact_pin(self):
        pins, unpinned = read_lock()
        self.assertEqual(unpinned, [], "the lock holds a line that is not `name==version`")
        self.assertGreater(len(pins), 0)

    def test_every_pin_carries_a_hash(self):
        pins, _ = read_lock()
        missing = sorted(name for name, (_, hashes) in pins.items() if hashes == 0)
        self.assertEqual(missing, [], "pip only refuses a tampered or swapped file for packages that carry a hash")

    def test_every_requirement_is_locked_inside_its_range(self):
        pins, _ = read_lock()
        problems = []
        for requirement in read_loose():
            name = canonicalize_name(requirement.name)
            if name not in pins:
                problems.append(f"{requirement.name}: in requirements.in, not in the lock")
            elif not requirement.specifier.contains(pins[name][0], prereleases=True):
                problems.append(f"{requirement.name}: locked at {pins[name][0]}, outside {requirement.specifier}")
        self.assertEqual(problems, [], "recompile the lock (the command is at the top of requirements.txt)")

    def test_the_lock_says_how_it_was_made(self):
        head = LOCK.read_text(encoding="utf-8").splitlines()[:3]
        self.assertTrue(any("--python-version 3.11" in line and "--generate-hashes" in line for line in head), head)
