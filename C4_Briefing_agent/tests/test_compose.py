"""재료 → 섹션 (C4 5절 템플릿 · 섹션 규칙 · 각 기능이 브리핑에 싣기로 한 것)."""
from datetime import datetime, timedelta

import pytest
from conftest import NOW, deadline, ev, ingredients

from briefing import compose


def _sec(built, key):
    return next((s for s in built["sections"] if s["key"] == key), None)


def _texts(built, key):
    return [it["text"] for it in _sec(built, key)["items"]]


def test_section_order_and_counts():
    b = compose.build(ingredients(), NOW, NOW - timedelta(hours=24))
    assert [s["key"] for s in b["sections"]] == ["attention", "classes", "events", "deadlines", "priority", "alerts"]
    assert b["counts"] == {"attention": 2, "classes": 3, "events": 6, "deadlines": 8, "priority": 3, "alerts": 3, "total": 25}
    assert b["summary"] == "주의 2 · 수업 3 · 일정 6 · 마감 8 · 먼저 할 것 3 · 새 알림 3"
    assert not b["empty"]


def test_attention_risky_course_and_overdue_on_top():
    """F3-R35 위험·초과 과목은 브리핑 상단 · F7 놓친 마감."""
    b = compose.build(ingredients(), NOW)
    items = _sec(b, "attention")["items"]
    assert items[0]["text"] == "컴퓨터네트워크 출결 위험"
    assert items[0]["sub"] == "한 번 더 결석하면 한도를 넘습니다"
    assert items[0]["href"] == "/attendance?course=c-net"
    assert items[1]["text"] == "놓친 마감 1건 · 미제출"


def test_classes_sorted_with_room_and_canceled():
    """C4-R10 시간 순 · 강의실 · 휴강 표시."""
    b = compose.build(ingredients(), NOW)
    items = _sec(b, "classes")["items"]
    assert [i["text"] for i in items] == ["09:00 컴퓨터네트워크", "13:00 운영체제", "15:00 소프트웨어공학론"]
    assert items[0]["sub"] == "공6-105 · 출결 위험" and items[0]["tone"] == "danger"
    assert items[1]["sub"] == "공7-223"
    assert items[2]["sub"] == "휴강" and items[2]["tone"] == "muted"
    assert items[1]["href"] == "/?view=week&event=cl:os:2026-10-26"


def test_events_today_only_all_day_first():
    """C4-R11 — 내 일정·할 일·학사(그날)·시험·F8 블록·F5 오늘 공부. 끝낸 할 일·어제 일정·수업·마감은 빠진다."""
    b = compose.build(ingredients(), NOW)
    assert _texts(b, "events") == [
        "종일 보고서 양식 출력", "종일 중간고사 기간", "오늘 공부 · 컴퓨터네트워크 22쪽 (40분)",
        "10:30 운영체제 중간고사", "11:00 품질 보고서", "19:00 스터디 모임",
    ]
    items = _sec(b, "events")["items"]
    assert items[0]["tag"] == "할 일" and items[0]["href"] == "/?event=13"
    assert items[1]["href"] == "/academic?event=ac:mid"
    assert items[3]["href"] == "/exams?exam=ex:os-mid" and items[3]["sub"] == "공7-101"
    assert items[4]["tag"] == "학습 블록" and items[4]["href"] == "/?event=pb:7"


def test_deadlines_d3_all_sources_nearest_first():
    """C4-R12 D-3 — 과제(제출 완료·지난 것·D-7 제외, 자정 마감은 전날) + 학사(알림 켜진 것 · 긴 기간은 끝나는 날) + 시험 + 장학 + 대외활동."""
    b = compose.build(ingredients(), NOW)
    assert _texts(b, "deadlines") == [
        "오늘 23:59 퀴즈 2회",
        "내일 24:00 3주차 실습",
        "D-1 지역인재 장학금",
        "D-2 컴퓨터네트워크 중간고사",
        "D-2 수강 철회",
        "D-2 일반휴학 (등록) 마감",
        "10/29(목) 18:00 품질 보고서",
        "D-3 SW 공모전",
    ]
    items = _sec(b, "deadlines")["items"]
    assert [i["tag"] for i in items] == ["과제", "과제", "장학", "시험", "학사", "학사", "과제", "대외활동"]
    assert items[0]["tone"] == "danger" and items[0]["sub"] == "컴퓨터네트워크 · 퀴즈"
    assert items[2]["href"] == "/scholarships?item=sch1"
    assert items[7]["href"] == "/opportunities?item=act1"


def exam(dday, time="", kind="중간고사", course="운영체제", unsure="", place=""):
    return {"examId": f"ex:{course}:{dday}", "course": course, "typeLabel": kind, "dday": dday, "time": time, "place": place, "unsure": unsure}


