"""On three pages the test of independent groups that is offered first is Welch's.

The manuscript says, under "Which test runs": for two independent groups the test that runs is Welch's t-test, and for
three or more groups Welch's ANOVA; Student's t-test and the classical F test run when they are requested by name. The
routes did so. Three pages did not: the Parametric Tests tab of the analysis hub offered "Independent Samples t-test"
and "One-way ANOVA", which were Student's test and the classical F test; /modules/t-test opened with its switch
"Assume equal variances" on; /statistics/advanced-tests offered "Two-Sample T-Test" and "One-Way ANOVA", the same two.

Each page now lists Welch's test first, and the two tests with equal variances bear their names of the registry. The
page of the advanced tests computes in the browser: the numbers that its Jest test holds it to are the routes' answers,
and this file holds the saved answers to the routes.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.guardian import procedures
from tests.saved_answers import differences

SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"
HUB = SRC / "components/statistical-analysis/statistical-tests/ParametricTests.jsx"
HUB_SERVICE = SRC / "components/statistical-analysis/utils/hubTestService.js"
ADVANCED = SRC / "components/statistics/AdvancedStatisticalTests.jsx"
T_TEST_PAGE = SRC / "modules/TTestCompleteModule.jsx"
OF_THE_PAGE = SRC / "components/statistics/__tests__/fixtures/welchOnTheServer.json"
OF_THE_HUB = SRC / "components/statistical-analysis/statistical-tests/__tests__/fixtures/oneWayAnovaResponses.json"


def read(path):
    return path.read_text(encoding="utf-8")


def names_of(source, constant):
    """The names of a menu, in its order, from the constant that the page lists them in."""
    block = source[source.index(f"export const {constant} = ["):]
    block = block[:block.index("];")]
    return re.findall(r"""name: (?:"([^"]+)"|'([^']+)')""", block)


def label(key):
    return procedures.REGISTRY[key].label


@override_settings(RATE_LIMIT_ENABLED=False, SECURE_SSL_REDIRECT=False)
class WelchsTestsAreOfferedFirstTest(TestCase):
    def _post(self, url, body):
        response = APIClient().post(url, body, format="json")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def test_the_menu_of_the_hub(self):
        names = [first or second for first, second in names_of(read(HUB), "TESTS_OF_THE_MENU")]
        self.assertEqual(names, ["One-Sample t-test", label("welch_t"), label("independent_t"), "Paired Samples t-test",
                                 label("welch_anova"), label("one_way_anova")])
        self.assertLess(names.index("Welch's t-test"), names.index("Student's t-test (equal variances)"))
        self.assertLess(names.index("Welch's ANOVA"), names.index("One-way ANOVA (equal variances)"))
        hub = read(HUB)
        # the menu is drawn from that list, and no item is written beside it
        self.assertIn("{TESTS_OF_THE_MENU.map(({ value, name }) => (", hub)
        self.assertNotIn("Independent Samples t-test", hub)
        self.assertNotIn("One-way ANOVA Results", hub)
        # each one-way test is asked for by its name, and a request that names none asks for Welch's
        service = read(HUB_SERVICE)
        self.assertIn("export const runOneWayAnova = async (groups, test = 'welch_anova') => {", service)
        self.assertIn("anova_type: test === 'one_way_anova' ? 'one_way_anova' : 'welch_anova',", service)

    def test_the_menu_of_the_advanced_tests(self):
        page = read(ADVANCED)
        names = [first or second for first, second in names_of(page, "TESTS_OF_THE_PAGE")]
        self.assertEqual(names, [label("welch_t"), label("independent_t"), "Mann-Whitney U Test", label("welch_anova"),
                                 label("one_way_anova"), "Chi-Square Test"])
        # the page opens with Welch's t-test
        self.assertIn("const [testType, setTestType] = useState('welch-t-test');", page)
        self.assertNotIn("Two-Sample T-Test", page)
        self.assertIn("{TESTS_OF_THE_PAGE.map(({ value, name }) => (", page)

    def test_the_switch_of_the_t_test_page_opens_off(self):
        page = read(T_TEST_PAGE)
        self.assertIn("const [equalVariance, setEqualVariance] = useState(false);", page)
        self.assertNotIn("useState(true);  // equal", page)
        self.assertEqual(page.count("setEqualVariance] = useState("), 1)
        self.assertIn(f'? "{label("independent_t")} runs."', page)
        self.assertIn(f': "{label("welch_t")} runs. Turn the switch on to ask for {label("independent_t")}."', page)

    def test_the_saved_answers_of_the_advanced_tests_are_the_routes_answers(self):
        saved = json.loads(read(OF_THE_PAGE))
        self.assertEqual(len(saved["cases"]), 2)
        for case in saved["cases"]:
            with self.subTest(case=case["name"]):
                t = self._post("/api/v1/stats/ttest/", {"test_type": "two_sample", "data1": case["sample1"], "data2": case["sample2"]})
                self.assertEqual((t["procedure"], t["test_name"]), ("welch_t", "Welch's t-test"))
                for key, value in case["welch_t_test"].items():
                    self.assertAlmostEqual(float(t["high_precision_result"][key]), value, delta=1e-12 * max(1.0, abs(value)), msg=key)
                f = self._post("/api/v1/stats/anova/", {"anova_type": "welch_anova", "groups": [case["sample1"], case["sample2"]]})
                self.assertEqual((f["procedure"], f["test_name"]), ("welch_anova", "Welch's ANOVA"))
                for key, value in case["welch_anova"].items():
                    self.assertAlmostEqual(float(f["high_precision_result"][key]), value, delta=1e-12 * max(1.0, abs(value)), msg=key)
        # the first case is the pair of samples that the page opens with
        page = read(ADVANCED)
        for sample, state in ((saved["cases"][0]["sample1"], "data1, setData1"), (saved["cases"][0]["sample2"], "data2, setData2")):
            self.assertIn(f"const [{state}] = useState('{', '.join(str(value) for value in sample)}');", page)

    def test_the_saved_answers_of_the_hub_are_the_routes_answers(self):
        saved = json.loads(read(OF_THE_HUB))
        groups = list(saved["groups"].values())
        self.assertEqual(len(groups), 3)
        for kind in ("welch_anova", "one_way_anova"):
            with self.subTest(test=kind):
                options = {"check_assumptions": True, "calculate_effect_sizes": True}
                answer = self._post("/api/v1/stats/anova/", {"anova_type": kind, "groups": groups, "options": options})
                self.assertEqual((answer["procedure"], answer["test_name"]), (kind, label(kind)))
                # number by number: the last digits of a result that is written out in full differ between two processors
                self.assertEqual(differences({key: answer[key] for key in ("procedure", "test_name", "anova_type", "high_precision_result")},
                                             saved[kind]), [])
        self.assertIn("table_note", saved["welch_anova"]["high_precision_result"])
        self.assertNotIn("table_note", saved["one_way_anova"]["high_precision_result"])
        self.assertNotEqual(saved["welch_anova"]["high_precision_result"]["f_statistic"],
                            saved["one_way_anova"]["high_precision_result"]["f_statistic"])
