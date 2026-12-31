"""학기가 바뀔 때 (F3-R19, 전역 결정 G8) — 지금 학기는 C1 terms, 과목은 e클래스가 말한 그 과목의 학기로."""
from datetime import datetime

import pytest
from conftest import ECLASS, F1_ROWS, OS_MEETINGS, SE_MEETINGS, make_f1

from attendance import academic_calendar as AC
from attendance import service
from attendance.academic_calendar import terms

WINTER = {"id": "90001", "name": "기초수학[1] (MAT1001)", "short": "기초수학", "code": "MAT1001", "section": "1", "color": "#3d6b8c",
          "semester": "2026-W"}
FALL = [{**c, "semester": "2026-2"} for c in ECLASS]
DEC22 = datetime(2026, 12, 22, 9, 0)            # 종강(12/21) 다음 날 — e클래스는 아직 2학기 목록
DEC26 = datetime(2026, 12, 26, 9, 0)
JAN5 = datetime(2027, 1, 5, 18, 0)


@pytest.fixture()
def winter(db):
    make_f1([*F1_ROWS, ("동계 계절학기", "etc", "2026-12-28", "2027-01-22"), ("동계 계절학기 성적제출 마감", "etc", "2027-01-26", None)])
    terms.reset_cache()
    yield db
    terms.reset_cache()


def with_timetable(con, now=datetime(2026, 10, 20, 12, 0)):
    service.sync_courses(con, "2026-2", FALL)
    service.save_timetable(con, {"courses": [{"courseId": ECLASS[0]["id"], "meetings": OS_MEETINGS},
                                             {"courseId": ECLASS[1]["id"], "meetings": SE_MEETINGS}]}, semester="2026-2", now=now)


def test_calendar_has_the_seasonal_period(winter):
    cal = AC.load()
    assert cal["semesters"]["2026-W"] == {"start": "2026-12-28", "end": "2027-01-22"}
    sem = service.resolve_semester(winter, cal, "2026-W")
    assert (sem["label"], sem["start"], sem["end"], sem["warnings"]) == ("2026학년도 겨울 계절학기", "2026-12-28", "2027-01-22", [])
    assert [h["date"] for h in sem["holidays"]] == ["2027-01-01"]           # 신정은 양력 고정 공휴일로 빠진다


def test_day_after_the_term_closes(winter):
    with_timetable(winter)
    o = service.overview(winter, eclass=FALL, now=datetime(2026, 12, 21, 20, 0))
    assert o["current"] == "2026-2"                                          # 종강 날까지는 2학기
    o = service.overview(winter, eclass=FALL, now=DEC22)
    assert o["current"] == "2026-W" and o["courses"] == [] and o["semester"]["label"] == "2026학년도 겨울 계절학기"
    assert [(s["id"], s["name"], s["count"], s["current"]) for s in o["semesters"]] == [
        ("2026-W", "겨울 계절학기", 0, True), ("2026-2", "2학기", 2, False)]
    past = service.overview(winter, "2026-2", eclass=FALL, now=DEC22)
    assert len(past["courses"]) == 2 and past["courses"][0]["summary"]["totalCount"] > 20   # 지난 학기 기록은 그대로


def test_flip_adds_the_winter_course_to_its_own_semester(winter):
    with_timetable(winter)
    o = service.overview(winter, eclass=[WINTER], now=DEC26)
    assert [c["id"] for c in o["courses"]] == ["90001"] and o["totals"]["courses"] == 1
    assert service.course_counts(winter) == {"2026-2": 2, "2026-W": 1}


def test_course_stored_in_the_wrong_semester_moves_with_its_records(winter):
    """예전 판은 겨울학기 과목을 2학기에 넣었다 — 시간표·출결까지 겨울학기로 옮긴다."""
    with_timetable(winter)
    service.sync_courses(winter, "2026-2", [{k: v for k, v in WINTER.items() if k != "semester"}])
    winter.execute("INSERT INTO meetings(semester, course_id, valid_from, data, filled_by, updated_at) VALUES "
                   "('2026-2', '90001', '', '[{\"weekday\": 0, \"periods\": [1, 2]}]', 'user', 'x')")
    winter.execute("INSERT INTO marks(id, semester, course_id, date, attendance, updated_at) VALUES "
                   "('cl:90001:2027-01-04', '2026-2', '90001', '2027-01-04', 'late', 'x')")
    o = service.overview(winter, eclass=[WINTER], now=JAN5)
    assert service.course_counts(winter) == {"2026-2": 2, "2026-W": 1}
    (c,) = o["courses"]
    assert [(s["date"], s["attendance"]) for s in c["sessions"]] == [
        ("2026-12-28", None), ("2027-01-04", "late"), ("2027-01-11", None), ("2027-01-18", None)]


