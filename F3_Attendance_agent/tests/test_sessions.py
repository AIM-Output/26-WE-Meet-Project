"""학사일정 읽기(F1) · 회차 만들기 — 날 단위 회차 · 자동 휴강(학사일정·공지) · 학교 지정 보강일 · 시간표 판 · 기록 덧씌우기."""
from datetime import date

from attendance import academic_calendar as AC, calc, sessions as S
from conftest import F1_ROWS, OS_MEETINGS, SE_MEETINGS, make_f1

START, END = date(2026, 9, 1), date(2026, 12, 21)


def cal():
    return AC.load()


def test_load_reads_semester_holidays_makeups(f1):
    c = cal()
    assert c["available"]
    assert c["semesters"]["2026-2"] == {"start": "2026-09-01", "end": "2026-12-21"}
    assert c["holidays"]["2026-09-24"] == "추석연휴" and c["holidays"]["2026-09-25"] == "추석연휴"
    assert c["holidays"]["2026-10-05"] == "개천절 대체휴일"
    assert {m["date"]: m["original"] for m in c["makeups"]} == {
        "2026-12-09": "2026-10-05", "2026-12-10": "2026-09-24", "2026-12-11": "2026-09-25", "2026-12-14": "2026-10-09"}
    assert "2026-12-08" not in {m["date"] for m in c["makeups"]}          # 자체 보강일은 자동으로 넣지 않는다


def test_removed_rows_are_ignored_and_missing_db():
    make_f1(removed=("한글날 (휴업)",))
    assert "2026-10-09" not in cal()["holidays"]
    from attendance import config as C
    C.F1_DB.unlink()
    assert cal() == {"available": False, "semesters": {}, "holidays": {}, "makeups": []}


def test_second_semester_closing_in_january():
    make_f1([("제2학기 개강", "vacation", "2027-09-01", None), ("제2학기 종강", "vacation", "2028-01-05", None)])
    assert cal()["semesters"]["2027-2"] == {"start": "2027-09-01", "end": "2028-01-05"}
    make_f1(F1_ROWS)


def test_fixed_holidays_and_semester_guess():
    assert AC.fixed_holidays(START, END) == {"2026-10-03": "개천절", "2026-10-09": "한글날"}
    assert AC.semester_of(date(2026, 10, 1)) == "2026-2"
    assert AC.semester_of(date(2027, 1, 20)) == "2026-W"         # 겨울 계절학기 — 앞의 해는 학년도 (전역 결정 G8)
    assert AC.semester_of(date(2026, 4, 1)) == "2026-1"


def _build(versions, marks=None, user_makeups=(), notice=None):
    c = cal()
    return S.build("74245", versions, START, END, holidays=c["holidays"], school_makeups=c["makeups"],
                   user_makeups=list(user_makeups), marks=marks or {}, notice_cancels=notice)


def test_one_session_per_day_and_auto_cancel_from_academic(f1):
    ss, orphans = _build([{"validFrom": "", "meetings": OS_MEETINGS}])
    regular = [s for s in ss if s["kind"] == "regular"]
    assert len(regular) == 32                                   # 월 16 + 수 16 (9/1 화 개강 ~ 12/21 월 종강)
    hol = [s for s in regular if s["state"] == "canceled"]
    assert [(s["date"], s["cancelSource"], s["autoCancel"]["reason"]) for s in hol] == [
        ("2026-10-05", "academic", "개천절 대체휴일"), ("2026-12-09", "academic", "10월 5일(월) 수업을 보강하는 날"),
        ("2026-12-14", "academic", "10월 9일(금) 수업을 보강하는 날")]
    mk = [s for s in ss if s["kind"] == "makeup"]
    assert len(mk) == 1 and mk[0]["date"] == "2026-12-09" and mk[0]["periods"] == [5, 6]
    assert mk[0]["origin"] == "school" and mk[0]["makeupFor"] == "2026-10-05" and mk[0]["id"] == "cl:74245:2026-12-09:mk"
    assert ss[0]["id"] == "cl:74245:2026-09-02" and (ss[0]["start"], ss[0]["end"]) == ("13:00", "13:50") and orphans == []


