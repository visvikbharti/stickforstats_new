"""What the comparison of an answer with a saved answer lets pass, and what it does not.

It lets pass a number that differs in the last digits of a float, as it does between two processors, whether the
number is a float or is written out as a text. Everything else is a difference: a number that differs in one of its
first eight digits, a key,
a sentence, a truth value, the length of a list, a number in the place of a text.
"""
from django.test import SimpleTestCase

from tests.saved_answers import RELATIVE, differences

SAVED = {
    "test_name": "Welch's ANOVA",
    "significant": True,
    "note": None,
    "groups": 3,
    "high_precision_result": {
        "f_statistic": "12.84593021176470588235294117647058823529411708506",
        "p_value": 0.0005134929130307265,
        "means": [4.1, 5.3, 7.25],
        "p_value_method": "Greenhouse-Geisser corrected",
    },
}


def with_(path, value):
    """A copy of the saved answer with one value replaced."""
    import copy

    answer = copy.deepcopy(SAVED)
    place = answer
    for key in path[:-1]:
        place = place[key]
    place[path[-1]] = value
    return answer


class ASavedAnswerIsComparedNumberByNumberTest(SimpleTestCase):
    def test_the_same_answer_has_no_difference(self):
        self.assertEqual(differences(with_(("groups",), 3), SAVED), [])

    def test_the_last_digits_of_a_float_are_no_difference(self):
        self.assertEqual(RELATIVE, 1e-9)
        # the two forms in which a result differs between two processors: a float, and a number written out as a text
        for path, value in ((("high_precision_result", "p_value"), 0.0005134929130307268),
                            (("high_precision_result", "f_statistic"), "12.84593021176470588235294117647058823529411708505"),
                            (("high_precision_result", "means"), [4.1, 5.300000000000001, 7.25])):
            self.assertEqual(differences(with_(path, value), SAVED), [], path)

    def test_a_number_that_differs_in_its_eighth_digit_is_a_difference(self):
        for path, value in ((("high_precision_result", "p_value"), 0.00051349295),
                            (("high_precision_result", "f_statistic"), "12.8459303"),
                            (("high_precision_result", "means"), [4.1, 5.3000001, 7.25]),
                            (("groups",), 4)):
            found = differences(with_(path, value), SAVED)
            self.assertEqual(len(found), 1, path)
            self.assertTrue(found[0].startswith("the answer." + ".".join(path)), found)

    def test_every_other_change_is_a_difference(self):
        changed = {
            "a sentence": with_(("high_precision_result", "p_value_method"), "Huynh-Feldt corrected"),
            "a name": with_(("test_name",), "One-way ANOVA (equal variances)"),
            "a truth value": with_(("significant",), False),
            "a truth value in the place of nothing": with_(("note",), False),
            "a number in the place of a text": with_(("high_precision_result", "f_statistic"), 12.845930211764706),
            "a text in the place of a number": with_(("high_precision_result", "p_value"), "0.0005134929130307265"),
            "a one in the place of true": with_(("significant",), 1),
            "a longer list": with_(("high_precision_result", "means"), [4.1, 5.3, 7.25, 9.0]),
            "a list in the place of an object": with_(("high_precision_result",), [1, 2]),
            "a value that is no number": with_(("high_precision_result", "p_value"), float("nan")),
        }
        for name, answer in changed.items():
            self.assertEqual(len(differences(answer, SAVED)), 1, name)
        missing = with_(("groups",), 3)
        del missing["note"]
        self.assertEqual(differences(missing, SAVED), ["the answer: the keys are ['groups', 'high_precision_result', 'significant', "
                                                       "'test_name'], saved ['groups', 'high_precision_result', 'note', 'significant', "
                                                       "'test_name']"])
        more = with_(("groups",), 3)
        more["high_precision_result"]["another"] = 1
        self.assertEqual(len(differences(more, SAVED)), 1)

    def test_two_differences_are_two_sentences_each_with_its_place(self):
        answer = with_(("test_name",), "another")
        answer["high_precision_result"]["means"][2] = 7.3
        self.assertEqual(differences(answer, SAVED),
                         ["the answer.test_name: 'another', saved \"Welch's ANOVA\"",
                          "the answer.high_precision_result.means[2]: 7.3, saved 7.25"])
