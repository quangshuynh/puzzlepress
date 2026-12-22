"""The quality report: what each outcome says and how the whole is judged."""

from puzzlepress.qa.model import Area, Check, Finding, Outcome, Problem, Severity


def check(*problems, outcome=None, summary="All is well."):
    return Check.of("id", Area.FILE, "Title", Finding(summary, problems, outcome))


ERROR = Problem("Broken.", "Mend it.")
WARNING = Problem("Odd.", "Look at it.", Severity.WARNING)


def test_a_check_is_as_bad_as_its_worst_problem():
    assert check().outcome is Outcome.PASSED
    assert check(WARNING).outcome is Outcome.WARNING
    assert check(WARNING, ERROR).outcome is Outcome.FAILED


def test_a_check_with_problems_never_says_that_all_is_well():
    assert check().summary == "All is well."
    assert check(WARNING).summary == "1 warning."
    assert check(WARNING, ERROR, ERROR).summary == "2 errors and 1 warning."


def test_a_check_that_judged_nothing_never_passes():
    finding = Finding.not_evaluated("No page could be read.")
    judged = Check.of("id", Area.FILE, "Title", finding)
    assert judged.outcome is Outcome.NOT_EVALUATED
    assert judged.summary == "No page could be read."