def test_two_blocks_same_day_are_one_session(f1):
    ss, _ = _build([{"validFrom": "", "meetings": [{"weekday": 0, "periods": [1]}, {"weekday": 0, "periods": [3]}]}])
    first = ss[0]
    assert first["date"] == "2026-09-07" and first["periods"] == [1, 3] and (first["start"], first["end"]) == ("09:00", "11:50")
    assert len([s for s in ss if s["date"] == "2026-09-07"]) == 1


def test_tuesday_thursday_times_and_makeup(f1):
    ss, _ = S.build("74261", [{"validFrom": "", "meetings": SE_MEETINGS}], START, END, holidays=cal()["holidays"],
                    school_makeups=cal()["makeups"], user_makeups=[], marks={})
    thu = [s for s in ss if s["date"] == "2026-09-24"][0]
    assert thu["state"] == "canceled" and (thu["start"], thu["end"]) == ("15:00", "16:15")
    assert [(s["date"], s["makeupFor"]) for s in ss if s["kind"] == "makeup"] == [("2026-12-10", "2026-09-24")]


def test_notice_cancel_only_on_class_days(f1):
    notice = {"2026-09-16": {"reason": "오늘 수업 휴강(9/16)", "url": "u", "posted": "2026-09-16"},
              "2026-09-17": {"reason": "목요일 휴강", "url": "u2", "posted": "2026-09-14"}}   # 목요일은 운영체제 수업 없음
    ss, _ = _build([{"validFrom": "", "meetings": OS_MEETINGS}], notice=notice)
    by = {s["date"]: s for s in ss}
    assert by["2026-09-16"]["state"] == "canceled" and by["2026-09-16"]["cancelSource"] == "eclass"
    assert by["2026-09-16"]["autoCancel"]["url"] == "u" and "2026-09-17" not in by
    assert not [s for s in ss if s["kind"] == "makeup" and s["makeupFor"] == "2026-09-16"]   # 공지 휴강엔 학교 보강 없음


def test_restored_auto_cancel_and_no_school_makeup(f1):
    marks = {"cl:74245:2026-10-05": {"state": "scheduled", "attendance": "present", "memo": None}}
    ss, _ = _build([{"validFrom": "", "meetings": OS_MEETINGS}], marks)
    s = [x for x in ss if x["date"] == "2026-10-05"][0]
    assert s["state"] == "scheduled" and s["attendance"] == "present" and s["cancelSource"] is None
    assert s["autoCancel"]["source"] == "academic"               # 근거는 남는다 (되돌렸다는 표시용)
    assert not [x for x in ss if x["kind"] == "makeup"]


def test_marks_cancel_and_orphans(f1):
    marks = {
        "cl:74245:2026-09-07": {"state": "canceled", "attendance": "absent", "memo": None},
        "cl:74245:2026-09-09": {"state": None, "attendance": "late", "memo": "버스"},
        "cl:74245:2026-09-08": {"state": None, "attendance": "absent", "memo": None},    # 화요일 — 맞는 회차 없음
    }
    ss, orphans = _build([{"validFrom": "", "meetings": OS_MEETINGS}], marks)
    by = {s["id"]: s for s in ss}
    c = by["cl:74245:2026-09-07"]
    assert c["state"] == "canceled" and c["cancelSource"] == "user" and c["attendance"] is None and c["recorded"] == "absent"
    assert by["cl:74245:2026-09-09"]["attendance"] == "late" and by["cl:74245:2026-09-09"]["memo"] == "버스"
    assert [o["id"] for o in orphans] == ["cl:74245:2026-09-08"]


def _thursday(marks=None, notice=None):
    """목요일 한 번 하는 과목 — 9/24(목) 추석연휴의 학교 보강일이 같은 요일인 12/10(목)이다."""
    c = cal()
    return S.build("t", [{"validFrom": "", "meetings": [{"weekday": 3, "periods": [5], "room": "공7-101"}]}], START, END,
                   holidays=c["holidays"], school_makeups=c["makeups"], user_makeups=[], marks=marks or {}, notice_cancels=notice)


