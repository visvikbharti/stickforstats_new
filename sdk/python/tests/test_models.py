"""What the SDK reads from a Guardian report, and what it does not make up.

A report without a score, and a report whose checks could not be made, used to read as
``confidence = 1.0`` and ``passed = True``: the defaults of the model. The server names the two
fields ``confidence_score`` and ``assumptions_satisfied``, so the defaults were what every
caller saw.
"""

from stickforstats.models import GuardianReport, TTestResult


def test_a_report_that_holds_nothing_states_nothing():
    assert {"confidence", "passed", "status", "can_proceed"} <= set(GuardianReport.model_fields)
    report = GuardianReport.model_validate({})
    assert report.confidence is None
    assert report.passed is None
    assert report.status is None
    assert report.can_proceed is None
    assert report.violations == []


def test_a_check_that_was_not_made_is_not_a_pass():
    # what the server answers when an assumption of the test has no check: the test runs,
    # no score, nothing "satisfied"
    answer = {"t_statistic": 2.1, "p_value": 0.04,
              "guardian": {"status": "unverified", "can_proceed": True, "confidence_score": None,
                           "assumptions_satisfied": None, "violations": []}}
    report = TTestResult.model_validate(answer).guardian
    assert report.status == "unverified"
    assert report.can_proceed is True
    assert report.confidence is None
    assert report.passed is None


def test_the_servers_own_names_are_read():
    clear = GuardianReport.model_validate({"status": "clear", "can_proceed": True,
                                           "confidence_score": 1.0, "assumptions_satisfied": True})
    assert (clear.confidence, clear.passed, clear.status) == (1.0, True, "clear")
    stopped = GuardianReport.model_validate({"status": "blocked", "can_proceed": False,
                                             "confidence_score": None,
                                             "assumptions_satisfied": False})
    assert (stopped.confidence, stopped.passed, stopped.can_proceed) == (None, False, False)


def test_the_two_names_of_earlier_versions_are_still_read():
    report = GuardianReport.model_validate({"confidence": 0.8, "passed": False})
    assert (report.confidence, report.passed) == (0.8, False)
    assert GuardianReport(confidence=0.5, passed=True).confidence == 0.5