def test_default_present_also_fills_the_last_week_of_the_term_that_just_ended(winter):
    with_timetable(winter)
    service.set_default_present(winter, True, now=datetime(2026, 12, 14, 9, 0))
    before = service.default_present_state(winter, "2026-2")["filledCount"]
    r = service.on_launch(winter, DEC22)                                     # 종강 다음 날 앱을 켰다
    assert r["semester"] == "2026-W" and r["run"]["filled"] > 0
    after = service.default_present_state(winter, "2026-2")["filledCount"]
    assert after == before + r["run"]["filled"]
    assert service.overview(winter, "2026-2", now=DEC22)["totals"]["unchecked"] == 0
    # 보고 있는 학기의 기본값 출석만 되돌린다
    out = service.set_default_present(winter, False, revert=True, semester="2026-2", now=DEC22)
    assert out["reverted"] == after and out["defaultPresent"]["filledCount"] == 0
    # 끝난 지 14일이 넘은 학기는 더 건드리지 않는다 — e클래스가 지난 학기를 함께 모으는 날수와 같다
    assert service.overview(winter, "2026-2", now=DEC22)["active"] is True         # 화면이 '기본값 출석' 단추를 함께 보여 준다
    assert service.overview(winter, "2026-2", now=datetime(2027, 1, 5, 9, 0))["active"] is False
    assert service.active_semesters(winter, datetime(2027, 1, 4).date()) == ["2026-W", "2026-2"]
    assert service.active_semesters(winter, datetime(2027, 1, 5).date()) == ["2026-W"]


def test_makeup_after_the_term_still_shows_today(winter):
    with_timetable(winter)
    service.add_makeup(winter, {"courseId": ECLASS[0]["id"], "date": "2026-12-22", "periods": [1]}, semester="2026-2", now=DEC22)
    t = service.today(winter, DEC22)
    assert t["semester"] == "2026-W" and [c["name"] for c in t["classes"]] == ["운영체제"]


def test_no_alert_for_a_term_that_is_over(winter):
    """2026-12-31 — 지난 학기 화면에서 기록을 고치면 '한 번 더 빠지면 F' 알림이 왔다(화면은 '이번 학기만'이라고 말한다)."""
    with_timetable(winter)
    got = []
    ids = [s["id"] for s in service.course_view(winter, "2026-2", "74245", DEC26)["sessions"] if s["state"] == "scheduled"]
    for sid in ids[:9]:
        res = service.patch_session(winter, sid, {"attendance": "absent"}, now=DEC26, notify=got.append)
    assert res["course"]["summary"]["level"] == "over" and res["alerts"] == [] and got == []
    service.bulk_attendance(winter, [{"id": ids[9], "attendance": "absent"}], now=DEC26, notify=got.append)
    service.overview(winter, "2026-2", now=DEC26, notify=got.append)
    assert got == [] and service.alert_history(winter, "2026-2") == []


def test_status_has_the_semester_list(winter):
    with_timetable(winter)
    s = service.status_summary(winter, eclass=[WINTER], now=DEC26)
    assert (s["semester"], s["label"], s["courses"], s["semesterMissing"]) == ("2026-W", "2026학년도 겨울 계절학기", 1, False)
    assert [(x["id"], x["count"]) for x in s["semesters"]] == [("2026-W", 1), ("2026-2", 2)]


def test_api_rejects_an_unknown_semester(winter):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from attendance import api
    app = FastAPI()
    app.include_router(api.build_router(lambda: [], lambda: None))
    http = TestClient(app)
    ok = http.get("/api/attendance/summary?semester=2026-2")
    assert ok.status_code == 200 and ok.json()["semester"]["id"] == "2026-2"
    for bad in ("2026-9", "all", "zzz"):                # 출결은 한 학기씩만 본다
        assert http.get(f"/api/attendance/summary?semester={bad}").status_code == 422
        assert http.get(f"/api/attendance/sessions?semester={bad}").status_code == 422
    r = http.post("/api/attendance/courses", json={"name": "예시 과목", "semester": 2026})
    assert r.status_code == 422 and winter.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 0


@pytest.mark.parametrize("method, path, body", [
    ("POST", "/sessions/bulk", {"items": 1}), ("POST", "/sessions/bulk", {"items": ["x"]}),
    ("POST", "/sessions", {"courseId": "74245", "date": "2026-10-01", "periods": [1], "semester": {"a": 1}}),
    ("PATCH", "/courses/74245?semester=2026-2", {"adjust": 1}),
    ("PUT", "/timetable", {"semester": "2026-2", "courses": [None]}),
    ("PUT", "/semester", {"semester": "2026-2", "holidays": 1}),
    ("PUT", "/periods", {"mwf": "x"}), ("PUT", "/periods", {"mwf": {"x": ["09:00", "10:00"]}}),
    ("PUT", "/default-present", {"enabled": True, "semester": 1}),
])
def test_api_says_so_when_the_values_have_a_wrong_shape(winter, method, path, body):
    """2026-12-31 — 엉뚱한 모양의 값이 오면 계산 도중 500 으로 멈췄다."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from attendance import api
    with_timetable(winter)
    winter.commit()
    app = FastAPI()
    app.include_router(api.build_router(lambda: [], lambda: None))
    r = TestClient(app, raise_server_exceptions=False).request(method, f"/api/attendance{path}", json=body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