def test_same_weekday_makeup_day_is_one_class(f1):
    """2026-12-31 — 그날의 목요일 수업이 곧 보강이다. 정규 회차와 보강 회차를 따로 세어 15주 과목이 16회가 됐다."""
    ss, orphans = _thursday()
    assert calc.summarize(ss)["totalCount"] == 15 and orphans == []
    day = [s for s in ss if s["date"] == "2026-12-10"]
    assert [(s["kind"], s["makeupFor"], s["start"], s["end"], s["room"]) for s in day] == \
        [("makeup", "2026-09-24", "15:00", "16:15", "공7-101")]
    # 금요일 과목: 9/25 → 12/11(금)은 합치고, 10/9 → 12/14(월)은 그날 수업이 없으니 그대로 보강 한 번
    c = cal()
    ss, _ = S.build("t", [{"validFrom": "", "meetings": [{"weekday": 4, "periods": [1]}]}], START, END, holidays=c["holidays"],
                    school_makeups=c["makeups"], user_makeups=[], marks={})
    assert calc.summarize(ss)["totalCount"] == 15
    assert [s["date"] for s in ss if s["date"] > "2026-12-04"] == ["2026-12-11", "2026-12-14", "2026-12-18"]


def test_same_weekday_makeup_keeps_what_was_marked(f1):
    """예전에 두 회차에 따로 적어 둔 기록 — 어느 쪽에 적었든 남고, 내가 적은 것이 기본값 출석보다 먼저다."""
    def one(regular=None, makeup=None):
        marks = {k: {"state": None, "memo": None, "filled_by": None, **m}
                 for k, m in (("cl:t:2026-12-10", regular), ("cl:t:2026-12-10:mk", makeup)) if m}
        ss, orphans = _thursday(marks)
        day = [s for s in ss if s["date"] == "2026-12-10"]
        assert len(day) == 1 and orphans == []
        return day[0]["attendance"], day[0]["filledBy"], day[0]["memo"]

    default = {"attendance": "present", "filled_by": "default"}
    assert one(regular={"attendance": "absent"}) == ("absent", None, "")
    assert one(makeup={"attendance": "late", "memo": "버스"}) == ("late", None, "버스")
    assert one(default, {"attendance": "absent"}) == one({"attendance": "absent"}, default) == ("absent", None, "")
    assert one(default, default) == ("present", "default", "")
    assert one({"attendance": "absent", "memo": "감기"}, {"attendance": "present", "memo": "보강"}) == ("absent", None, "보강 · 감기")
    # 하나를 휴강으로 눌러 둔 사람은 이미 한 번으로 세고 있었다 — 그대로 둔다
    for sid, held in (("cl:t:2026-12-10", "cl:t:2026-12-10:mk"), ("cl:t:2026-12-10:mk", "cl:t:2026-12-10")):
        ss, _ = _thursday({sid: {"state": "canceled", "attendance": None, "memo": None}, held: {"state": None, "attendance": "absent", "memo": None}})
        s = calc.summarize(ss)
        assert (s["totalCount"], s["absentCount"]) == (15, 1)


def test_notice_cancel_on_same_weekday_makeup_day(f1):
    """그날 휴강 공지가 오면 그날 수업(보강)이 없다 — 정규 회차만 휴강이 되고 보강 회차가 남아 1회로 세지 않는다."""
    ss, _ = _thursday(notice={"2026-12-10": {"reason": "12/10 휴강", "url": "u", "posted": "2026-12-07"}})
    assert {(s["state"], s["cancelSource"]) for s in ss if s["date"] == "2026-12-10"} == {("canceled", "eclass")}
    assert calc.summarize(ss)["totalCount"] == 14


# ── 다른 요일의 보강일 — 그날의 정규 수업은 하지 않는다 (사용자 결정, 2026-12-31) ──

