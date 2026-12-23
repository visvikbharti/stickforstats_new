"""The paragraph on provenance of Additional file 1 names the last commit that changed the server.

The paragraph says that the numbers of the document hold for the code of the server (the directory backend/ without
its tests) as it stands at one commit, "the last commit that changed it", and that the scripts of the replication
package were run on that code. This test holds the commit to the history of the repository: it is the last commit
that changed a file under backend/ that is no test. So the code of the server cannot change without the paragraph
(and so without the runs that the paragraph speaks of).

Where the history is not there, the test is skipped and says so: on an extracted archive, which has no git
repository, and in a shallow clone, as on the runners of GitHub. It runs on the machine of the authors before a push.
"""
import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ADDITIONAL_FILE_1 = REPO / "paper" / "bmc_bioinformatics" / "additional_file_1.md"


def is_a_test(path):
    parts = path.split("/")
    return "tests" in parts or "__tests__" in parts or parts[-1].startswith("test_") or parts[-1] == "conftest.py"


def git(*arguments):
    return subprocess.run(["git", *arguments], cwd=REPO, capture_output=True, text=True, check=True).stdout


def the_commit_that_the_paragraph_names():
    text = re.sub(r"<!--.*?-->", "", ADDITIONAL_FILE_1.read_text(encoding="utf-8"), flags=re.S)
    paragraph = text.split("## Provenance and reproducibility", 1)[1].split("What was run for each part:", 1)[0]
    named = re.findall(r"as it stands at commit\s+\*\*`([0-9a-f]{40})`\*\*, the last commit that changed it", paragraph)
    assert len(named) == 1, named
    return named[0]


def the_last_commit_that_changed_the_server():
    """The newest commit of the history of HEAD that changed a file under backend/ that is no test."""
    log = git("log", "--format=commit %H", "--name-only", "--no-renames", "--", "backend")
    commit = None
    for line in log.split("\n"):
        if line.startswith("commit "):
            commit = line.split()[1]
        elif line.strip() and not is_a_test(line.strip()):
            return commit
    return None


class TheProvenanceNamesTheLastCommitOfTheServerTest(unittest.TestCase):
    def setUp(self):
        try:
            if git("rev-parse", "--is-inside-work-tree").strip() != "true":
                raise OSError("no work tree")
            shallow = git("rev-parse", "--is-shallow-repository").strip() == "true"
            top = Path(git("rev-parse", "--show-toplevel").strip()).resolve()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("no git repository here (an extracted archive): the history is not there to be read")
        if top != REPO.resolve():
            self.skipTest("this folder lies in another git repository: the history of this tree is not there to be read")
        if shallow:
            self.skipTest("a shallow clone: the history is not there to be read")

    def test_the_paragraph_names_the_last_commit_that_changed_the_server(self):
        self.assertEqual(the_commit_that_the_paragraph_names(), the_last_commit_that_changed_the_server())

    def test_no_file_of_the_server_is_changed_and_not_committed(self):
        changed = [line[3:] for line in git("status", "--porcelain", "--", "backend").split("\n") if line.strip()]
        self.assertEqual([path for path in changed if not is_a_test(path)], [])

    def test_what_counts_as_a_test(self):
        self.assertTrue(is_a_test("backend/tests/data/places_that_may_hold_a_phrase/server.json"))
        self.assertTrue(is_a_test("backend/core/guardian/tests/test_router.py"))
        self.assertFalse(is_a_test("backend/core/precision_of_an_answer.py"))
        self.assertFalse(is_a_test("backend/requirements.txt"))


class TheParagraphIsReadTest(unittest.TestCase):
    def test_the_paragraph_names_one_commit_in_full(self):
        self.assertRegex(the_commit_that_the_paragraph_names(), r"^[0-9a-f]{40}$")
