"""빈 화면의 이유 (전역 결정 G8) — 왜 없는지 까닭마다 다르게 말한다."""
from datetime import date

from calendar_core import empty, terms


def test_reasons_differ_by_cause(f1):
    winter = terms.at(date(2026, 12, 26))
    assert empty.no_courses(winter, connected=False)["code"] == "not_connected"
    leave = empty.no_courses(winter, enrollment="휴학", eclass_semester="2026-W")
    assert leave["code"] == "leave" and "휴학" in leave["title"] and leave["short"] == "휴학 중" and leave["action"] == "profile"
    assert empty.no_courses(winter, enrollment="수료")["code"] == "completed"
    none = empty.no_courses(winter, enrollment="재학", eclass_semester="2026-W")
    assert none["code"] == "seasonal_none" and "겨울 계절학기에 듣는 과목이 없습니다" in none["title"]
    assert "개강일은 아직 학사일정에 없습니다" in none["text"]


def test_eclass_not_switched_yet(f1):
    winter = terms.at(date(2026, 12, 22))
    r = empty.no_courses(winter, enrollment="재학", eclass_semester="2026-2", checked_at="2026-12-20T10:00:00")
    assert r["code"] == "pending" and r["action"] == "sync"
    assert "마지막 동기화(12월 20일)" in r["text"] and "12월 28일에 시작" in r["text"]


def test_before_open_and_in_session(f1):
    assert empty.no_courses(terms.at(date(2026, 8, 10)), eclass_semester="2026-2")["code"] == "before_open"
    r = empty.no_courses(terms.at(date(2026, 9, 10)), eclass_semester="2026-2")
    assert r["code"] == "no_courses" and "수강신청" in r["text"]


def test_watching(f1):
    assert empty.watching(terms.at(date(2026, 12, 26)), 1) == "겨울 계절학기 과목 1개를 보고 있습니다. 수업은 12월 28일에 시작합니다."
    assert empty.watching(terms.at(date(2026, 10, 1)), 6) == "2학기 과목 6개를 보고 있습니다."
    # e클래스가 우리 달력보다 먼저 다음 학기로 넘어갔다 — 이번 학기 과목이라고 말하지 않는다
    assert empty.watching(terms.at(date(2027, 1, 20)), 5, "2027-1") == "e클래스가 먼저 1학기 과목 5개를 보여 주고 있습니다."