def _weekly(*weekdays, marks=None, notice=None, makeups=None, **kw):
    c = cal()
    return S.build("t", [{"validFrom": "", "meetings": [{"weekday": w, "periods": [5]} for w in weekdays]}], START, END, holidays=c["holidays"],
                   school_makeups=c["makeups"] if makeups is None else makeups, user_makeups=[], marks=marks or {}, notice_cancels=notice, **kw)[0]


def test_makeup_day_of_another_weekday_has_no_regular_class(f1):
    # 화요일만 16회 — 12/8(화)는 '자체 보강일'(교수가 정하는 날)이라 수업한 것으로 둔다
    assert [calc.summarize(_weekly(w))["totalCount"] for w in range(5)] == [15, 16, 15, 15, 15]
    wed = {s["date"]: s for s in _weekly(2)}                                    # 수요일 과목 — 쉰 월요일과 상관없어도 12/9 에는 수업이 없다
    assert (wed["2026-12-09"]["state"], wed["2026-12-09"]["baseState"]) == ("canceled", "canceled")
    mon = [(s["date"], s["kind"], s["state"]) for s in _weekly(0) if s["date"] >= "2026-12-07"]
    assert mon == [("2026-12-07", "regular", "scheduled"), ("2026-12-09", "makeup", "scheduled"),
                   ("2026-12-14", "regular", "canceled"), ("2026-12-21", "regular", "scheduled")]
    mark = {"cl:t:2026-12-09": {"state": "scheduled", "attendance": "present", "memo": None}}
    assert calc.summarize(_weekly(2, marks=mark))["totalCount"] == 16              # 실제로 했으면 되돌린다


def test_regular_class_stays_when_the_same_weekday_is_made_up_too(f1):
    both = [{"date": "2026-12-10", "original": "2026-10-05", "name": "개천절"}, {"date": "2026-12-10", "original": "2026-09-24", "name": "추석"}]
    assert [(s["kind"], s["state"]) for s in _weekly(3, makeups=both) if s["date"] == "2026-12-10"] == [("makeup", "scheduled")]


def test_why_the_day_is_off(f1):
    """휴업 > 다른 요일 보강일 > 공지 > 종강. 그날 하나뿐인 보강 회차에는 공지와 종강이 걸린다."""
    notice = {"2026-12-09": {"reason": "12/9 휴강", "url": "u", "posted": "2026-12-07"}}
    end = {"lastDay": "2026-12-02", "source": "eclass", "reason": "종강 안내", "url": "e", "posted": "2026-11-20"}
    day = {s["kind"]: s["autoCancel"] for s in _weekly(0, 2, notice=notice, end_rule=end) if s["date"] == "2026-12-09"}
    assert (day["regular"]["source"], day["makeup"]["reason"]) == ("academic", "12/9 휴강")
    day = {s["kind"]: s["autoCancel"] for s in _weekly(0, 2, end_rule=end) if s["date"] == "2026-12-09"}
    assert (day["regular"]["source"], day["makeup"]["kind"]) == ("academic", "end")


def test_what_was_marked_on_that_day_moves_to_the_makeup_class(f1):
    """예전 판은 그날의 정규 수업도 따로 세었다 — 거기에 내가 적은 결석이 말없이 사라지지 않는다."""
    def one(regular=None, makeup=None):
        marks = {k: {"state": None, "memo": None, "filled_by": None, **m}
                 for k, m in (("cl:t:2026-12-09", regular), ("cl:t:2026-12-09:mk", makeup)) if m}
        (r, x) = (s for s in _weekly(0, 2, marks=marks) if s["date"] == "2026-12-09")
        assert (r["kind"], r["state"], r["attendance"]) == ("regular", "canceled", None)
        return x["state"], x["attendance"], x["filledBy"], x["memo"]

    default = {"attendance": "present", "filled_by": "default"}
    assert one({"attendance": "absent", "memo": "감기"}) == ("scheduled", "absent", None, "감기")
    assert one({"attendance": "absent"}, default) == ("scheduled", "absent", None, "")
    assert one({"attendance": "absent"}, {"attendance": "present"}) == ("scheduled", "present", None, "")      # 보강 회차에 내가 적은 것이 먼저
    assert one(default, default) == ("scheduled", "present", "default", "")
    assert one(default) == ("scheduled", None, None, "")
    assert one({"attendance": "absent"}, {"state": "canceled", "attendance": None}) == ("canceled", None, None, "")