def test_every_exam_of_the_next_three_days():
    """시험 주간 — 오늘 시험이 있으면 내일 두 과목이 빠지고 '사흘 안에 마감이 없습니다'라고 했다 (2026-12-31)."""
    ing = {"events": [ev("ex:os", "운영체제 중간고사", "2026-10-26T13:00:00", kind="exam", examId="ex:os")],
           "study": {"blocks": [], "soon": [exam(0, "13:00"), exam(1, "09:00", kind="퀴즈"), exam(1, "15:00", course="컴퓨터네트워크"),
                                            exam(3, course="소프트웨어공학론")]}}
    b = compose.build(ing, NOW)
    assert _texts(b, "events") == ["13:00 운영체제 중간고사"]            # 확정된 오늘 시험은 캘린더에서 한 번만
    assert _texts(b, "deadlines") == ["D-1 운영체제 퀴즈", "D-1 컴퓨터네트워크 중간고사", "D-3 소프트웨어공학론 중간고사"]


def test_an_unsure_exam_date_says_so():
    """앱이 임의로 잡은 날짜 · 확인하지 않은 날짜를 확정된 것처럼 적지 않는다. 캘린더에는 없으니 오늘 것도 여기서 온다."""
    ing = {"study": {"blocks": [], "soon": [exam(0, "13:00", unsure="예상", place="공7-101"), exam(0, course="컴퓨터네트워크", unsure="확인 필요"),
                                            exam(2, "15:00", course="소프트웨어공학론", unsure="확인 필요")]}}
    b = compose.build(ing, NOW)
    assert _texts(b, "events") == ["종일 컴퓨터네트워크 중간고사 (확인 필요)", "13:00 운영체제 중간고사 (예상)"]
    assert _texts(b, "deadlines") == ["D-2 소프트웨어공학론 중간고사 (확인 필요)"]
    first = _sec(b, "events")["items"][1]
    assert (first["href"], first["tag"], first["sub"]) == ("/exams?exam=ex:운영체제:0", "시험", "공7-101")


def test_an_event_that_ended_at_midnight_is_yesterdays():
    """22:00~24:00 일정이 다음 날 아침 브리핑에 또 나왔다."""
    def events(start, end):
        return [s["items"] for s in compose.build({"events": [ev("1", "동아리", start, end=end)]}, NOW)["sections"] if s["key"] == "events"]
    assert events("2026-10-25T22:00:00", "2026-10-26T00:00:00") == []
    assert len(events("2026-10-25T22:00:00", "2026-10-26T00:30:00")[0]) == 1
    assert len(events("2026-10-26T22:00:00", "2026-10-27T00:00:00")[0]) == 1


def test_priority_keeps_f7_order_with_reason_and_total():
    """C4-R13 — F7 상위 3건 그대로, 이유 한 줄과 함께."""
    b = compose.build(ingredients(), NOW)
    s = _sec(b, "priority")
    assert [i["text"] for i in s["items"]] == ["1) 퀴즈 2회", "2) 3주차 실습", "3) 품질 보고서"]
    assert s["items"][0]["sub"] == "컴퓨터네트워크 · 마감 15시간 전 · 30분 필요"
    assert s["footer"] == "합계 7시간 30분"


def test_alerts_skip_duplicates_and_old():
    """새 알림 — D-n 학사·과제별 마감 알림·브리핑 자신은 빼고(다른 섹션과 겹친다), 기준 시각 전 것도 뺀다."""
    b = compose.build(ingredients(), NOW, NOW - timedelta(hours=24))
    assert _texts(b, "alerts") == ["컴퓨터네트워크 결석 위험", "새 장학 1건", "새 과제 2건"]
    assert [i["tag"] for i in _sec(b, "alerts")["items"]] == ["출결", "장학", "과제"]
    b2 = compose.build(ingredients(), NOW)                       # 기준이 없으면 오래된 것도
    assert "오래된 공지" in _texts(b2, "alerts")


def test_all_empty_is_one_line():
    """C4-R16 — 전부 비었으면 '오늘은 일정이 없습니다' 만 (빈 섹션을 늘어놓지 않는다)."""
    b = compose.build({}, NOW)
    assert b["sections"] == [] and b["empty"]
    assert b["emptyText"] == "오늘은 일정이 없습니다" and b["summary"] == "오늘은 일정이 없습니다"


def test_empty_deadlines_keeps_one_line_others_hidden():
    """5절 섹션 규칙 — 마감 임박만 '사흘 안에 마감이 없습니다', 나머지 빈 섹션은 숨긴다."""
    b = compose.build({"events": [ev("1", "스터디", "2026-10-26T19:00:00")]}, NOW)
    assert [s["key"] for s in b["sections"]] == ["events", "deadlines"]
    d = _sec(b, "deadlines")
    assert d["items"] == [] and d["empty"] == "사흘 안에 마감이 없습니다"


def test_nothing_is_not_claimed_when_something_was_not_read():
    b = compose.build({"events": [ev("1", "스터디", "2026-10-26T19:00:00")]}, NOW, None, ["과제"])
    assert [s["key"] for s in b["sections"]] == ["events"]                # '사흘 안에 마감이 없습니다'라고 하지 않는다
    b = compose.build({}, NOW, None, ["과제"])
    assert b["emptyText"] == b["summary"] == "오늘 일정을 다 읽지 못했습니다"


