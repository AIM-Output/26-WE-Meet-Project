"""학기 계산 (전역 결정 G8) — 종강 다음 날 계절학기로, 계절학기가 끝나면 다음 학기로."""
from datetime import date, datetime

import pytest

from calendar_core import terms
from conftest import F1_ROWS, make_f1, no_f1


def at(s):
    return terms.at(date.fromisoformat(s))


def test_ids_labels_order():
    assert terms.label("2026-W") == "2026학년도 겨울 계절학기"
    assert terms.short("2026-1") == "1학기"
    assert not terms.valid("2026-3") and not terms.valid(None) and not terms.valid("")
    assert sorted(["2027-1", "2026-W", "2026-2", "2026-S", "2026-1"], key=terms.sort_key) == \
        ["2026-1", "2026-S", "2026-2", "2026-W", "2027-1"]
    assert terms.shift("2026-W", 1) == "2027-1" and terms.shift("2026-1", -1) == "2025-W" and terms.shift("2026-2", 2) == "2027-1"
    assert terms.regular_of("2026-W") == "2026-2" and terms.regular_of("2026-S") == "2026-1" and terms.regular_of("2026-2") == "2026-2"


@pytest.mark.parametrize("text, sid", [
    ("2026년 겨울학기", "2026-W"), ("2026년 2학기", "2026-2"), ("2026년 1학기", "2026-1"), ("2026년 여름학기", "2026-S"),
    ("2026학년도 제2학기", "2026-2"), ("2026년 동계 계절학기", "2026-W"), ("", None), (None, None), ("나의 강의실", None)])
def test_eclass_label(text, sid):
    assert terms.from_eclass(text) == sid


def test_calendar_uses_exact_titles_and_school_table_first(f1):
    cal = terms.calendar()
    assert cal["2026-W"] == {"start": "2026-12-28", "end": "2027-01-22"}      # 공지에서 읽은 12/29 가 아니라 학사일정 표
    assert cal["2025-W"] == {"start": "2025-12-26", "end": "2026-01-22"}
    assert cal["2026-S"] == {"start": "2026-06-29", "end": "2026-07-23"}
    assert cal["2026-2"] == {"start": "2026-09-01", "end": "2026-12-21"}
    assert "2027-1" not in cal


@pytest.mark.parametrize("day, sid, phase", [
    ("2026-09-01", "2026-2", "in"), ("2026-12-21", "2026-2", "in"),        # 종강 당일까지는 2학기
    ("2026-12-22", "2026-W", "before"), ("2026-12-26", "2026-W", "before"),  # 다음 날부터 겨울 계절학기 (수업 전이어도)
    ("2026-12-28", "2026-W", "in"), ("2027-01-22", "2026-W", "in"),
    ("2027-01-23", "2027-1", "before"), ("2026-06-23", "2026-1", "in"), ("2026-06-24", "2026-S", "before"),
    ("2026-07-23", "2026-S", "in"), ("2026-07-24", "2026-2", "before"), ("2026-08-31", "2026-2", "before"),
    ("2026-01-22", "2025-W", "in"), ("2026-01-23", "2026-1", "before")])
def test_current_term_follows_the_calendar(f1, day, sid, phase):
    t = at(day)
    assert (t["id"], t["phase"]) == (sid, phase)
    assert t["source"] == "academic"
    assert terms.of(date.fromisoformat(day)) == sid


def test_sentences(f1):
    t = at("2026-12-26")
    assert t["kind"] == "seasonal" and t["vacation"] is True
    assert t["text"] == "2학기가 12월 21일에 끝났습니다. 겨울 계절학기는 12월 28일에 시작합니다."
    assert t["prev"]["id"] == "2026-2" and t["next"] == {"id": "2027-1", "label": "2027학년도 1학기", "name": "1학기",
                                                         "start": None, "end": None}
    assert at("2027-01-05")["text"] == "겨울 계절학기 기간입니다 (12월 28일 ~ 1월 22일)."
    # 다음 해 개강일이 아직 학사일정에 없으면 지어내지 않고 없다고 쓴다
    feb = at("2027-02-10")
    assert feb["start"] is None and "아직 학사일정에 올라오지 않았습니다" in feb["text"] and feb["vacation"] is True
    assert at("2026-08-10")["text"] == "여름방학입니다. 2학기는 9월 1일에 개강합니다."
    fall = at("2026-10-01")
    assert fall["vacation"] is False and fall["text"] == "2026학년도 2학기 (9월 1일 개강 ~ 12월 21일 종강)."


def test_estimate_without_calendar():
    no_f1()
    assert terms.calendar() == {}
    for day, sid in (("2026-10-01", "2026-2"), ("2026-12-26", "2026-W"), ("2027-02-10", "2027-1"), ("2026-04-01", "2026-1"),
                     ("2026-07-10", "2026-S"), ("2026-08-10", "2026-2")):
        t = at(day)
        assert (t["id"], t["source"]) == (sid, "estimate"), day
        assert t["start"] is None and "짐작했습니다" in t["text"]            # 짐작한 날짜를 사실처럼 주지 않는다
        assert t["text"].count("학사일정에") == 1, t["text"]                # '아직 학사일정에 없다'를 두 번 말하지 않는다


def test_started_but_calendar_missing_is_estimate(f1):
    """겨울 계절학기까지는 학사일정에 있고 다음 학기 개강이 없다 — 3월이 되면 1학기로 보되 짐작이라고 알린다."""
    t = at("2027-03-10")
    assert (t["id"], t["phase"], t["source"]) == ("2027-1", "in", "estimate")


