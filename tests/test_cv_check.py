"""T0030: evidence must be in the CV, and no must-have is lost. No model call."""

from brain.cv_check import Finding, RawCheck, must_haves, verify

CV = "Infodesk, office assistant.\nSQL:  beginner course. No pipelines in production."


def found(*rows):
    return verify(RawCheck(findings=[Finding(need=n, status=s, evidence=e) for n, s, e in rows]),
                  ["Python", "SQL"], CV)


def test_must_haves_come_from_the_role():
    assert must_haves("R1") == ["Python", "SQL", "pipelines in production"]


def test_evidence_is_kept_only_if_the_cv_contains_it():
    py, sql = found(("Python", "met", "five years of Python"),
                    ("SQL", "unclear", "“SQL: beginner course”"))
    assert (py.status, py.evidence) == ("unclear", "")
    assert (sql.status, sql.evidence) == ("unclear", "SQL: beginner course")


def test_a_forgotten_need_is_unclear_and_an_invented_one_is_dropped():
    out = found(("SQL", "missing", ""), ("Charisma", "met", "SQL"))
    assert [(f.need, f.status) for f in out] == [("Python", "unclear"), ("SQL", "missing")]
