"""되는 시간 계산 (slots.py) — 내 일정으로 채우기 · 칸마다 되는 사람 수 · 추천 시간."""
from datetime import datetime, timedelta

import pytest
from conftest import DATES, ROOM, day

from team import slots as S

LONG_AGO = datetime(2000, 1, 1)                           # 이 PC 의 시각 — 방의 칸이 전부 앞날이다
EARLY = S.at(DATES[0], 0) - timedelta(days=1)             # 시간대가 붙은 시각 — 추천할 때


def room(**more):
    return {**ROOM, "members": [], **more}


def event(kind, start, end=None, **props):
    """캘린더 일정 한 건. start · end 는 (날짜, 분) — 방과 같은 한국 시각으로 적으면 이 PC 의 시각으로 옮겨 넣는다."""
    def when(at):
        return S.local(*at).isoformat(timespec="seconds")
    return {"title": "제목은 쓰이지 않는다", "start": when(start), "end": when(end) if end else None, "allDay": False,
            "extendedProps": {"kind": kind, **props}}


def member(mid, **marks):
    """marks: d0='1100' 처럼 — 적지 않은 날짜는 안 되는 것."""
    return {"id": mid, "name": mid, "slots": {d: marks.get(f"d{i}", "0000") for i, d in enumerate(DATES)}}


def test_cells_and_labels():
    assert S.cells(room()) == 4 and S.cells(room(**{"from": 0, "to": 1440})) == 48
    assert S.clock(605) == "10:05" and S.clock(1440) == "24:00"
    assert S.label("2027-01-05", 840, 90) == "1월 5일(화) 14:00–15:30"


def test_room_time_is_korean_time_whatever_this_pc_uses():
    start = S.at("2027-01-05", 600)
    assert start.utcoffset() == timedelta(hours=9) and start.isoformat() == "2027-01-05T10:00:00+09:00"
    assert S.local("2027-01-05", 600) == start.astimezone().replace(tzinfo=None)


def test_clean_fills_missing_days_and_rejects_what_does_not_fit():
    assert S.clean(room(), {DATES[0]: "1100"}) == {DATES[0]: "1100", DATES[1]: "0000", DATES[2]: "0000"}
    assert S.clean(room(), {}) == dict.fromkeys(DATES, "0000")
    for bad in ({DATES[0]: "110"}, {DATES[0]: "11000"}, {DATES[0]: "1a00"}, {day(9): "1100"}, {DATES[0]: 1100}, ["1100"], None, "1100"):
        with pytest.raises(ValueError):
            S.clean(room(), bad)


def test_fill_marks_free_cells_around_classes_exams_and_my_events():
    events = [
        event("class", (DATES[0], 600), (DATES[0], 675)),                   # 10:00~11:15 → 11:00 칸까지 막힌다
        event("exam", (DATES[1], 690), (DATES[1], 780)),                    # 11:30~13:00 → 마지막 칸
        event("user", (DATES[2], 540), (DATES[2], 630)),                    # 09:00~10:30 → 첫 칸
    ]
    marks, seen = S.from_events(room(), events, LONG_AGO)
    assert marks == {DATES[0]: "0001", DATES[1]: "1110", DATES[2]: "0111"}
    assert seen == {"classes": 1, "exams": 1, "events": 1, "allDay": 0}


def test_fill_ignores_what_does_not_take_my_time():
    free = [
        event("class", (DATES[0], 600), (DATES[0], 720), state="canceled"),             # 휴강
        event("user", (DATES[0], 600), (DATES[0], 720), isTodo=True, done=True),        # 끝낸 할 일
        event("deadline", (DATES[0], 600), (DATES[0], 720)),                            # 과제 마감은 한 시점
        event("academic", (DATES[0], 600), (DATES[0], 720)),                            # 학교 전체 일정
        event("study", (DATES[0], 600), (DATES[0], 720)),                               # 공부 계획
        event("class", (DATES[0], 480), (DATES[0], 600)),                               # 방의 시간대 밖 — 10:00 에 끝난다
        event("user", (day(9), 600), (day(9), 720)),                                    # 후보가 아닌 날
    ]
    marks, seen = S.from_events(room(), free, LONG_AGO)
    assert set(marks.values()) == {"1111"} and seen == {"classes": 0, "exams": 0, "events": 0, "allDay": 0}


