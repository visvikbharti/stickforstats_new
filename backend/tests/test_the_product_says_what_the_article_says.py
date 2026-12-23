"""The product says what the article says: the phrases that left the manuscript are not said by the software.

The reviewers found that the manuscript said more than the software does: that a test is rerouted or chosen for the
user, that the software validates or guarantees an analysis, fifty digits as a headline, a language model that is not
connected, counts that no script makes, compliance as a property, checks that are not those of the registry, and a
verdict on a manuscript. The manuscript was narrowed. This test holds the same list over what the software itself
says: the sources of the client, the strings of the server, the README, the documents that stay in the tree and the
descriptions of the packages.

A place that may hold a phrase is named in backend/tests/data/places_that_may_hold_a_phrase/*.json, with the reason:
a file (a pattern of paths), the kind of phrase, and optionally the words that must stand on the line. An entry that
no line needs any more fails the test, so the list cannot outlive its reasons.

    python backend/tests/test_the_product_says_what_the_article_says.py [--all] [path-prefix ...]

prints the places that are not allowed (with --all: every place, and whether it is allowed).
"""
import ast
import fnmatch
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ALLOWED_DIR = Path(__file__).resolve().parent / "data" / "places_that_may_hold_a_phrase"

#: kind -> (what it is, the pattern, whether upper and lower case are told apart)
PHRASES = {
    "1": ("a test is rerouted, replaced, corrected or chosen for the user",
          r"rerout|alternative test suggested|Correct p\s*=|use alternative test|"
          r"automatic(ally)?\s+(test\s+)?(select|choos|chosen|pick|switch|fall ?back|substitut)|auto-?select|"
          r"(select|choos|chosen|pick)\w*\s+(the\s+)?(right\s+|correct\s+|appropriate\s+|best\s+)?(statistical\s+)?"
          r"tests?\s+automatically", False),
    "2": ("the software validates, verifies, ensures, guarantees or protects",
          r"\bvalidated\b|\bensures\b|\bensuring\b|guarantee|Protection System|Publish Research with Confidence|\brigor\b|\brigorous|"
          r"retract|false discover|\bverified\b|bulletproof", False),
    "3": ("fifty digits as a headline, a real backend, no simulations",
          r"50[- ]decimal|50 decimal places|High[- ]Precision Arithmetic|REAL backend|NOT simulations?|Math\.random|50[- ]digit|fifty[- ]digit", False),
    "4": ("a language model where none is connected", r"Claude-powered|\bLLMs?\b|\bhybrid\b|AI-powered|powered by (AI|Claude)", True),
    "5": ("a count that no script makes", r"\b195\b|38/38|\b\d+\+?\s+(pages|languages|endpoints|API endpoints)\b", False),
    "6": ("compliance or a certificate as a property of the software", r"SOC ?2|21 CFR|Part 11\b", False),
    "7": ("a method that is not the registry's", r"IQR fences|IQR[^.]{0,25}z-scores?|z-scores?[^.]{0,25}IQR|\bruns test\b|sample size (check|adequacy|validator)", False),
    "8": ("a verdict on a manuscript",
          r"\bgrade\b|[\"'>]Poor[\"'<]|major issues|\bverdict|methodological rigor|audits? (their|its|the) assumptions|extraction recall|"
          r"overall[ _]assessment", False),
}
COMPILED = {kind: re.compile(pattern, 0 if cased else re.I) for kind, (_what, pattern, cased) in PHRASES.items()}

#: What is not a place where the software speaks: tests, migrations, what a developer runs by hand, and the article with
#: its replication package, which have tests of their own.
NOT_A_PLACE = ("/__tests__/", "/tests/", "/migrations/", "/test_", ".test.", "/e2e/", "/__mocks__/", "setupTests", "/fixtures/",
               "backend/dev_scripts/", "/management/commands/", "node_modules/")


def kind_of_place(path):
    if path.startswith("paper/") or any(part in "/" + path for part in NOT_A_PLACE):
        return None
    if path.startswith("frontend/src/") and path.endswith((".js", ".jsx", ".ts", ".tsx", ".json")):
        return "client"
    if path in ("frontend/public/index.html", "frontend/public/manifest.json", "frontend/package.json"):
        return "client"
    if path.startswith("backend/") and path.endswith(".py"):
        return "server"
    if path.endswith(".md") or path in ("CITATION.cff", ".zenodo.json", "sdk/python/pyproject.toml", "sdk/r/DESCRIPTION"):
        return "document"
    if path.startswith("sdk/") and path.endswith(".py"):
        return "package"
    return None


#: Folders that an install or a run makes inside a copy of the tree; they hold no file of the repository.
MADE_BY_AN_INSTALL = {".git", "node_modules", "venv", ".venv", ".venv-django", "build", "dist", "coverage", "__pycache__", "staticfiles", "media",
                      ".pytest_cache", "test-results", "playwright-report"}


def tracked():
    """The files of the repository: those that git tracks, or, in an extracted archive (where there is no repository), every
    file of the folder outside what an install or a run makes."""
    listed = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True)
    if listed.returncode == 0 and listed.stdout.strip():
        return [path for path in listed.stdout.splitlines() if (REPO / path).is_file()]
    return sorted(path.relative_to(REPO).as_posix() for path in REPO.rglob("*")
                  if path.is_file() and not MADE_BY_AN_INSTALL.intersection(path.relative_to(REPO).parts[:-1]))