def test_versions_change_mid_semester(f1):
    later = [{"weekday": 1, "periods": [3]}]
    ss, _ = _build([{"validFrom": "", "meetings": OS_MEETINGS}, {"validFrom": "2026-10-12", "meetings": later}])
    before = [s for s in ss if s["date"] < "2026-10-12" and s["kind"] == "regular"]
    after = [s for s in ss if s["date"] >= "2026-10-12" and s["kind"] == "regular"]
    assert {s["weekday"] for s in before} == {0, 2} and {s["weekday"] for s in after} == {1}
    assert [s["periods"] for s in ss if s["kind"] == "makeup"] == [[5, 6]]      # 10/5 휴업 회차는 옛 시간표 교시로 보강


def test_user_makeup(f1):
    um = [{"id": "cl:74245:2026-10-17:mk", "date": "2026-10-17", "periods": [1, 2], "memo": "토 보강"}]
    ss, _ = _build([{"validFrom": "", "meetings": OS_MEETINGS}], user_makeups=um)
    s = [x for x in ss if x["origin"] == "user"][0]
    assert (s["start"], s["end"], s["memo"]) == ("09:00", "10:50", "토 보강")


def test_no_timetable_no_sessions(f1):
    assert _build([]) == ([], [])


def test_end_rule_cancels_after_last_day(f1):
    """종강(2026-11-27) — 마지막 수업 날 뒤의 정규 회차 · 학교 보강일은 휴강, 그날과 내가 추가한 보강은 그대로."""
    rule = {"lastDay": "2026-12-08", "source": "eclass", "reason": "종강 안내", "url": "u", "posted": "2026-11-20"}
    um = [{"id": "cl:74261:2026-12-12:mk", "date": "2026-12-12", "periods": [1, 2], "memo": ""}]
    ss, _ = S.build("74261", [{"validFrom": "", "meetings": SE_MEETINGS}], START, END, holidays=cal()["holidays"],
                    school_makeups=cal()["makeups"], user_makeups=um, marks={}, end_rule=rule)
    by = {s["id"]: s for s in ss}
    assert by["cl:74261:2026-12-08"]["state"] == "scheduled"                       # 마지막 수업 (화)
    after = [s for s in ss if s["kind"] == "regular" and s["date"] > "2026-12-08"]
    assert [s["date"] for s in after] == ["2026-12-10", "2026-12-15", "2026-12-17"]
    assert all(s["state"] == "canceled" and s["cancelSource"] == "eclass" and s["autoCancel"]["kind"] == "end"
               and s["autoCancel"]["lastDay"] == "2026-12-08" for s in after)
    school = by["cl:74261:2026-12-10:mk"]                                          # 9/24 추석 보강일 — 종강 뒤라 열리지 않는다
    assert school["origin"] == "school" and school["state"] == "canceled" and school["autoCancel"]["kind"] == "end"
    assert by["cl:74261:2026-12-12:mk"]["state"] == "scheduled"                    # 내가 추가한 보강은 그대로
    assert by["cl:74261:2026-09-24"]["autoCancel"]["source"] == "academic"         # 휴업일 근거가 먼저
    # 되돌리기(수업함)는 다른 자동 휴강과 같다
    marks = {"cl:74261:2026-12-10": {"state": "scheduled", "attendance": "present", "memo": None, "filled_by": None}}
    ss, _ = S.build("74261", [{"validFrom": "", "meetings": SE_MEETINGS}], START, END, holidays=cal()["holidays"],
                    school_makeups=cal()["makeups"], user_makeups=[], marks=marks, end_rule=rule)
    s = [x for x in ss if x["id"] == "cl:74261:2026-12-10"][0]
    assert s["state"] == "scheduled" and s["attendance"] == "present" and s["autoCancel"]["kind"] == "end"