def test_midnight_due_counts_as_previous_day():
    """F6 자정 규칙 — 10/30 00:00 마감은 10/29 마감(D-3), 10/31 00:00 은 D-4 라 빠진다."""
    ing = {"events": [deadline("dl:a", "A", "2026-10-30T00:00:00"), deadline("dl:b", "B", "2026-10-31T00:00:00")]}
    b = compose.build(ing, NOW)
    assert _texts(b, "deadlines") == ["10/29(목) 24:00 A"]


def test_lines_capped_but_count_kept():
    many = {"events": [deadline(f"dl:{i}", f"과제 {i}", "2026-10-27T23:59:00") for i in range(40)]}
    s = _sec(compose.build(many, NOW), "deadlines")
    assert s["count"] == 40 and len(s["items"]) == 30 and s["more"] == 10


def test_facts_numbers_and_titles_only():
    """LLM 에 넘기는 것은 숫자와 제목 수준 — 강의실·알림 본문은 없다 (10절 프라이버시)."""
    f = compose.facts(compose.build(ingredients(), NOW, NOW - timedelta(hours=24)))
    raw = str(f)
    assert f["counts"]["deadlines"] == 8
    assert "공7-223" not in raw and "한 번 더 결석하면 F" not in raw
    assert f["priority"] == ["1) 퀴즈 2회", "2) 3주차 실습", "3) 품질 보고서"]


def test_weekday_word():
    assert compose.day_word(datetime(2026, 10, 29).date(), NOW.date()) == "10/29(목)"
    assert compose.day_word(NOW.date(), NOW.date()) == "오늘"


# ---------------------------------------------------------------- 학기 (C4-R18 · 전역 결정 G8)

BEFORE_WINTER = {"id": "2026-W", "name": "겨울 계절학기", "kind": "seasonal", "phase": "before", "courses": 1, "reason": None,
                 "text": "2학기가 12월 21일에 끝났습니다. 겨울 계절학기는 12월 28일에 시작합니다."}


def _without_courses(title, courses=0):
    """이번 학기 e클래스 과목이 하나도 없는 날 — reason 은 C1 empty 가 정해 모든 화면이 같이 쓰는 까닭. courses 는 출결(F3)에 있는 과목 수."""
    term = {**BEFORE_WINTER, "phase": "in", "courses": 0, "reason": {"code": "-", "title": title, "short": "-", "text": "-", "action": None}}
    return {**ingredients(), "classes": {"classes": [], "totals": {"courses": courses}}, "term": term}


def _section(built, key):
    return next((s for s in built["sections"] if s["key"] == key), None)


def test_vacation_says_why_there_is_no_class():
    ing = {**ingredients(), "classes": {"classes": [], "totals": {}}, "term": BEFORE_WINTER}
    s = _section(compose.build(ing, NOW), "classes")
    assert s["count"] == 0 and s["empty"] == BEFORE_WINTER["text"]


def test_day_without_class_in_a_semester_stays_quiet():
    term = {"id": "2026-2", "name": "2학기", "kind": "regular", "phase": "in", "courses": 7, "text": "2학기 …"}
    ing = {**ingredients(), "classes": {"classes": [], "totals": {}}, "term": term}
    assert _section(compose.build(ing, NOW), "classes") is None
    # 계절학기를 듣는 학생의 주말도 마찬가지 — 까닭이 학기가 아니다
    ing["term"] = {**BEFORE_WINTER, "phase": "in", "text": "겨울 계절학기 기간입니다."}
    assert _section(compose.build(ing, NOW), "classes") is None


@pytest.mark.parametrize("title", ["이번 겨울 계절학기에 듣는 과목이 없습니다", "휴학 중이라 2학기 과목이 없습니다",
                                   "아직 e클래스를 연결하지 않았습니다", "e클래스에 아직 겨울 계절학기 과목이 열리지 않았습니다"])
def test_no_course_this_term_says_what_the_other_screens_say(title):
    """연결 전이거나 휴학인데 '계절학기에 듣는 과목이 없습니다'라고 하지 않는다 — 까닭은 받은 말 그대로."""
    built = compose.build(_without_courses(title), NOW)
    assert _section(built, "classes")["empty"] == title
    assert title not in str(compose.facts(built))            # 까닭에는 학적이 들어 있다 — 한 줄 요약(LLM)에 넘기지 않는다


def test_course_added_by_hand_is_a_course():
    """e클래스에 없는 과목을 출결에 직접 넣은 학기 — 과목이 없는 것이 아니니 주말에 까닭을 붙이지 않는다."""
    assert _section(compose.build(_without_courses("아직 e클래스를 연결하지 않았습니다", courses=1), NOW), "classes") is None


def test_classes_win_over_the_reason():
    ing = {**ingredients(), "term": BEFORE_WINTER}
    s = _section(compose.build(ing, NOW), "classes")
    assert s["count"] == 3 and s["empty"] is None


def test_empty_day_in_vacation_says_why():
    built = compose.build({"term": BEFORE_WINTER}, NOW)
    assert built["empty"] and built["emptyText"] == "오늘은 일정이 없습니다. " + BEFORE_WINTER["text"]
    assert compose.build({}, NOW)["emptyText"] == "오늘은 일정이 없습니다" and compose.build({}, NOW)["sections"] == []
