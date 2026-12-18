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


def test_an_answer_that_holds_both_pairs_is_read_from_the_servers_own_names():
    # A server may send ``confidence`` and ``passed`` beside its own two names, for a client that
    # reads only those two. This client reads the server's own names where both are there.
    not_made = GuardianReport.model_validate({"confidence_score": None, "confidence": 1.0,
                                              "assumptions_satisfied": None, "passed": False})
    assert not_made.confidence is None
    assert not_made.passed is None
    a_finding = GuardianReport.model_validate({"confidence_score": 0.6, "confidence": 1.0,
                                               "assumptions_satisfied": False, "passed": True})
    assert (a_finding.confidence, a_finding.passed) == (0.6, False)
    nested = TTestResult.model_validate({"guardian": {"confidence_score": None, "confidence": 1.0,
                                                      "assumptions_satisfied": None,
                                                      "passed": True}}).guardian
    assert (nested.confidence, nested.passed) == (None, None)
    # the two other names are not kept beside the fields: what is printed of the summary is
    # what its fields hold
    for report in (not_made, a_finding, nested):
        printed = report.model_dump()
        assert (printed["confidence"], printed["passed"]) == (report.confidence, report.passed)
        assert not {"confidence", "passed"} & set(report.model_extra)


def test_an_analysis_that_was_not_assessed_has_no_verdict():
    # What a server of version 1.3.0 answers for an analysis outside Guardian's registry.
    marker = {"assessed": False, "status": "not assessed by Guardian", "analysis": "mcnemar_test",
              "message": "Guardian did not assess this analysis.", "passed": False}
    report = GuardianReport.model_validate(marker)
    assert (report.passed, report.confidence) == (None, None)
    assert report.status == "not assessed by Guardian"
    assert report.model_dump()["passed"] is None
    assert report.model_extra["assessed"] is False
    # an answer of an older server that holds one of the two names alone is read from it
    older = GuardianReport.model_validate({"passed": True, "confidence": 0.9})
    assert (older.passed, older.confidence) == (True, 0.9)


def test_the_two_names_of_earlier_versions_are_still_read():
    report = GuardianReport.model_validate({"confidence": 0.8, "passed": False})
    assert (report.confidence, report.passed) == (0.8, False)
    assert GuardianReport(confidence=0.5, passed=True).confidence == 0.5