def test_removed_rows_are_ignored():
    make_f1(removed=("동계 계절학기",))
    try:
        assert terms.calendar()["2026-W"]["start"] == "2026-12-29"         # 표에서 사라지면 공지에서 읽은 기간
    finally:
        no_f1()


def test_late_close_pushes_the_next_term():
    """종강이 계절학기 짐작 시작보다 늦어도 종강 당일까지는 2학기다."""
    make_f1([("jnu_calendar", "제2학기 개강", "2026-09-01", None), ("jnu_calendar", "제2학기 종강", "2026-12-24", None)])
    try:
        assert at("2026-12-24")["id"] == "2026-2" and at("2026-12-25")["id"] == "2026-W"
        t = at("2026-12-25")
        assert t["start"] is None and "수업 기간은 아직 학사일정에 없습니다" in t["text"]
    finally:
        no_f1()


def test_close_in_january_belongs_to_previous_year():
    make_f1([("jnu_calendar", "제2학기 종강", "2027-01-05", None)])
    try:
        assert terms.calendar() == {"2026-2": {"end": "2027-01-05"}}
    finally:
        no_f1()


def test_period_options_and_grace(f1):
    assert terms.period("2026-2") == {"start": "2026-09-01", "end": "2026-12-21", "known": True}
    assert terms.period("2027-1")["known"] is False and terms.period("x") is None
    opts = terms.options(["2026-2", "bad", "2026-1"], "2026-W", {"2026-2": 33})
    assert [(o["id"], o["current"], o["count"]) for o in opts] == [("2026-W", True, 0), ("2026-2", False, 33), ("2026-1", False, 0)]
    assert terms.ended_within("2026-2", datetime(2026, 12, 26, 9, 0), 14) is True
    assert terms.ended_within("2026-2", date(2026, 12, 21), 14) is False        # 종강 당일은 아직 학기 중
    assert terms.ended_within("2026-2", date(2027, 1, 5), 14) is False


def _months(day, **kw):
    return {s["id"]: (s["from"], s["to"], s["since"]) for s in terms.spans(date.fromisoformat(day), **kw)}


def _span(day):
    """화면이 그 날짜에 여는 칸 — since 가 그날 이전인 마지막 것 (lib/term.ts spanOf 와 같은 규칙)"""
    return [s["id"] for s in terms.spans(date.fromisoformat(day)) if s["since"] <= day][-1]


def test_calendar_view_spans_follow_the_terms(f1):
    """캘린더 '학기' 보기 — 2학기는 9~12월 한 화면 (C1-R04). 계절학기 칸은 방학까지."""
    m = _months("2026-12-26")
    assert m["2026-2"] == ("2026-09", "2026-12", "2026-09-01")
    assert m["2026-W"] == ("2026-12", "2027-02", "2026-12-22")
    assert m["2026-1"] == ("2026-03", "2026-06", "2026-03-01") and m["2026-S"] == ("2026-06", "2026-08", "2026-06-24")
    assert m["2027-1"] == ("2027-03", "2027-06", "2027-03-01")            # 학사일정에 아직 없는 학기는 예년 달로
    assert terms.spans(date(2026, 12, 26))[-2]["label"] == "2027학년도 2학기"


def test_spans_leave_no_month_out(f1):
    rows = terms.spans(date(2026, 12, 26))
    assert (rows[0]["id"], rows[-1]["id"]) == ("2024-1", "2027-W")
    for a, b in zip(rows, rows[1:]):
        assert a["since"] < b["since"]
        y, n = map(int, a["to"].split("-"))
        assert b["from"] <= f"{y + n // 12}-{n % 12 + 1:02d}"             # 앞 칸 바로 다음 달까지는 시작한다


@pytest.mark.parametrize("day, sid", [
    ("2026-12-01", "2026-2"), ("2026-12-21", "2026-2"), ("2026-12-22", "2026-W"), ("2026-12-26", "2026-W"),
    ("2027-02-10", "2026-W"), ("2027-03-01", "2027-1"), ("2026-06-23", "2026-1"), ("2026-06-24", "2026-S"),
    ("2026-08-31", "2026-S"), ("2026-09-01", "2026-2")])
def test_the_span_that_contains_the_day(f1, day, sid):
    """'오늘'을 누르면 오늘이 들어 있는 칸이 열린다 — 2월·8월은 지금 학기가 다음 학기여도 방학 칸이다."""
    assert _span(day) == sid
    a, b, _ = _months(day)[sid]
    assert a <= day[:7] <= b


def test_spans_when_the_term_closes_in_january():
    make_f1([("jnu_calendar", "제2학기 종강", "2027-01-05", None)])
    try:
        m = _months("2026-12-26")
        assert m["2026-2"][:2] == ("2026-09", "2027-01") and m["2026-W"] == ("2027-01", "2027-02", "2027-01-06")
    finally:
        no_f1()


def test_calendar_is_reread_when_the_db_changes(f1):
    assert "2027-1" not in terms.calendar()
    make_f1([*F1_ROWS, ("jnu_calendar", "제1학기 개강", "2027-03-02", None)])
    assert terms.calendar()["2027-1"] == {"start": "2027-03-02"}
    assert at("2027-02-10")["text"] == "겨울방학입니다. 1학기는 3월 2일에 개강합니다."
