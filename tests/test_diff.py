from benchlint.diff import diff_reports
from benchlint.findings import Basis, Finding, Report, Severity


def f(check, task):
    return Finding(check, task, Severity.ERROR, Basis.PROVEN, "m")


def test_diff_matches_by_check_and_task():
    old = Report("b", "d", "v1", 3, [f("a", "1"), f("a", "2")])
    new = Report("b", "d", "v2", 3, [f("a", "2"), f("b", "3")])
    d = diff_reports(old, new)
    assert [x.key for x in d.fixed] == [("a", "1")]
    assert [x.key for x in d.introduced] == [("b", "3")]
    assert [x.key for x in d.unchanged] == [("a", "2")]
