"""Lesson 9 of /power-learn takes the p-value that was typed, and refuses what is no p-value.

The field "Observed p-value" replaced a typed 0, and an empty field, by 0.08 (`parseFloat(...) || 0.08`),
and moved a value outside (0.001, 0.999) to the nearer end: the power shown was the power for the
value it had put there. These tests hold the shape of the repair in the sources, the numbers of the
release notes, and its section. What the field holds after keys, and what the lesson shows, are
held by a test of the client:
frontend/src/components/power-analysis/education/lessons/__tests__/Lesson09.observedPValue.test.jsx.
"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from scipy.stats import norm

ROOT = Path(settings.BASE_DIR).parent
LESSONS = ROOT / "frontend" / "src" / "components" / "power-analysis" / "education" / "lessons"
NOTES = ROOT / "docs" / "RELEASE_NOTES_v1.3.0.md"
TITLE = "\n## The lesson on post hoc power takes the p-value that was typed\n"


def one_line(text):
    return " ".join(text.split())


def observed_power(p):
    """The lesson's formula: the power of a two-sided z test at 0.05 when the true effect is the observed one."""
    z, critical = abs(norm.ppf(p / 2)), norm.ppf(0.975)
    return norm.cdf(z - critical) + norm.cdf(-z - critical)


class TheLessonTakesTheTypedPValueTest(SimpleTestCase):
    def test_the_field_holds_its_text_and_nothing_is_put_in_the_place_of_what_was_typed(self):
        lesson = (LESSONS / "Lesson09_APrioriVsPostHoc.jsx").read_text(encoding="utf-8")
        self.assertIn("  const [pText, setPText] = useState('0.08');\n  const pValue = readPValue(pText);\n", lesson)
        self.assertIn("              value={pText}\n              onChange={(e) => setPText(e.target.value)}\n", lesson)
        for replaced in ("|| 0.08", "Math.max(0.001", "Math.min(0.999", "parseFloat(e.target.value)"):
            self.assertNotIn(replaced, lesson)
        self.assertIn("              helperText={pValue === null ? P_VALUE_REFUSED : ' '}\n", lesson)

    def test_what_a_p_value_is(self):
        lesson = (LESSONS / "observedPValue.js").read_text(encoding="utf-8")
        self.assertIn("export const P_VALUE_REFUSED = A_P_VALUE_IS;", lesson)
        self.assertIn("export const readPValue = typedPValue;", lesson)
        reader = (ROOT / "frontend" / "src" / "utils" / "typedNumber.js").read_text(encoding="utf-8")
        self.assertIn("export const A_P_VALUE_IS = 'A p-value is above 0 and at most 1.';", reader)
        self.assertIn("  return p !== null && p > 0 && p <= 1 ? p : null;", reader)
        self.assertIn(r"const A_NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;", reader)
        self.assertIn("  return Number.isFinite(value) ? value : null;", reader)
        self.assertNotIn("parseFloat", reader)

    def test_the_powers_that_the_lesson_and_its_test_show(self):
        shown = {0.08: "41.7%", 0.01: "73.1%", 0.05: "50.0%", 1.0: "5.0%", 0.999: "5.0%", 0.001: "90.8%"}
        for p, text in shown.items():
            self.assertEqual(f"{100 * observed_power(p):.1f}%", text, p)
        test = (LESSONS / "__tests__" / "Lesson09.observedPValue.test.jsx").read_text(encoding="utf-8")
        for text in ("41.7%", "73.1%", "50.0%", "5.0%"):
            self.assertIn(f"expect(power()).toBe('{text}');", test)

    def test_the_section_of_the_release_notes(self):
        notes = NOTES.read_text(encoding="utf-8")
        self.assertEqual(notes.count(TITLE), 1)
        section = one_line(notes.split(TITLE)[1].split("\n## ")[0])
        for sentence in ("A typed 0, and an empty field, became 0.08; a 2 became 0.999 and a -1 became 0.001.",
                         "41.7% for a typed 0.",
                         "The field holds what was typed now. A p-value is a number above 0 and at most 1.",
                         'For anything else the lesson shows no power, and says under the field: "A p-value is above 0 and at most 1."'):
            self.assertIn(sentence, section)
