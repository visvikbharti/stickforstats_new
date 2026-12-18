"""Comparing an answer of the server with an answer that was saved from it.

The answers that the tests of the client render were saved on one machine. Another processor, or another build of
the numerical libraries, computes the same numbers but for the last digits of a float, and a result that is written
out with many digits then differs in its last ones. A saved answer is therefore compared number by number, to nine
significant digits, and word for word everywhere else: its keys, its sentences, its truth values, the lengths of its
lists, and which of its values are numbers.
"""

RELATIVE = 1e-9


def _a_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def differences(given, saved, where="the answer"):
    """The places where `given` is not the saved answer, each as a sentence. An empty list: the two are the same."""
    if isinstance(saved, dict):
        if not isinstance(given, dict):
            return [f"{where}: {type(given).__name__} in the place of an object"]
        found = [] if sorted(given) == sorted(saved) else [f"{where}: the keys are {sorted(given)}, saved {sorted(saved)}"]
        return found + [each for key in saved if key in given for each in differences(given[key], saved[key], f"{where}.{key}")]
    if isinstance(saved, list):
        if not isinstance(given, list) or len(given) != len(saved):
            return [f"{where}: no list of the saved length {len(saved)}"]
        return [each for index, value in enumerate(saved) for each in differences(given[index], value, f"{where}[{index}]")]
    said = f"{where}: {given!r}, saved {saved!r}"
    if type(given) is not type(saved) and not (_a_number(given) and _a_number(saved)):
        return [said]
    if given == saved:
        return []
    if not (_a_number(saved) or isinstance(saved, str)):
        return [said]
    try:
        one, other = float(given), float(saved)
    except ValueError:
        return [said]                      # two sentences, or two words, that differ
    return [] if abs(one - other) <= RELATIVE * max(abs(one), abs(other)) else [said]