def strings_of_python(text):
    """(line, text) for every string of a Python source that is no docstring: what the code can say."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return [(n, line) for n, line in enumerate(text.splitlines(), 1)]
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add(id(first.value))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            for offset, part in enumerate(node.value.split("\n")):
                found.append((node.lineno + offset, part))
    return found


def lines_of_a_client_source(text):
    """(line, text) for every line of a JavaScript source, without its comments."""
    found, in_block = [], False
    for number, line in enumerate(text.splitlines(), 1):
        code = line
        if in_block:
            if "*/" not in code:
                continue
            code, in_block = code.split("*/", 1)[1], False
        code = re.sub(r"\{?/\*.*?\*/\}?", "", code)
        if "/*" in code:
            code, in_block = code.split("/*", 1)[0], True
        code = re.sub(r"(^|\s)//.*$", "", code)
        code = code.replace("Math.random()", "")        # a call is no claim; the claim is the word in a text
        if code.strip():
            found.append((number, code))
    return found


def places(prefixes=()):
    """Every line that holds a phrase: (path, line, kind, the words found, the text)."""
    found = []
    for path in tracked():
        if prefixes and not path.startswith(tuple(prefixes)):
            continue
        place = kind_of_place(path)
        if place is None:
            continue
        try:
            text = (REPO / path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if place in ("server", "package"):
            lines = strings_of_python(text)
        elif place == "client" and not path.endswith((".json", ".html")):
            lines = lines_of_a_client_source(text)
        else:
            lines = list(enumerate(text.splitlines(), 1))
        for number, line in lines:
            for kind, pattern in COMPILED.items():
                match = pattern.search(line)
                if match:
                    found.append((path, number, kind, match.group(0), line.strip()))
    return found


def allowed_entries():
    entries = []
    for file in sorted(ALLOWED_DIR.glob("*.json")):
        for entry in json.loads(file.read_text(encoding="utf-8")):
            entries.append(dict(entry, listed_in=file.name))
    return entries


def allows(entry, place):
    path, _number, kind, _words, line = place
    return (fnmatch.fnmatch(path, entry["file"]) and str(entry["kind"]) == kind
            and (not entry.get("words") or re.search(entry["words"], line, re.I) is not None))


def not_allowed(found, entries):
    return [place for place in found if not any(allows(entry, place) for entry in entries)]


class TheProductSaysWhatTheArticleSaysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = places()
        cls.entries = allowed_entries()

    def test_no_place_holds_a_phrase_that_left_the_article(self):
        left = not_allowed(self.found, self.entries)
        self.assertEqual(left, [], "\n" + "\n".join(f"{p}:{n}: [{k}] {w!r} in: {t[:160]}" for p, n, k, w, t in left[:60]))

    def test_every_place_that_may_hold_a_phrase_has_its_reason_and_is_still_needed(self):
        for entry in self.entries:
            with self.subTest(entry=entry["file"], kind=entry["kind"], listed_in=entry["listed_in"]):
                self.assertIn(str(entry["kind"]), PHRASES)
                self.assertGreaterEqual(len(entry.get("reason", "").split()), 6, "the reason, in a sentence")
                self.assertTrue(any(allows(entry, place) for place in self.found), "no line needs this entry any more")

    def test_the_search_reads_the_client_the_server_the_documents_and_the_packages(self):
        kinds = {kind_of_place(path) for path in tracked()}
        self.assertEqual(kinds - {None}, {"client", "server", "document", "package"})
        for path in ("README.md", "KNOWN_ISSUES.md", "frontend/public/index.html", "frontend/package.json", "backend/core/guardian/router.py",
                     "frontend/src/components/Landing/ProfessionalLanding.jsx", "docs/API_DOCUMENTATION.md", "sdk/python/README.md"):
            self.assertIsNotNone(kind_of_place(path), path)
        for path in ("paper/bmc_bioinformatics/manuscript.md", "backend/tests/test_release_notes_v130.py",
                     "frontend/src/components/Landing/__tests__/ProfessionalLanding.claims.test.jsx"):
            self.assertIsNone(kind_of_place(path), path)

    def test_a_comment_and_a_docstring_are_no_place_and_a_string_is(self):
        python = 'def f():\n    """It ensures nothing: a docstring."""\n    # it reroutes: a comment\n    return "Publish Research with Confidence"\n'
        self.assertEqual([text for _line, text in strings_of_python(python)], ["Publish Research with Confidence"])
        script = "// 50-decimal precision\nconst a = 1; /* REAL backend */\nconst label = 'High-Precision Arithmetic'; // verdict\nconst r = Math.random();\n"
        kept = " ".join(text for _line, text in lines_of_a_client_source(script))
        self.assertIn("High-Precision Arithmetic", kept)
        for gone in ("50-decimal", "REAL backend", "verdict", "Math.random"):
            self.assertNotIn(gone, kept)


def main(argv):
    show_all = "--all" in argv
    prefixes = [a for a in argv if not a.startswith("--")]
    found, entries = places(prefixes), allowed_entries()
    left = not_allowed(found, entries)
    for path, number, kind, words, text in (found if show_all else left):
        mark = "" if not show_all else ("allowed  " if (path, number, kind, words, text) not in left else "NOT      ")
        print(f"{mark}{path}:{number}: [{kind}] {words!r}: {text[:170]}")
    print(f"{len(found)} places hold a phrase; {len(found) - len(left)} are allowed by name; {len(left)} are not.")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