def test_fill_counts_whole_day_events_but_cannot_place_them():
    whole = [
        {"title": "여행", "start": DATES[0], "end": DATES[2], "allDay": True, "extendedProps": {"kind": "user"}},   # 끝 날짜는 넣지 않는다
        {"title": "시험(시각 미정)", "start": DATES[2], "end": None, "allDay": True, "extendedProps": {"kind": "exam"}},
        {"title": "장 보기", "start": DATES[0], "end": None, "allDay": True, "extendedProps": {"kind": "user", "isTodo": True}},
        {"title": "다른 날", "start": day(8), "end": day(9), "allDay": True, "extendedProps": {"kind": "user"}},
    ]
    marks, seen = S.from_events(room(), whole, LONG_AGO)
    assert set(marks.values()) == {"1111"} and seen["allDay"] == 2


def test_fill_treats_an_event_without_an_end_as_one_hour_and_skips_the_past():
    marks, _ = S.from_events(room(), [event("user", (DATES[0], 630))], LONG_AGO)        # 10:30~11:30
    assert marks[DATES[0]] == "1001"
    marks, _ = S.from_events(room(), [], S.local(DATES[0], 660))                        # 지금이 첫날 11:00
    assert marks == {DATES[0]: "0011", DATES[1]: "1111", DATES[2]: "1111"}
    assert set(S.from_events(room(), [], S.local(DATES[2], 721))[0].values()) == {"0000"}


def test_heat_counts_only_those_who_answered():
    r = room(members=[member("a", d0="1100"), member("b", d0="0110"), {"id": "c", "name": "c", "slots": None}])
    assert S.heat(r) == {DATES[0]: [1, 2, 1, 0], DATES[1]: [0, 0, 0, 0], DATES[2]: [0, 0, 0, 0]}


def test_best_prefers_more_people_then_earlier():
    r = room(members=[member("a", d0="1111", d1="1100"), member("b", d0="0011", d1="1100"), member("c", d1="1100", d2="1111")])
    best = S.best(r, EARLY)
    assert best[0] == {"date": DATES[1], "from": 600, "to": 660, "count": 3, "of": 3, "missing": []}
    assert best[1] == {"date": DATES[0], "from": 660, "to": 720, "count": 2, "of": 3, "missing": ["c"]}
    assert len(best) == 2                                 # 한 사람만 되는 시간은 내지 않는다


def test_best_merges_a_run_where_any_start_works():
    r = room(length=60, **{"from": 540, "to": 780}, members=[
        {"id": "a", "slots": {DATES[0]: "11111111"}}, {"id": "b", "slots": {DATES[0]: "01111110"}}])
    best = S.best(r, EARLY)
    assert best == [{"date": DATES[0], "from": 570, "to": 750, "count": 2, "of": 2, "missing": []}]      # 09:30~12:30 사이 어디서든


def test_best_needs_the_whole_length_and_skips_what_already_started():
    r = room(length=90, members=[member("a", d0="1110", d1="1101"), member("b", d0="1110", d1="1111")])
    assert [(b["date"], b["from"], b["to"]) for b in S.best(r, EARLY)] == [(DATES[0], 600, 690)]
    assert S.best(r, S.at(DATES[0], 600)) == []           # 10:00 이 됐다 — 10:00 에 시작하는 것은 늦었다


def test_best_with_one_answer_shows_that_person_and_nothing_without_answers():
    assert S.best(room(members=[{"id": "c", "slots": None}]), EARLY) == []
    alone = S.best(room(members=[member("a", d2="0110"), {"id": "c", "slots": None}]), EARLY)
    assert alone == [{"date": DATES[2], "from": 630, "to": 690, "count": 1, "of": 1, "missing": []}]


def test_best_is_capped():
    members = [member("a", **{f"d{i}": "1010" for i in range(3)}), member("b", **{f"d{i}": "1010" for i in range(3)})]
    r = room(length=30, members=members)
    assert len(S.best(r, EARLY)) == 5 and len(S.best(r, EARLY, top=2)) == 2
