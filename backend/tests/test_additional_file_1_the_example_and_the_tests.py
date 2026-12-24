"""Additional file 1: the transcript of part S1.2.2 is what the route answers, and section S1.4 is what its script writes.

The example of part S1.2.2 is executed here as the document prints it. In the place of the published client stands a
stand-in whose ``post`` puts the same request to the same route through Django's test client, so the test needs no
running server; what the example prints is compared with the transcript, line by line.
"""
import contextlib
import importlib.util
import io
import re
import sys
import types
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

ROOT = Path(settings.BASE_DIR).parent
ADDITIONAL_FILE_1 = ROOT / "paper" / "bmc_bioinformatics" / "additional_file_1.md"
MANUSCRIPT = ROOT / "paper" / "bmc_bioinformatics" / "manuscript.md"


def without_notes(text):
    """The text without the notes for the reader of the drafts, which quote the words that went."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def the_part(begins, ends):
    text = ADDITIONAL_FILE_1.read_text(encoding="utf-8")
    return text[text.index(begins):text.index(ends)]


class TheExampleOfPartS122Test(APITestCase):

    def setUp(self):
        cache.clear()
        self.part = the_part("### S1.2.2 Guardian's answer over the API\n", "### S1.2.3 ")
        self.code = re.search(r"```python\n(.*?)```", self.part, flags=re.S).group(1)
        self.transcript = re.search(r"Output, from a local server of version 1\.3\.0:\n\n```\n(.*?)\n```", self.part, flags=re.S).group(1)

    def run_the_example(self):
        """What the example prints, with the request put to the route through the test client."""
        test = self

        class StandIn:
            def __init__(self, base_url):
                test.assertEqual(base_url, "http://localhost:8000/api/v1")

            def post(self, path, json):
                response = test.client.post("/api/v1/" + path, json, format="json")
                test.assertEqual(response.status_code, 200, response.content[:300])
                return response.json()

        module = types.ModuleType("stickforstats")
        module.StickForStats = StandIn
        printed = io.StringIO()
        before = sys.modules.get("stickforstats")
        sys.modules["stickforstats"] = module
        try:
            with contextlib.redirect_stdout(printed):
                exec(compile(self.code, "the example of part S1.2.2", "exec"), {"__name__": "the_example"})
        finally:
            if before is None:
                del sys.modules["stickforstats"]
            else:
                sys.modules["stickforstats"] = before
        return printed.getvalue().rstrip("\n")

    def test_the_transcript_is_what_the_example_prints(self):
        printed = self.run_the_example().split("\n")
        transcript = self.transcript.split("\n")
        self.assertEqual(printed[0], f"seed = 20260804 | numpy {np.__version__}")
        self.assertEqual(printed, transcript)

    def test_what_the_text_says_of_the_answer_is_in_the_transcript(self):
        said = " ".join(self.part.split())
        for line in ("final_test    : welch_t", "n_cascades    : 0", "  welch_t        passed=False", "      alternatives: ['mann_whitney']",
                     "status        : caveats | can_proceed: True | rerouted: False", "score         : None"):
            self.assertIn(line, self.transcript.split("\n"))
        self.assertIn("Not assessed: Independence was not assessed", self.transcript)
        self.assertIn("result        : Welch's t-test |", self.transcript)
        for sentence in ("Version 1.3.0 does not replace the requested test: `final_test` is Welch's test",
                         "`n_cascades` is 0 and `rerouted` is `False`",
                         "`passed=False` says that a check reported a finding, and not that the test was stopped",
                         "the Mann-Whitney test is named beside it and is not run",
                         "independence is reported as not assessed and the answer carries no score"):
            self.assertIn(sentence, said)
        # what the part showed of version 1.2.0 is gone
        for gone in ("final_test    : mann_whitney", "n_cascades    : 1", '"result": null', "The Guardian cascade over the API", "permutation_test"):
            self.assertNotIn(gone, without_notes(self.part))

    def test_the_two_samples_are_what_the_text_says(self):
        self.assertIn("rng.exponential(scale=1.0, size=20)", self.code)
        self.assertIn("rng.exponential(scale=2.0, size=20)", self.code)
        self.assertIn("Two exponential samples, the second with twice the scale of the first, are drawn under a stated seed",
                      " ".join(self.part.split()))


class SectionS14Test(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        spec = importlib.util.spec_from_file_location("guardian_tests_counted", ROOT / "paper" / "replication" / "guardian_tests_counted.py")
        cls.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.script)
        cls.text = ADDITIONAL_FILE_1.read_text(encoding="utf-8")
        cls.section = cls.text[cls.text.index("## S1.4 "):cls.text.index("## S1.5 ")]

    def test_the_section_is_the_one_that_the_script_writes(self):
        counted = self.script.count()
        self.assertEqual(self.text.count(self.script.render_s1_4(counted)), 1,
                         "the tests have changed: python paper/replication/guardian_tests_counted.py --write")
        self.assertIn(f"| **All {counted['files']} files** | **{counted['tests']:,}** |", self.section)
        # the two numbers are those of the main text
        self.assertIn(self.script.sentence(counted), MANUSCRIPT.read_text(encoding="utf-8"))

    def test_it_names_no_test_file_that_has_left(self):
        named = re.findall(r"`((?:backend|frontend)/[^`]+)`", self.section)
        self.assertGreater(len(named), 50)
        for name in named:
            self.assertTrue((ROOT / name).is_file(), name)
        # two tables: the files that test Guardian's code, and the files that hold the wording of a document
        counted = self.script.count()
        rows = re.findall(r"(?m)^\| `(backend/[^`]+)` \| (\d+) \|$", self.section)
        of_documents = re.findall(r"(?m)^\| `(backend/[^`]+)` \| ([^|]+) \| (\d+) \|$", self.section)
        self.assertEqual(len(rows) + len(of_documents), len(named))
        self.assertEqual((len(rows), sum(int(tests) for _name, tests in rows)), (counted["files"], counted["tests"]))
        self.assertEqual((len(of_documents), sum(int(tests) for _name, _read, tests in of_documents)),
                         (counted["document_files"], counted["document_tests"]))
        self.assertEqual(set(dict(rows)) & {name for name, _read, _tests in of_documents}, set())
        for name, read, _tests in of_documents:
            self.assertEqual(read, "; ".join(counted["documents_read"][name[len("backend/"):]]), name)

    def test_it_says_what_is_counted_and_what_is_not(self):
        for said in ("A test file of the backend is counted when it imports Guardian's package (`core.guardian`)",
                     "Nothing is run for the count, and a test runner reports a larger number where a class of tests inherits the tests of another.",
                     "The tests of the other parts of the platform and the tests of the web client are not counted here."):
            self.assertIn(said, self.section)
        # the counts of the earlier version by eight suites, and its whole-suite totals, are gone
        for gone in ("Guardian middleware (backend)", "GuardianComponents.test.jsx", "useGuardianReport.test.js", "1,427", "1,031", "2,458",
                     "Backend Guardian subtotal", "--only s1_4"):
            self.assertNotIn(gone, without_notes(self.section))

    def test_the_replacement_refuses_a_text_without_its_two_marker_lines(self):
        with self.assertRaises(SystemExit):
            self.script.replace_in("no marker lines here", "x")
        with self.assertRaises(SystemExit):
            self.script.replace_in(self.script.ENDS + "\n" + self.script.BEGINS, "x")
        self.assertEqual(self.script.replace_in(f"a\n{self.script.BEGINS}\nold\n{self.script.ENDS}\nb", "NEW"), "a\nNEW\nb")


class TheDescriptionInTheMainTextTest(SimpleTestCase):

    def test_the_main_text_describes_section_s1_4_as_it_is(self):
        text = re.sub(r"<!--.*?-->", "", MANUSCRIPT.read_text(encoding="utf-8"), flags=re.S)
        self.assertIn("(S1.4) Guardian's tests: the test files of the backend that import Guardian's package, in two tables (those that test its "
                      "code, and those that hold the wording of a document to the code), each with its number of test functions, counted by "
                      "`paper/replication/guardian_tests_counted.py`;", text)
        for gone in ("22 integration, 16 middleware", "25 component and 30 hook frontend tests", "Guardian test-suite coverage"):
            self.assertNotIn(gone, text)

    def test_the_provenance_says_which_parts_are_of_which_version(self):
        text = " ".join(re.sub(r"<!--.*?-->", "", ADDITIONAL_FILE_1.read_text(encoding="utf-8"), flags=re.S).split())
        self.assertIn("they were run against a local server of version 1.3.0", text)
        self.assertIn("S1.4 is written by `paper/replication/guardian_tests_counted.py`, which counts the test functions in the files of the backend.", text)
        self.assertNotIn("are those of version 1.2.0", text)
        self.assertNotIn("Sections S1.1, S1.3 and S1.4 are regenerated in full by", text)


class TheExampleOfPartS123Test(APITestCase):
    """The example is executed as the document prints it. The stand-in for the client sends what the client sends: the
    two groups, the alternative and the level, to the route of the Mann-Whitney test."""

    def setUp(self):
        cache.clear()
        self.part = the_part("### S1.2.3 A rank test, beside R's\n", "### S1.2.4 ")
        self.code = re.search(r"```python\n(.*?)```", self.part, flags=re.S).group(1)
        self.transcript = re.search(r"repository\):\n\n```\n(.*?)\n```", self.part, flags=re.S).group(1)

    def run_the_example(self):
        test = self

        class Answer:
            def __init__(self, body):
                self.high_precision_result = body["high_precision_result"]

        class RankTests:
            def mann_whitney(self, group1, group2):
                response = test.client.post("/api/v1/nonparametric/mann-whitney/",
                                            {"group1": group1, "group2": group2, "alternative": "two-sided", "alpha": 0.05}, format="json")
                test.assertEqual(response.status_code, 200, response.content[:300])
                return Answer(response.json())

        class StandIn:
            nonparametric = RankTests()

            def __init__(self, base_url):
                test.assertEqual(base_url, "http://localhost:8000/api/v1")

        module = types.ModuleType("stickforstats")
        module.StickForStats = StandIn
        printed = io.StringIO()
        before = sys.modules.get("stickforstats")
        sys.modules["stickforstats"] = module
        try:
            with contextlib.redirect_stdout(printed):
                exec(compile(self.code, "the example of part S1.2.3", "exec"), {"__name__": "the_example"})
        finally:
            if before is None:
                del sys.modules["stickforstats"]
            else:
                sys.modules["stickforstats"] = before
        return printed.getvalue().rstrip("\n")

    def test_the_transcript_is_what_the_example_prints(self):
        self.assertEqual(self.run_the_example().split("\n"), self.transcript.split("\n"))
        # the stand-in sends what the client of the repository sends
        client = (ROOT / "sdk" / "python" / "src" / "stickforstats" / "nonparametric.py").read_text(encoding="utf-8")
        call = client[client.index("    def mann_whitney("):client.index("    def wilcoxon(")]
        self.assertIn('resp = self._client.post("nonparametric/mann-whitney/", json=payload)', call)
        for key in ('"group1": group1,', '"group2": group2,', '"alternative": alternative,', '"alpha": alpha,'):
            self.assertIn(key, call)
        self.assertIn('alternative: str = "two-sided",', call)

    def test_the_p_value_is_the_exact_one_given_the_ties_and_r_gives_an_approximation(self):
        said = " ".join(without_notes(self.part).split())
        p = float(re.search(r"p_value      : (\S+)", self.transcript).group(1))
        # an exact count from the tied ranks, made here and not by the application: the number of ways to choose the first
        # group whose sum of ranks lies at least as far from its expectation as the one observed
        import math
        from fractions import Fraction

        from scipy.stats import rankdata
        names = {}
        exec(compile(self.code.split("r = sfs.")[0].split("sfs = StickForStats")[1].split("\n", 1)[1], "the two groups", "exec"), names)
        oj, vc = names["OJ"], names["VC"]
        doubled = [int(round(2 * rank)) for rank in rankdata(oj + vc)]
        ways = [dict() for _ in range(len(oj) + 1)]
        ways[0][0] = 1
        for rank in doubled:
            for size in range(len(oj) - 1, -1, -1):
                for total, count in list(ways[size].items()):
                    ways[size + 1][total + rank] = ways[size + 1].get(total + rank, 0) + count
        centre = Fraction(sum(doubled) * len(oj), len(doubled))
        observed = sum(doubled[:len(oj)])
        far = sum(count for total, count in ways[len(oj)].items() if abs(total - centre) >= abs(observed - centre))
        self.assertEqual(float(Fraction(far, math.comb(len(doubled), len(oj)))), p)
        self.assertIn("The p-value is the exact one given the ties", said)
        # what R gives stands in the file of what the R script printed
        printed = (ROOT / "paper" / "replication" / "other_software" / "what_they_printed.txt").read_text(encoding="utf-8")
        r_line = re.search(r'wilcox\.test\(len ~ supp, data = ToothGrowth\): method = "Wilcoxon rank sum test with continuity correction" ; '
                           r"W = 575\.5 ; p = (\S+)", printed)
        self.assertIsNotNone(r_line)
        self.assertIn("its warning: cannot compute exact p-value with ties", printed)
        self.assertIn(f"`W = 575.5`, and `p-value = {float(r_line.group(1)):.5f}`, by the normal approximation with a continuity correction, "
                      'with the warning "cannot compute exact p-value with ties"', said)
        self.assertIn("U statistic  : 575.5", self.transcript)
        # the number of the earlier version was that approximation
        earlier = re.search(r"Version 1\.2\.0 of the platform returned `(\S+)`, which was that approximation\.", said).group(1)
        self.assertEqual(f"{float(earlier):.10f}", f"{float(r_line.group(1)):.10f}")
        self.assertNotEqual(f"{p:.5f}", f"{float(earlier):.5f}")
        for gone in ("Agreement to R's printed precision", "cross-checked against R"):
            self.assertNotIn(gone, without_notes(self.part))


class TheCallsOfTheClientTest(SimpleTestCase):
    """Part S1.2.4 is written for the client of the repository, version 1.3.0, and says in one sentence what the client
    of PyPI does against a server of version 1.3.0. Both are held to what the two scripts printed with both clients."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.part = without_notes(the_part("### S1.2.4 The calls of the client, and the earlier client of PyPI\n", "### S1.2.5 "))
        cls.flat = " ".join(cls.part.split())
        cls.printed = (ROOT / "paper" / "replication" / "python_client" / "what_they_printed.txt").read_text(encoding="utf-8")

    def runs(self, number):
        """What a run of the scope script printed: {call: (RUNS or FAILS, the rest of the line)}."""
        block = self.printed.split(f"# {number}. scope_of_the_client.py")[1].split("\n# ")[0]
        return {line[:38].strip(): (line[39:46].strip(), line[47:].strip()) for line in block.splitlines()[1:] if line.strip()}

    def test_the_table_is_what_the_client_of_the_repository_printed(self):
        ours, published = self.runs(1), self.runs(2)
        self.assertIn("# 1. scope_of_the_client.py, with the client of the repository:", self.printed)
        self.assertIn("# 2. scope_of_the_client.py, with the client of PyPI:", self.printed)
        self.assertEqual(list(ours), list(published))
        rows = dict(re.findall(r"(?m)^\| `([a-z_.]+)` \| (.+) \|$", self.part))
        self.assertEqual(sorted(rows), sorted(ours))
        self.assertEqual(len(ours), 13)
        for call, (kind, _rest) in ours.items():
            self.assertEqual((kind, rows[call]), ("RUNS", "runs"), call)
        # the two subcommands of the command line that take a data file
        self.assertIn("| `sfs analyze --file … --test ttest` | runs |", self.part)
        self.assertIn("| `sfs profile --file …` | runs |", self.part)
        self.assertIn("with the client of the repository it printed the answer of the # route (Welch's t-test) and ended with status 0",
                      " ".join(self.printed.split()))
        # the typed fields of the result of a test are empty: the numbers stand in the answer itself
        for call in ("stats.ttest", "stats.anova", "stats.correlation", "categorical.chi_square_independence", "categorical.fishers_exact",
                     "nonparametric.kruskal_wallis", "nonparametric.mann_whitney", "nonparametric.wilcoxon"):
            self.assertIn('"p_value": null', ours[call][1], call)
        self.assertIn("The typed fields of the result of a test (`statistic`, `t_statistic`, `p_value`) are empty: the numbers stand in the "
                      "answer itself", self.flat)
        # the call of a question has left the client, its command and the table
        self.assertNotIn("autonomous.query", self.part)
        self.assertNotIn("autonomous.query", self.printed)
        client = ROOT / "sdk" / "python" / "src" / "stickforstats"
        self.assertNotIn("def query(", (client / "autonomous.py").read_text(encoding="utf-8"))
        self.assertNotIn("def query(", (client / "cli.py").read_text(encoding="utf-8"))
        self.assertIn("The client has no call for a question in plain English: the route `autonomous/query/` reads none in version 1.3.0 "
                      "and answers 501.", self.flat)

    def test_what_each_client_shows_of_guardians_answer(self):
        ours = self.printed.split("# 3. the_typed_summary.py, with the client of the repository:")[1].split("\n# ")[0].strip().splitlines()
        published = self.printed.split("# 4. the_typed_summary.py, with the client of PyPI:")[1].split("\n# ")[0].strip().splitlines()
        the_answer = "the answer itself     : status = caveats | assumptions_satisfied = False | confidence_score = None"
        self.assertEqual(ours, [the_answer, "the typed summary     : passed = False | confidence = None | status = caveats"])
        # the client of PyPI no longer shows a passed check; where the answer has no score it shows the 1.0 it starts from
        self.assertEqual(published, [the_answer, "the typed summary     : passed = False | confidence = 1.0 | status = caveats"])
        block = re.search(r"```\n(the answer itself .*?)\n```", self.part, flags=re.S)
        self.assertEqual(block.group(1).splitlines(), ours)
        # the client of the repository reads the server's own two names, and is numbered as the server
        models = (ROOT / "sdk" / "python" / "src" / "stickforstats" / "models.py").read_text(encoding="utf-8")
        self.assertIn('validation_alias=AliasChoices("confidence_score", "confidence")', models)
        self.assertIn('validation_alias=AliasChoices("assumptions_satisfied", "passed")', models)
        project = (ROOT / "sdk" / "python" / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('version = "1.3.0"', project)
        installation = without_notes(the_part("### S1.2.1 Installation\n", "### S1.2.2 "))
        self.assertIn('$ python -m venv venv && ./venv/bin/pip install "./sdk/python[cli]"\n'
                      '$ ./venv/bin/python -c "import stickforstats; print(stickforstats.__version__)"\n1.3.0\n'
                      "$ ./venv/bin/sfs --version\nsfs, version 1.3.0\n", installation)
        flat = " ".join(installation.split())
        self.assertIn("in version 1.3.0, and that version is on PyPI since 24 December 2026 (`pip install \"stickforstats[cli]\"`). "
                      "The transcript below installed it from a copy of the repository, in the folder of that copy; the earlier client "
                      "of PyPI, version 0.4.0, is the subject of part S1.2.4:", flat)
        for gone in ("it goes to PyPI", "until then"):
            self.assertNotIn(gone, flat)

    def test_the_one_sentence_on_the_client_of_pypi(self):
        published = self.runs(2)
        refused = [call for call, (kind, _rest) in published.items() if kind == "FAILS"]
        self.assertEqual((len(refused), len(published)), (8, 13))
        self.assertEqual(sorted(call for call, (kind, _rest) in published.items() if kind == "RUNS"),
                         ["autonomous.cascade", "autonomous.profile", "categorical.fishers_exact", "nonparametric.mann_whitney",
                          "nonparametric.wilcoxon"])
        self.assertIn('with the client of PyPI it printed "Error: Invalid input" and ended # with status 1', " ".join(self.printed.split()))
        sentence = ("The earlier client of PyPI, version 0.4.0, was written for version 1.2.0 of the server: against a server of version "
                    "1.3.0 eight of the thirteen calls of the table, and `sfs analyze`, are refused, because it sends what the routes do "
                    "not read, and its typed summary of Guardian's answer shows `passed = False` wherever a check found something or an "
                    "assumption was not assessed, and a confidence of 1.0 where the answer has no score, which is the value that this "
                    "client starts from: the score is read from `confidence_score` of the answer itself.")
        self.assertEqual(self.flat.count(sentence), 1)
        self.assertTrue(self.flat.endswith(sentence))                   # it is the last sentence of the part
        # what the server sends for that client is held by tests/test_the_published_client_reads_a_true_summary.py
        self.assertTrue((Path(settings.BASE_DIR) / "tests/test_the_published_client_reads_a_true_summary.py").is_file())

    def test_the_main_text_speaks_of_the_client_of_the_repository_and_says_what_the_published_one_does(self):
        text = re.sub(r"<!--.*?-->", "", MANUSCRIPT.read_text(encoding="utf-8"), flags=re.S)
        self.assertIn("A Python client is in the repository (`sdk/python`, version 1.3.0) and on PyPI in the same version (`pip install "
                      "stickforstats`); it connects to a StickForStats backend (a local Docker deployment or a hosted instance) through "
                      "its REST API (Additional file 1, part S1.2). The earlier client of PyPI, version 0.4.0, was written for version "
                      "1.2.0 of the server: against a server of version 1.3.0 eight of the "
                      "thirteen calls that were tried are refused, and its typed summary of Guardian's answer shows a check as passed only "
                      "where nothing was found and every assumption was assessed, with a confidence of 1.0 where the answer has no score "
                      "(Additional file 1, part S1.2.4).", text)
        for gone in ("its typed summary of Guardian's answer is not to be read", "A Python client SDK is available on PyPI",
                     "it goes to PyPI", "until then"):
            self.assertNotIn(gone, text)

    def test_the_two_scripts_are_in_the_repository(self):
        folder = ROOT / "paper" / "replication" / "python_client"
        for name in ("scope_of_the_client.py", "the_typed_summary.py", "what_they_printed.txt", "README.md"):
            self.assertTrue((folder / name).is_file(), name)
        for name in ("scope_of_the_client.py", "the_typed_summary.py"):
            self.assertIn(f"`paper/replication/python_client/{name}`", self.part)
        # the second script puts the request of part S1.2.2 to the server, plainly and through the typed call of the client,
        # and prints the two lines that the part shows
        typed = (folder / "the_typed_summary.py").read_text(encoding="utf-8")
        example = the_part("### S1.2.2 Guardian's answer over the API\n", "### S1.2.3 ")
        for line in ("rng = np.random.default_rng(20260804)", "a = rng.exponential(scale=1.0, size=20).round(6).tolist()",
                     "b = rng.exponential(scale=2.0, size=20).round(6).tolist()"):
            self.assertIn(line, typed)
        for line in ("a = rng.exponential(scale=1.0, size=20).round(6).tolist()", "b = rng.exponential(scale=2.0, size=20).round(6).tolist()",
                     "SEED = 20260804"):
            self.assertIn(line, example)
        for line in ('sfs = StickForStats(base_url=sys.argv[1])',
                     'raw = sfs.post("autonomous/cascade/", json={"data": {"a": a, "b": b}, "test": "t_test", "alpha": 0.05})',
                     'typed = sfs.autonomous.cascade({"a": a, "b": b}, test="t_test")', 'print("the answer itself     : status =",',
                     'print("the typed summary     : passed =", g.passed, "| confidence =", g.confidence,'):
            self.assertIn(line, typed, line)
        scope = (folder / "scope_of_the_client.py").read_text(encoding="utf-8")
        calls = re.findall(r'(?m)^    \("([a-z_.]+)", lambda: sfs\.', scope)
        self.assertEqual(calls, list(self.runs(1)))
