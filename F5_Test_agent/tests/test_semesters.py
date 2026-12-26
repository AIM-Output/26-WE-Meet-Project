"""학기 규칙 (F5-R08a · 전역 결정 G8) — 시험은 그 과목의 학기에 딸리고, 화면은 지금 학기를 먼저 보여 준다."""
from datetime import date

import pytest

from conftest import F1_ITEMS, make_eclass, make_f1, weekly_sessions
from exams import classes, defaults, service, store

# 예시 과목 — 2학기 둘 · 겨울 계절학기 하나 · 다음 1학기 하나
FALL_A, FALL_B, WINTER, SPRING = "101", "102", "201", "301"
COURSES = [
    {"id": FALL_A, "name": "운영체제[2] (CIS2001)", "short": "운영체제", "color": "#111111", "semester": "2026-2"},
    {"id": FALL_B, "name": "공학설계[1] (CIS3030)", "short": "공학설계", "color": "#222222", "semester": "2026-2"},
    {"id": WINTER, "name": "기초글쓰기[3] (GED1001)", "short": "기초글쓰기", "color": "#333333", "semester": "2026-W"},
    {"id": SPRING, "name": "데이터베이스[1] (CIS4001)", "short": "데이터베이스", "color": "#444444", "semester": "2027-1"},
]
CALENDAR = [*F1_ITEMS, ("동계 계절학기", "2026-12-28", "2027-01-22"),
            ("제1학기 개강", "2027-03-02", None), ("제1학기 종강", "2027-06-21", None),
            ("제1학기 중간 수업평가", "2027-04-12", "2027-04-23"), ("제1학기 중간고사", "2027-04-19", "2027-04-23"),
            ("제1학기 최종 수업평가", "2027-06-15", "2027-06-30"), ("제1학기 기말고사", "2027-06-15", "2027-06-21")]
SESSIONS = {
    "2026-2": {FALL_A: weekly_sessions({0, 2}, "2026-09-01", "2026-12-21", {0: ("13:00", "14:50"), 2: ("13:00", "13:50")})},
    "2026-W": {WINTER: weekly_sessions({0, 1, 2, 3, 4}, "2026-12-28", "2027-01-22", {i: ("09:00", "11:50") for i in range(5)})},
    "2027-1": {SPRING: weekly_sessions({1, 3}, "2027-03-02", "2027-06-21", {1: ("10:30", "11:45"), 3: ("10:30", "11:45")})},
}
OCT1, DEC26, JAN5, MAR10 = date(2026, 10, 1), date(2026, 12, 26), date(2027, 1, 5), date(2027, 3, 10)


def courses(*ids):
    rows = [c for c in COURSES if not ids or c["id"] in ids]
    return lambda: rows


@pytest.fixture()
def year(db, monkeypatch):
    make_f1(CALENDAR)
    monkeypatch.setattr(classes, "sessions", lambda sid: SESSIONS.get(sid, {}))
    monkeypatch.setattr(classes, "stamp", lambda: ("fake",))
    return db


def add(con, course, when, etype="etc", today=OCT1):
    return service.add_exam(con, {"courseId": course, "type": etype, "date": when}, courses(), today=today)


def test_exam_belongs_to_its_courses_semester(year):
    add(year, FALL_A, "2026-12-29", "final")                      # 종강 뒤에 잡힌 2학기 추가 시험
    o = service.overview(year, courses(), None, DEC26, with_scope=False)
    assert o["semester"]["id"] == "2026-W" and o["semester"]["current"]
    e, = o["exams"]                                               # 아직 안 봤다 → 계절학기 화면에도 보인다
    assert (e["semester"], e["semesterName"], e["carry"]) == ("2026-2", "2학기", True)
    # 보고 나면 2학기를 골랐을 때만 보인다
    after = service.overview(year, courses(), None, JAN5, with_scope=False)
    assert after["exams"] == [] and after["past"] == [] and after["counts"]["total"] == 0
    past = service.overview(year, courses(), "2026-2", JAN5, with_scope=False)
    assert [x["date"] for x in past["past"]] == ["2026-12-29"] and not past["past"][0]["carry"]


def test_default_view_moves_on_after_the_semester_ends(year):
    add(year, FALL_A, "2026-10-21", "midterm")
    during = service.overview(year, courses(FALL_A, FALL_B), None, date(2026, 11, 2), with_scope=False)
    assert [e["date"] for e in during["past"]] == ["2026-10-21"]           # 학기 중에는 지난 시험도 보인다
    o = service.overview(year, courses(FALL_A, FALL_B, WINTER), None, DEC26, with_scope=False)
    assert o["exams"] == [] and o["past"] == [] and o["review"] == []
    assert [(s["id"], s["current"]) for s in o["semesters"]] == [("2026-W", True), ("2026-2", False)]
    # 2학기 = 직접 넣은 중간고사 1 + 11월에 임의로 잡힌 것(공학설계 기말 · 운영체제 기말)
    assert o["semesters"][0]["count"] == 0 and o["semesters"][1]["count"] == 3
    st = service.status_summary(year, courses(FALL_A, FALL_B, WINTER), DEC26)
    assert (st["semester"], st["exams"], st["upcoming"], st["review"]) == ("2026-W", 0, 0, 0)


def test_all_and_bad_semester(year):
    add(year, FALL_A, "2026-10-21", "midterm")
    add(year, WINTER, "2027-01-20", "quiz")
    o = service.overview(year, courses(), "all", JAN5, with_scope=False)
    assert (o["semester"]["id"], o["counts"]["total"]) == ("all", 2)
    with pytest.raises(service.Invalid):
        service.overview(year, courses(), "2026-3", JAN5)


def test_seasonal_courses_get_no_automatic_exams(year):
    out = defaults.ensure(year, JAN5, courses(FALL_A, WINTER))
    assert out["created"] == [] and out["semester"] == "2026-W"
    assert any("계절학기" in h for h in out["hints"])
    # 다시 불러도(도장으로 건너뛰어도) 까닭은 남는다
    assert defaults.ensure(year, JAN5, courses(FALL_A, WINTER))["hints"] == out["hints"]
    assert store.exam_rows(year) == []


def test_no_seasonal_hint_without_seasonal_courses(year):
    assert defaults.ensure(year, JAN5, courses(FALL_A, FALL_B))["hints"] == []


def test_next_semester_uses_its_own_period_and_leaves_past_exams(year):
    defaults.ensure(year, OCT1, courses(FALL_A, FALL_B))
    before = {r["id"]: r["date"] for r in store.exam_rows(year)}
    assert len(before) == 2                                       # 2학기 두 과목의 중간고사
    out = defaults.ensure(year, MAR10, courses(FALL_A, FALL_B, SPRING))
    assert [(x["course"], x["type"], x["date"]) for x in out["created"]] == [("데이터베이스", "midterm", "2027-04-20")]
    rows = {r["id"]: r["date"] for r in store.exam_rows(year)}
    assert all(rows[k] == v for k, v in before.items())           # 지난 학기 기록은 그대로


def test_automatic_exams_of_dropped_or_seasonal_courses_are_cleared(year):
    defaults.ensure(year, OCT1, courses(FALL_A, FALL_B))
    dropped = [{**c, "dropped": c["id"] == FALL_B} for c in COURSES if c["id"] in (FALL_A, FALL_B)]
    out = defaults.ensure(year, date(2026, 10, 5), lambda: dropped)
    assert [x["course"] for x in out["removed"]] == ["공학설계"]
    assert {r["course_id"] for r in store.exam_rows(year)} == {FALL_A}


def test_dropped_course_keeps_a_registered_plan(year):
    defaults.ensure(year, OCT1, courses(FALL_B))
    eid = service.exam_id(FALL_B, "midterm", "")
    service.create_plan(year, eid, {"unit": "pages", "totalPages": 30}, OCT1, courses(FALL_B))
    dropped = [{**c, "dropped": True} for c in COURSES if c["id"] == FALL_B]
    assert defaults.ensure(year, date(2026, 10, 5), lambda: dropped)["removed"] == []


def test_settings_list_only_this_semesters_courses(year):
    names = lambda o: [c["course"] for c in o["courseSettings"]]                    # noqa: E731
    assert names(service.overview(year, courses(), None, OCT1, with_scope=False)) == ["운영체제", "공학설계"]
    assert names(service.overview(year, courses(), None, JAN5, with_scope=False)) == ["기초글쓰기"]
    assert names(service.overview(year, courses(), "2026-2", JAN5, with_scope=False)) == ["기초글쓰기"]


def test_notice_hints_only_for_this_semesters_courses(year):
    make_eclass([(FALL_A, "2026-12-20 10:00", "기말고사 안내", "기말고사 일정은 추후 공지합니다."),
                 (WINTER, "2026-12-28 10:00", "기말고사 안내", "기말고사 일정은 추후 공지합니다.")])
    out = service.sync_notices(year, date(2026, 12, 29), None, courses())
    assert [h["course"] for h in out["hints"]] == ["기초글쓰기"]


def test_seasonal_final_has_no_midterm_week(year):
    e = add(year, WINTER, "2027-01-20", "final", today=JAN5)
    assert service.midterm_boundary(year, store.exam(year, e["id"])) is None


def test_missing_time_after_the_semester_uses_that_semesters_classes(year):
    add(year, FALL_A, "2026-12-30", "etc", today=DEC26)           # 수요일 — 2학기 수요일 수업 시간
    defaults.ensure(year, DEC26, courses(), force=True)
    r, = store.exam_rows(year)
    assert (r["time"], r["end_time"]) == ("13:00", "13:50")


def test_unknown_course_falls_back_to_the_date(year):
    assert service.semester_of(date(2026, 10, 21)) == "2026-2"
    assert service.semester_of(date(2026, 12, 23)) == "2026-2"     # 종강과 계절학기 사이 — 끝난 학기의 시험
    assert service.semester_of(date(2027, 1, 5)) == "2026-W"
