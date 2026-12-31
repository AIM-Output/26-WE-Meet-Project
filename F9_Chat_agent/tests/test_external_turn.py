"""외부 AI 엔진의 1턴 — 동의 · 연결이 있어야 하고, 도구 결과는 정해 둔 칸만 나가고, 쓰기는 미리보기까지만 (요구사항 F9 D6 · R45~R49).

외부 AI 자리에는 가짜(Script)를 끼운다 — 무엇을 받았는지(seen)를 보고 '밖으로 나가는 것'을 확인한다.
내장 모델 자리에는 부르면 실패하는 빈 Script 를 둔다 — 외부 AI 턴이 내장 모델로 넘어가지 않는 것을 같이 본다.
"""
import json
from datetime import timedelta

import pytest

from chat import config as C
from chat import external as X
from chat import external_turn as ET
from chat import tools as T
from chat.external_llm import ExternalError
from conftest import NOW, Script, call, calls, client, ev, text


@pytest.fixture
def ext(world, connected):
    """ext(응답…) → (TestClient, 외부 AI 가짜). 동의 · 연결은 끝난 상태."""
    def _make(*responses):
        script = Script(*responses)
        return client(world.deps(chat=Script(), external_chat=script)), script
    return _make


def send(c, text_, **more):
    return c.post("/api/chat", json={"text": text_, "engine": "external", **more})


def tool_results(script, n=1):
    """n 번째(0부터) 다음 호출이 받은 도구 결과들 — JSON 으로 읽어서."""
    return [json.loads(m["content"]) for m in script.seen[n][0] if m["role"] == "tool"]


def stored(c):
    return c.get("/api/chat/messages").json()["messages"]


STUDY = dict(title="스터디", start="2026-11-12T20:00", end="2026-11-12T21:00", allDay=False, category="study")


# ---------------------------------------------------------------- 문 — 동의 · 연결 · 엔진

def test_external_needs_consent(world):
    outside = Script()
    c = client(world.deps(chat=Script(), external_chat=outside))
    r = send(c, "내일 일정 뭐 있어?")
    assert r.status_code == 409 and r.json()["detail"] == C.MSG["ext_no_consent"]
    assert stored(c) == [] and outside.seen == []                    # 저장도 전송도 하지 않는다


def test_external_needs_a_connection(world):
    X.agree(NOW)
    outside = Script()
    c = client(world.deps(chat=Script(), external_chat=outside))
    r = send(c, "내일 일정 뭐 있어?")
    assert r.status_code == 503 and r.json()["detail"] == C.MSG["ext_not_configured"]
    assert stored(c) == [] and outside.seen == []


def test_bad_requests(ext):
    c, s = ext()
    r = c.post("/api/chat", json={"text": "안녕", "engine": "gpt"})
    assert r.status_code == 422 and r.json()["detail"] == C.MSG["bad_engine"]
    assert send(c, "   ").json()["detail"] == C.MSG["empty"]
    assert send(c, "가" * (C.MAX_TEXT + 1)).status_code == 422
    assert c.post("/api/chat", json={"text": 3, "engine": "external"}).status_code == 422
    assert s.seen == [] and stored(c) == []


def test_a_message_without_engine_stays_on_this_pc(world, connected):
    X.set_engine("external")                                         # 화면에서 외부 AI 를 골라 둔 상태여도
    local, outside = Script(call("get_graduation"), call("navigate", route="/exams")), Script()
    c = client(world.deps(chat=local, external_chat=outside))
    r = c.post("/api/chat", json={"text": "졸업까지 몇 학점 남았어?"})          # 메시지에 engine 이 없으면 밖으로 나가지 않는 쪽
    assert r.status_code == 200 and outside.seen == [] and len(local.seen) == 1
    assert all("engine" not in m and "model" not in m for m in r.json()["messages"])
    r = c.post("/api/chat", json={"text": "시험 열어줘", "engine": "local"})
    assert r.status_code == 200 and outside.seen == [] and len(local.seen) == 2
    assert "engine" not in r.json()["messages"][1]


# ---------------------------------------------------------------- 답 · 보내는 것

def test_text_answer_is_tagged_with_engine_and_model(ext):
    c, s = ext(text("안녕하세요! 무엇을 도와드릴까요?"))
    body = send(c, "안녕").json()
    assert body["reply"] == "안녕하세요! 무엇을 도와드릴까요?" and "warn" not in body
    u, a = body["messages"]
    assert u["role"] == "user" and u["text"] == "안녕" and u["engine"] == "external"
    assert a == {"id": a["id"], "role": "assistant", "text": "안녕하세요! 무엇을 도와드릴까요?", "at": "2026-11-02T10:00",
                 "engine": "external", "model": "ext-model"}
    assert stored(c) == [u, a]
    msgs, _ = s.seen[0]
    assert [m["role"] for m in msgs] == ["system", "user"] and msgs[1]["content"] == "안녕"
    system = msgs[0]["content"]
    assert system.startswith(C.EXTERNAL_ROLE) and system.endswith(C.EXTERNAL_RULES)
    assert "오늘은 2026-11-02(월) 10:00 이다" in system
    assert "이번 주는 2026-11-02(월)~2026-11-08(일), 다음 주는 2026-11-09(월)~2026-11-15(일)" in system


def test_tools_sent_outside_are_cleaned_copies(ext):
    c, s = ext(text("네"))
    send(c, "안녕")
    sent = s.seen[0][1]
    raw = json.dumps(sent, ensure_ascii=False)
    assert [t["function"]["name"] for t in sent] == [t["function"]["name"] for t in T.load()[0]] and len(sent) == 11
    assert '"format"' not in raw and '"required": []' not in raw and "x-kind" not in raw and "_note" not in raw
    assert "(F" not in raw                                    # 우리 기능 번호는 답에 따라 나올 수 있어 떼고 보낸다
    by = {t["function"]["name"]: t["function"]["parameters"] for t in sent}
    assert set(by["update_event"]["properties"]["patch"]["properties"]) == {"title", "start", "end", "allDay", "category"}
    assert by["run_sync"]["properties"]["source"]["enum"] == ["eclass"]
    assert by["list_events"]["required"] == ["from", "to"] and "required" not in by["get_graduation"]
    assert by["get_graduation"]["type"] == "object" and by["get_graduation"]["properties"] == {}
    local = {t["function"]["name"]: t["function"]["parameters"] for t in T.load()[0]}        # 내장 모델이 학습한 목록은 그대로다
    assert local["list_events"]["properties"]["from"]["format"] == "date"
    assert local["run_sync"]["properties"]["source"]["enum"] == ["eclass", "academic", "scholarship", "activity"]
    assert "properties" not in local["update_event"]["properties"]["patch"]


# ---------------------------------------------------------------- 읽기 도구 — 정해 둔 칸만 나간다

def test_assignments_are_whitelisted_and_the_answer_gets_a_link(ext, world):
    world.ranked = [
        {"id": "a1", "title": "3주차 과제", "courseShort": "자료구조", "kindLabel": "과제", "due": "2026-11-03T00:00:00",
         "group": "now", "groupLabel": "지금 해야 함", "reason": "마감 1일 전 · 2시간 필요", "estimatedHours": 2,
         "url": "https://eclass.example.test/mod/assign/view.php?id=777", "courseId": "c-99"},
        {"id": "a2", "title": "퀴즈 2", "courseShort": "운영체제", "kindLabel": "퀴즈", "due": "2026-11-06T18:00:00",
         "group": "week", "groupLabel": "이번 주", "reason": "마감 4일 전", "url": "https://eclass.example.test/q/2"},
        {"id": "a3", "title": "사라진 과제", "group": "now", "stale": True},
    ]
    c, s = ext(call("list_assignments"), text("가장 급한 것은 자료구조 3주차 과제예요. 오늘 24:00 까지입니다."))
    body = send(c, "제일 급한 과제가 뭐야?").json()
    a = body["messages"][-1]
    assert a["text"].startswith("가장 급한 것은") and a["links"] == [{"label": "과제 목록 열기", "href": "/assignments"}]
    assert a["engine"] == "external" and a["model"] == "ext-model" and "list" not in a and "link" not in a
    second = s.seen[1][0]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "tool"] and second[3]["tool_call_id"] == "srv_0"
    assert tool_results(s) == [{"순서": "급한 순", "count": 2, "items": [
        {"제목": "3주차 과제", "과목": "자료구조", "종류": "과제", "마감": "오늘 24:00", "묶음": "지금 해야 함",
         "이유": "마감 1일 전 · 2시간 필요"},
        {"제목": "퀴즈 2", "과목": "운영체제", "종류": "퀴즈", "마감": "11/6(금) 18:00", "묶음": "이번 주", "이유": "마감 4일 전"}]}]
    raw = json.dumps(s.seen, ensure_ascii=False)
    assert "eclass.example.test" not in raw and "c-99" not in raw and "사라진 과제" not in raw


def test_assignment_group_and_empty(ext, world):
    c, s = ext(call("list_assignments", group="this_week"), text("이번 주 과제는 없어요."))
    send(c, "이번 주 과제 있어?")
    assert tool_results(s) == [{"empty": "이번 주 과제가 없다."}]


def test_lists_are_capped(ext, world):
    world.ranked = [{"id": f"a{i}", "title": f"과제 {i}", "group": "later"} for i in range(45)]
    c, s = ext(call("list_assignments"), text("많네요."))
    send(c, "과제 다 보여줘")
    got = tool_results(s)[0]
    assert got["count"] == 45 and len(got["items"]) == C.EXTERNAL_LIST_MAX and got["note"].startswith("45건 중 앞의 30건만")


def test_graduation_sends_credits_only(ext, world):
    world.grad.update(gpa=4.12, level="warn", unmapped=3, importedAt="2026-10-01T09:00:00", profile={"studentNo": "20209999"})
    c, s = ext(call("get_graduation"), text("졸업까지 32학점 남았어요."))
    body = send(c, "졸업까지 몇 학점 남았어?").json()
    assert tool_results(s) == [{"남은 학점": "32", "이수 학점": "98", "필요 학점": "130", "아직 부족한 것": "전공필수 2과목"}]
    assert body["messages"][-1]["links"] == [{"label": "졸업요건 열기", "href": "/graduation"}]
    raw = json.dumps(s.seen, ensure_ascii=False)
    assert "4.12" not in raw and "20209999" not in raw and "importedAt" not in raw


def test_graduation_without_data(ext, world):
    world.grad = {"available": True, "hasData": False}
    c, s = ext(call("get_graduation"), text("아직 성적표를 불러오지 않으셨어요."))
    send(c, "졸업까지 몇 학점 남았어?")
    assert tool_results(s) == [{"empty": "졸업요건 데이터가 아직 없다. 졸업요건 화면에서 성적표를 불러오라고 안내한다."}]


COURSES = [
    {"id": "c1", "name": "자료구조", "short": "자구", "summary": {
        "levelLabel": "주의", "level": "warn", "remaining": 1, "allowed": 3, "absentCount": 2, "lateCount": 1,
        "excusedCount": 0, "presentCount": 12, "uncheckedSessions": 4}},
    {"id": "c2", "name": "운영체제", "short": "운체", "summary": {
        "levelLabel": "안전", "remaining": 4.0, "allowed": 4, "absentCount": 0, "lateCount": 0, "excusedCount": 0}},
    {"id": "c3", "name": "빼 둔 과목", "short": "제외", "excluded": True, "summary": {}},
]


def test_attendance_counts(ext, world):
    world.courses = COURSES
    c, s = ext(call("get_attendance"), text("자구는 한 번 더 빠질 수 있어요."))
    body = send(c, "출결 어때?").json()
    assert tool_results(s) == [{"count": 2, "courses": [
        {"과목": "자구", "상태": "주의", "남은 결석": "1", "결석": "2", "지각": "1", "공결": "0", "결석 한도": "3"},
        {"과목": "운체", "상태": "안전", "남은 결석": "4", "결석": "0", "지각": "0", "공결": "0", "결석 한도": "4"}]}]
    assert body["messages"][-1]["links"] == [{"label": "출결 열기", "href": "/attendance"}]


def test_attendance_by_course(ext, world):
    world.courses = COURSES
    c, s = ext(call("get_attendance", course="운영 체제"), call("get_attendance", course="물리"), text("물리는 없어요."))
    send(c, "운체랑 물리 출결")
    assert [r["과목"] for r in tool_results(s, 1)[0]["courses"]] == ["운체"]
    assert tool_results(s, 2)[1] == {"empty": "'물리' 과목을 찾지 못했다.", "이번 학기 과목": ["자구", "운체"]}


def test_attendance_without_data(ext, world):
    c, s = ext(call("get_attendance"), text("아직 시간표가 없어요."))
    send(c, "출결 어때?")
    assert tool_results(s) == [{"empty": "출결 데이터가 아직 없다. 출결 화면에서 시간표를 입력하라고 안내한다."}]


def test_attendance_after_the_term_ends(ext, world):
    """종강 뒤(F9-R25) — 이름을 말한 과목은 막 끝난 학기에서도 찾고, 셀 수업이 없으면 횟수를 보내지 않는다(0 이 '더 못 빠진다'로 읽힌다)."""
    world.courses = [
        {"id": "w1", "name": "계절과목", "short": "계절", "timetable": {"meetings": []},
         "summary": {"totalCount": 0, "remaining": 0, "allowed": 0, "absentCount": 0, "levelLabel": "—"}},
        {**COURSES[1], "past": "2학기"}]
    c, s = ext(calls(("get_attendance", {}), ("get_attendance", {"course": "운영체제"})), text("계절은 시간표를 넣어야 해요."))
    send(c, "출결이랑 운체 출결")
    now_, ended = tool_results(s)
    assert now_ == {"count": 1, "courses": [{"과목": "계절", "상태": "시간표 없음"}]}
    assert [r["과목"] for r in ended["courses"]] == ["운체(2학기)"] and ended["courses"][0]["남은 결석"] == "4"


def test_the_reason_for_no_courses_stays_on_this_pc(ext, world):
    """과목이 없는 까닭에는 학적이 들어 있다 — 외부 AI 에는 '과목이 없다'까지만 간다 (F9-R47)."""
    world.no_courses = {"code": "leave", "title": "휴학 중이라 1학기 과목이 없습니다", "text": "프로필 학적이 '휴학'입니다."}
    c, s = ext(calls(("get_attendance", {}), ("list_assignments", {}), ("get_exams", {})), text("이번 학기에는 과목이 없어요."))
    send(c, "출결 어때?")
    assert tool_results(s) == [
        {"empty": "이번 학기에는 출결을 볼 과목이 없다. 왜 없는지는 출결 화면에 적혀 있다고 안내한다."},
        {"empty": "급한 순 과제가 없다."}, {"empty": "다가오는 시험이 없다."}]
    assert "휴학" not in json.dumps(s.seen, ensure_ascii=False)


def test_event_rows_carry_ids_only_for_my_events_and_never_memos(ext, world):
    world.c1.add("스터디", "2026-11-03T19:00:00", "2026-11-03T21:00:00", category="study", memo="비밀 메모 — 회비 3만원")
    world.c1.add("병원", "2026-11-03", "2026-11-04", all_day=True)
    world.c1.add("장보기", "2026-11-03T08:00:00", is_todo=True)
    world.others = [
        ev("dl:501", "3주차 과제", "2026-11-03T23:59:00", kind="deadline", due="2026-11-03T23:59:00", courseShort="자구",
           url="https://eclass.example.test/a/501"),
        ev("ex:7", "자료구조 중간고사", "2026-11-03T10:00:00", kind="exam", end="2026-11-03T12:00:00", course="자료구조"),
        ev("dl:502", "끝낸 과제", "2026-11-03T12:00:00", kind="deadline", due="2026-11-03T12:00:00", done=True),
    ]
    c, s = ext(call("list_events", **{"from": "2026-11-03", "to": "2026-11-03"}), text("내일은 일정이 5건 있어요."))
    body = send(c, "내일 일정 뭐 있어?").json()
    got = tool_results(s)[0]
    assert got["period"] == "11/3(화)" and got["count"] == 5 and "note" not in got
    assert got["items"] == [
        {"id": "2", "title": "병원", "kind": "user", "when": "내일", "start": "2026-11-03", "end": "2026-11-04", "allDay": True},
        {"id": "3", "title": "장보기", "kind": "user", "when": "내일 08:00", "start": "2026-11-03T08:00", "todo": "할 일"},
        {"title": "자료구조 중간고사", "kind": "exam", "when": "내일 10:00", "start": "2026-11-03T10:00",
         "end": "2026-11-03T12:00", "course": "자료구조"},
        {"id": "1", "title": "스터디", "kind": "user", "when": "내일 19:00", "start": "2026-11-03T19:00", "end": "2026-11-03T21:00"},
        {"title": "3주차 과제", "kind": "deadline", "when": "내일 23:59", "course": "자구"},
    ]
    assert body["messages"][-1]["links"] == [{"label": "캘린더 열기", "href": "/"}]
    raw = json.dumps(s.seen, ensure_ascii=False)
    assert "비밀 메모" not in raw and "eclass.example.test" not in raw and "dl:501" not in raw and "끝낸 과제" not in raw


def test_events_link_follows_the_kind_and_bad_dates_are_reported(ext, world):
    c, s = ext(calls(("list_events", {"from": "2026-11-02", "to": "2026-11-08", "kinds": ["deadline"]}),
                     ("list_events", {"from": "다음 주"})),
               text("이번 주에는 마감이 없어요."))
    body = send(c, "이번 주 마감 뭐 남았어?").json()
    first, second = tool_results(s)
    assert first == {"period": "11/2(월)~11/8(일)", "count": 0, "empty": "이 기간에는 해당하는 일정이 없다.", "items": []}
    assert second == {"error": "from · to 는 YYYY-MM-DD 로 준다."}
    assert body["messages"][-1]["links"] == [{"label": "과제 목록 열기", "href": "/assignments"}]


def test_exam_rows(ext, world):
    world.exam_view = {"exams": [
        {"id": "e1", "course": "자료구조", "typeLabel": "중간고사", "title": "자료구조 중간고사", "date": "2026-11-05",
         "time": "10:00", "place": "공대 7호관 201", "ddayLabel": "D-3", "isAuto": False, "scope": "1~7주차",
         "noticeUrl": "https://eclass.example.test/n/1"},
        {"id": "e2", "courseName": "운영체제", "typeLabel": "기말고사", "date": "2026-12-14", "time": "", "ddayLabel": "D-42",
         "isAuto": True},
        {"id": "e3", "course": "운영체제", "typeLabel": "발표", "date": "2026-12-17", "time": "18:00", "ddayLabel": "D-45",
         "needsReview": True}], "past": []}
    c, s = ext(calls(("get_exams", {}), ("get_exams", {"upcoming": False})), text("목요일에 자료구조 중간고사가 있어요."))
    body = send(c, "시험 언제야?").json()
    upcoming, past = tool_results(s)
    assert upcoming == {"범위": "다가오는 시험", "count": 3, "items": [
        {"이름": "자료구조 중간고사", "과목": "자료구조", "종류": "중간고사", "일시": "11/5(목) 10:00", "D-day": "D-3",
         "장소": "공대 7호관 201"},
        {"이름": "기말고사", "과목": "운영체제", "종류": "기말고사", "일시": "12/14(월)", "D-day": "D-42",
         "날짜가 임시인가": "예 — 공지 전이라 학사일정의 시험 기간으로 잡아 둔 날짜다"},
        {"이름": "발표", "과목": "운영체제", "종류": "발표", "일시": "12/17(목) 18:00", "D-day": "D-45",
         "날짜가 임시인가": "예 — 공지에서 읽었지만 확실하지 않아 학생이 아직 확인하지 않은 날짜다"}]}
    assert past == {"empty": "지난 시험이 없다."}
    assert body["messages"][-1]["links"] == [{"label": "시험 열기", "href": "/exams"}]          # 같은 링크는 한 번만
    assert "eclass.example.test" not in json.dumps(s.seen)


def test_several_reads_collect_several_links(ext, world):
    c, s = ext(calls(("get_graduation", {}), ("list_assignments", {})), text("졸업까지 32학점, 급한 과제는 없어요."))
    body = send(c, "요약해줘").json()
    assert body["messages"][-1]["links"] == [{"label": "졸업요건 열기", "href": "/graduation"},
                                             {"label": "과제 목록 열기", "href": "/assignments"}]


def test_long_results_are_cut_at_row_boundaries(monkeypatch):
    monkeypatch.setattr(C, "EXTERNAL_RESULT_CHARS", 400)
    content = {"count": 40, "items": [{"제목": f"과제 {i} " + "가" * 30} for i in range(40)]}
    out = ET._fit(content)
    got = json.loads(out)                                            # 잘라도 JSON 이다
    assert len(out) <= 400 and 0 < len(got["items"]) < 40 and got["note"].startswith("길어서 앞의")
    assert len(content["items"]) == 40                               # 받은 값은 건드리지 않는다
    assert "error" in json.loads(ET._fit({"items": [{"제목": "가" * 1000}]}))


# ---------------------------------------------------------------- 쓰기 — 미리보기까지만

def test_create_makes_a_preview_and_does_not_call_again(ext, world):
    c, s = ext(call("create_event", **STUDY))
    body = send(c, "11월 12일 저녁 8시에 스터디 등록해 줘").json()
    assert len(s.seen) == 1                                          # 카드만 만들면 외부 AI 를 다시 부르지 않는다
    assert body["reply"] == C.MSG["preview_reply"] and [m["role"] for m in body["messages"]] == ["user", "preview"]
    card = body["messages"][1]
    assert card["kind"] == "create" and card["state"] == "pending" and card["title"] == "스터디"
    assert card["start"] == "2026-11-12T20:00" and card["end"] == "2026-11-12T21:00" and card["categoryLabel"] == "학업"
    assert world.c1.store.writes == []                               # 아직 아무것도 쓰지 않았다
    r = c.post(f"/api/chat/actions/{card['id']}/confirm", json={})   # 실행은 내장 모델 때와 같은 [확인]
    assert r.status_code == 200 and [w[0] for w in world.c1.store.writes] == ["create"]
    assert r.json()["messages"][1]["text"] == "일정을 등록했습니다 — 스터디 11/12(목) 20:00"


def test_bad_write_arguments_go_back_to_the_model_not_to_the_screen(ext, world):
    c, s = ext(call("create_event", **{**STUDY, "start": "11월 12일 저녁", "end": ""}), call("create_event", **STUDY))
    body = send(c, "12일 저녁에 스터디 등록해 줘").json()
    assert len(s.seen) == 2
    err = tool_results(s)[0]
    assert err["error"] == C.MSG["bad_date"] and "YYYY-MM-DDTHH:MM" in err["hint"]
    assert [m["role"] for m in body["messages"]] == ["user", "preview"]          # 틀린 시도는 화면에 남지 않는다


def test_update_finds_the_target_first(ext, world):
    world.c1.add("회의", "2026-11-06T18:00:00", "2026-11-06T19:00:00")
    c, s = ext(call("list_events", **{"from": "2026-11-06", "to": "2026-11-06", "kinds": ["user"]}),
               call("update_event", id="1", patch={"start": "2026-11-06T19:00"}))
    body = send(c, "금요일 회의 7시로 옮겨줘").json()
    assert tool_results(s)[0]["items"] == [{"id": "1", "title": "회의", "kind": "user", "when": "11/6(금) 18:00",
                                            "start": "2026-11-06T18:00", "end": "2026-11-06T19:00"}]
    card = body["messages"][1]
    assert [m["role"] for m in body["messages"]] == ["user", "preview"] and len(s.seen) == 2
    assert card["kind"] == "update" and card["targetId"] == "1" and card["before"]["start"] == "2026-11-06T18:00"
    assert card["start"] == "2026-11-06T19:00" and card["end"] == "2026-11-06T20:00"          # 길이는 그대로
    assert world.c1.store.writes == [("create", 1, world.c1.store.writes[0][2])]              # 바꾸기는 아직 실행되지 않았다


def test_read_and_write_in_one_reply_then_a_closing_sentence(ext, world):
    visit = dict(title="졸업 상담", start="2026-11-10", end="2026-11-11", allDay=True, category="study")
    c, s = ext(calls(("get_graduation", {}), ("create_event", visit)),
               text("졸업까지 32학점 남았어요. 상담 일정은 미리보기를 만들었으니 확인을 눌러 주세요."))
    body = send(c, "졸업까지 얼마나 남았는지 보고 10일에 상담 일정 잡아줘").json()
    assert [m["role"] for m in body["messages"]] == ["user", "preview", "assistant"]
    made = tool_results(s)[1]
    assert made == {"status": "미리보기 카드를 화면에 띄웠다. 아직 실행되지 않았다 — 사용자가 [확인]을 눌러야 한다.",
                    "title": "졸업 상담", "when": "11/10(화)"}
    assert world.c1.store.writes == []


def test_past_dates_and_overlaps_are_told_to_the_model(ext, world):
    world.c1.add("회의", "2026-11-01T20:00:00", "2026-11-01T21:00:00")
    old = dict(title="스터디", start="2026-11-01T20:30", end="2026-11-01T21:30", allDay=False, category="study")
    c, s = ext(calls(("get_graduation", {}), ("create_event", old)), text("지난 날짜인데 맞나요?"))
    send(c, "어제 저녁 스터디 등록")
    made = tool_results(s)[1]
    assert made["warning"] == C.MSG["past"] and made["conflict"].startswith("겹치는 일정 1건")


def test_things_that_are_not_mine_cannot_be_changed(ext, world):
    c, s = ext(calls(("delete_event", {"id": "dl:501"}), ("update_event", {"id": "999", "patch": {"title": "새 이름"}}),
                     ("update_event", {"id": "ac:3", "patch": {}})),
               text("e클래스에서 가져온 마감은 지울 수 없어요."))
    body = send(c, "3주차 과제 마감 지워줘").json()
    a, b, d = tool_results(s)
    assert a == {"error": "e클래스에서 가져온 일정은 바꿀 수 없습니다"}
    assert b["error"] == C.MSG["no_target"] and "list_events" in b["hint"]
    assert d == {"error": "학사일정·수업은 바꿀 수 없습니다"}
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"] and world.c1.store.writes == []


# ---------------------------------------------------------------- 실행 · 이동 — 내장 모델과 같은 처리

def test_navigate_is_one_call_and_tagged(ext):
    c, s = ext(call("navigate", route="/academic"))
    body = send(c, "학사일정 열어줘").json()
    m = body["messages"][1]
    assert len(s.seen) == 1 and body["reply"] == "학사일정 화면으로 이동할게요"
    assert m["link"] == {"label": "학사일정 열기", "href": "/academic"} and m["engine"] == "external" and m["model"] == "ext-model"
    assert stored(c)[1] == m                                         # 저장된 것에도 표시가 있다


def test_run_sync_and_placement(ext, world):
    c, s = ext(call("run_sync", source="eclass"), call("open_placement"), call("run_sync", source="academic"))
    m = send(c, "e클래스 새로고침 해줘").json()["messages"][1]
    assert m["role"] == "system" and m["text"] == "e클래스 수집을 시작했습니다" and world.sync_calls == 1 and "engine" not in m
    m = send(c, "공강에 공부 배치해줘").json()["messages"][1]
    assert m["link"] == {"label": "공강 배치 미리보기 열기", "href": "/?place=preview"} and m["engine"] == "external"
    m = send(c, "학사일정 새로고침").json()["messages"][1]
    assert m["text"] == "지원하지 않는 동기화 대상입니다" and world.sync_calls == 1 and len(s.seen) == 3


def test_a_read_next_to_a_navigate_still_gets_its_answer(ext, world):
    c, s = ext(calls(("get_graduation", {}), ("navigate", {"route": "/graduation"})), text("졸업까지 32학점 남았어요."))
    body = send(c, "졸업요건 보여주고 몇 학점 남았는지도 알려줘").json()
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "assistant"]
    assert body["messages"][1]["link"]["href"] == "/graduation" and body["messages"][2]["text"] == "졸업까지 32학점 남았어요."
    assert tool_results(s)[1] == {"status": "화면에 이렇게 알렸다.", "shown": "졸업요건 화면으로 이동할게요"}


# ---------------------------------------------------------------- 끝내는 규칙

def test_unknown_tools_and_broken_arguments_are_reported_back(ext):
    broken = {"role": "assistant", "content": "확인해 볼게요", "tool_calls": [
        {"id": "x1", "type": "function", "function": {"name": "get_grades", "arguments": "{}"}},
        {"id": "x2", "type": "function", "function": {"name": "list_events", "arguments": '{"from": '}},
        {"id": "x3", "type": "function", "function": {"name": "list_events", "arguments": "[1, 2]"}}]}
    c, s = ext(broken, text("성적은 이 대화에서 볼 수 없어요."))
    body = send(c, "내 성적 알려줘").json()
    a, b, d = tool_results(s)
    assert "get_grades" in a["error"] and "JSON" in b["error"] and "JSON" in d["error"]
    assert [m["tool_call_id"] for m in s.seen[1][0] if m["role"] == "tool"] == ["x1", "x2", "x3"]
    assert [m.get("text") for m in body["messages"]] == ["내 성적 알려줘", "성적은 이 대화에서 볼 수 없어요."]


def test_tool_call_cap(ext, world, monkeypatch):
    monkeypatch.setattr(C, "EXTERNAL_MAX_TOOL_CALLS", 2)
    world.exam_view = {"exams": [{"id": "e1", "title": "중간고사", "date": "2026-11-05"}], "past": []}
    c, s = ext(calls(("get_graduation", {}), ("get_exams", {}), ("create_event", STUDY)), text("여기까지 확인했어요."))
    body = send(c, "다 알려주고 스터디도 등록해줘").json()
    third = tool_results(s)[2]
    assert "상한" in third["error"]
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]        # 상한을 넘은 쓰기는 카드도 만들지 않는다


def test_step_cap_ends_the_turn_without_running_more_tools(ext, world, monkeypatch):
    monkeypatch.setattr(C, "EXTERNAL_MAX_STEPS", 3)
    c, s = ext(call("get_graduation"), call("get_exams"), call("create_event", **STUDY))
    body = send(c, "계속 확인해줘").json()
    assert len(s.seen) == 3
    assert "notice" not in tool_results(s, 1)[-1] and "마지막 응답" in tool_results(s, 2)[-1]["notice"]
    a = body["messages"][-1]
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"] and a["text"] == C.MSG["ext_limit"]
    assert a["engine"] == "external" and [l["href"] for l in a["links"]] == ["/graduation", "/exams"]


def test_empty_answer(ext):
    c, s = ext(text("   "))
    a = send(c, "안녕").json()["messages"][-1]
    assert a["text"] == C.MSG["ext_empty"] and a["engine"] == "external"
    c, s = ext(None)                                                 # 응답이 아예 없어도
    assert send(c, "안녕").json()["reply"] == C.MSG["ext_empty"]


# ---------------------------------------------------------------- 실패 — 내장 모델로 넘어가지 않는다 (R49)

def test_failure_is_a_failure(world, connected):
    def boom(messages, tools):
        raise ExternalError("키가 맞지 않습니다 (401)", 401)
    local = Script()
    c = client(world.deps(chat=local, external_chat=boom))
    r = send(c, "내일 일정 뭐 있어?")
    assert r.status_code == 502 and r.json()["detail"] == "키가 맞지 않습니다 (401)"
    assert [(m["role"], m.get("engine")) for m in stored(c)] == [("user", "external")]       # 사용자 문장은 남는다
    assert local.seen == []                                          # 내장 모델이 대신 답하지 않는다
    ok = Script(text("네"))
    c = client(world.deps(chat=local, external_chat=ok))
    send(c, "다시 물을게")
    assert [m["content"] for m in ok.seen[0][0][1:]] == ["다시 물을게"]              # 답이 없던 턴은 다시 보내지 않는다


def test_failure_in_the_middle_keeps_what_was_already_made(world, connected):
    replies = [calls(("get_graduation", {}), ("create_event", STUDY))]

    def flaky(messages, tools):
        if not replies:
            raise ExternalError("서버 오류 (500)", 500)
        return replies.pop(0)
    c = client(world.deps(chat=Script(), external_chat=flaky))
    assert send(c, "졸업 학점 보고 스터디도 등록해줘").status_code == 502
    kept = stored(c)
    assert [m["role"] for m in kept] == ["user", "preview"] and kept[1]["state"] == "pending"     # 만든 카드는 남는다 — 누를 수 있다
    assert c.post(f"/api/chat/actions/{kept[1]['id']}/confirm", json={}).status_code == 200


# ---------------------------------------------------------------- 보내기 전 개인정보 확인 (R48)

def test_pii_is_asked_before_anything_is_stored_or_sent(ext):
    c, s = ext(text("네, 확인했어요."))
    r = send(c, "내 학번은 201234567 이야")
    assert r.status_code == 200 and r.json() == {"reply": None, "messages": [], "warn": {
        "kinds": ["학번"], "text": "학번처럼 보이는 내용이 있어요. 그래도 외부 AI 로 보낼까요?"}}
    assert s.seen == [] and stored(c) == []
    assert send(c, "내 학번은 201234567 이야", confirmPii="yes").json()["messages"] == []      # true 만 '그래도 보내기'다
    r = send(c, "내 학번은 201234567 이야", confirmPii=True)
    assert r.json()["reply"] == "네, 확인했어요." and "warn" not in r.json() and len(s.seen) == 1
    assert s.seen[0][0][-1] == {"role": "user", "content": "내 학번은 201234567 이야"}


def test_pii_check_is_only_for_what_leaves_this_pc(world, vault):
    X.agree(NOW)
    X.save("custom", "http://localhost:11434/v1", "local-model")     # 내 PC 의 모델 서버 — 밖으로 나가지 않는다
    mine = Script(text("네"))
    c = client(world.deps(chat=Script(), external_chat=mine))
    assert "warn" not in send(c, "내 학번은 201234567 이야").json() and len(mine.seen) == 1
    local = Script(text("네"))                                        # 내장 모델로 보낼 때도 묻지 않는다
    c = client(world.deps(chat=local, external_chat=Script()))
    assert "warn" not in c.post("/api/chat", json={"text": "비밀번호는 abcd1234 야"}).json() and len(local.seen) == 1


# ---------------------------------------------------------------- 앞선 대화 — 외부 AI 로 주고받은 턴만

def test_history_carries_only_external_turns(world, connected):
    outside = Script(text("외부 답 1"), call("create_event", **STUDY), text("외부 답 3"))
    c = client(world.deps(chat=Script(call("get_graduation")), external_chat=outside))
    send(c, "외부 질문 1")
    assert c.post("/api/chat", json={"text": "졸업까지 몇 학점 남았어?"}).json()["reply"].startswith("졸업까지 32학점")
    card = send(c, "12일 저녁 8시에 스터디 등록해 줘").json()["messages"][1]
    assert outside.seen[1][0][1:3] == [{"role": "user", "content": "외부 질문 1"}, {"role": "assistant", "content": "외부 답 1"}]
    c.post(f"/api/chat/actions/{card['id']}/confirm", json={})
    send(c, "외부 질문 3")
    assert [(m["role"], m["content"]) for m in outside.seen[2][0][1:]] == [
        ("user", "외부 질문 1"), ("assistant", "외부 답 1"),
        ("user", "12일 저녁 8시에 스터디 등록해 줘"),
        ("assistant", "[미리보기 카드 — 등록] 스터디 · 11/12(목) 20:00 · 확인해서 실행됨\n"
                      "[실행 기록] 일정을 등록했습니다 — 스터디 11/12(목) 20:00"),
        ("user", "외부 질문 3")]
    raw = json.dumps(outside.seen, ensure_ascii=False)
    assert "졸업까지 몇 학점" not in raw and "32학점" not in raw           # 내장 모델로 주고받은 것은 나가지 않는다


def test_history_goes_only_to_the_address_it_was_sent_to(world, vault):
    """내 PC 의 모델 서버에 물은 것은 밖으로 나가지 않는다고 했다 — 나중에 바깥 회사로 바꿔도 앞선 대화로 딸려 가지 않는다."""
    X.agree(NOW)
    X.save("custom", "http://localhost:11434/v1", "local-model")
    outside = Script(text("내 PC 의 답"), text("회사의 답"), text("또 회사의 답"), text("다시 내 PC 의 답"))
    c = client(world.deps(chat=Script(), external_chat=outside))
    send(c, "내 학번은 201234567 이야")
    X.save("custom", "https://ai.example.test/v1", "ext-model", "test-key-abcd1234")
    send(c, "바깥 질문 1")
    send(c, "바깥 질문 2")
    assert [m["content"] for m in outside.seen[1][0][1:]] == ["바깥 질문 1"]
    assert [m["content"] for m in outside.seen[2][0][1:]] == ["바깥 질문 1", "회사의 답", "바깥 질문 2"]
    X.save("custom", "http://localhost:11434/v1", "local-model")
    send(c, "안쪽 질문 2")
    assert [m["content"] for m in outside.seen[3][0][1:]] == ["내 학번은 201234567 이야", "내 PC 의 답", "안쪽 질문 2"]


def test_history_without_an_address_is_not_sent(world, connected):
    from chat import store
    with store.connect() as con:                                     # 주소를 적어 두지 않던 예전 버전의 대화
        store.add_message(con, {"id": "u_old", "role": "user", "text": "예전 질문", "at": "2026-11-01T09:00", "engine": "external"})
        store.add_message(con, {"id": "a_old", "role": "assistant", "text": "예전 답", "at": "2026-11-01T09:00", "engine": "external"})
    outside = Script(text("네"))
    send(client(world.deps(chat=Script(), external_chat=outside)), "새 질문")
    assert [m["content"] for m in outside.seen[0][0][1:]] == ["새 질문"]


def test_history_shows_what_became_of_a_preview(world, connected):
    outside = Script(call("create_event", **STUDY), call("create_event", **{**STUDY, "title": "회식"}), text("네"), text("네"))
    c = client(world.deps(chat=Script(), external_chat=outside))
    first = send(c, "스터디 등록").json()["messages"][1]
    c.post(f"/api/chat/actions/{first['id']}/cancel")
    send(c, "회식 등록")
    send(c, "지금 상태는?")
    lines = [m["content"] for m in outside.seen[2][0] if m["role"] == "assistant"]
    assert lines == ["[미리보기 카드 — 등록] 스터디 · 11/12(목) 20:00 · 취소함",
                     "[미리보기 카드 — 등록] 회식 · 11/12(목) 20:00 · 확인 대기"]
    world.now = NOW + timedelta(minutes=C.PENDING_MINUTES + 1)
    send(c, "지금은?")
    assert outside.seen[3][0][4]["content"].endswith("· 만료됨")


def test_history_is_limited_to_recent_turns(world, connected, monkeypatch):
    monkeypatch.setattr(C, "EXTERNAL_HISTORY_TURNS", 2)
    outside = Script(*[text(f"답 {i}") for i in range(4)])
    c = client(world.deps(chat=Script(), external_chat=outside))
    for i in range(4):
        send(c, f"질문 {i}")
    assert [m["content"] for m in outside.seen[3][0][1:]] == ["질문 1", "답 1", "질문 2", "답 2", "질문 3"]


def test_reasoning_state_stays_inside_the_turn(ext, world):
    first = call("get_graduation")
    first["_responses_output"] = [{"type": "reasoning", "id": "rs_1", "encrypted_content": "opaque-state"}]
    c, s = ext(first, text("32학점 남았어요."), text("네"))
    r = send(c, "졸업까지 몇 학점 남았어?")
    assert s.seen[1][0][2]["_responses_output"][0]["encrypted_content"] == "opaque-state"     # 같은 턴 안에서는 되돌려 보낸다
    assert "opaque-state" not in r.text and "opaque-state" not in json.dumps(stored(c))       # 화면 · DB 에는 없다
    send(c, "고마워")
    assert "opaque-state" not in json.dumps(s.seen[2])                # 다음 턴에는 싣지 않는다


# ---------------------------------------------------------------- 진짜 호출 계층까지 (이 PC 안의 가짜 서버)

def test_end_to_end_through_the_http_client(world, fake_llm, vault):
    X.agree(NOW)
    X.save("custom", fake_llm.url, "served-model", "saved-key-1")
    ask = {"id": "c1", "type": "function", "function": {"name": "get_graduation", "arguments": "{}"}}
    fake_llm.replies = [{"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [ask]}}]},
                        {"choices": [{"message": {"role": "assistant", "content": "졸업까지 32학점 남았어요."}}]}]
    c = client(world.deps(chat=Script()))                            # external_chat 을 끼우지 않았다 → external_llm.chat
    r = c.post("/api/chat", json={"text": "졸업까지 몇 학점 남았어?", "engine": "external"})
    assert r.status_code == 200 and r.json()["reply"] == "졸업까지 32학점 남았어요."
    assert r.json()["messages"][-1]["model"] == "served-model"
    a, b = fake_llm.requests
    assert a["path"] == "/v1/chat/completions" and a["auth"] == "Bearer saved-key-1" and a["body"]["model"] == "served-model"
    assert len(a["body"]["tools"]) == 11 and [m["role"] for m in b["body"]["messages"]] == ["system", "user", "assistant", "tool"]
    assert json.loads(b["body"]["messages"][3]["content"])["남은 학점"] == "32"
    fake_llm.reply = 429
    r = c.post("/api/chat", json={"text": "한 번 더", "engine": "external"})
    assert r.status_code == 502 and r.json()["detail"] == "사용 한도를 넘었습니다 (429) — 잠시 뒤 다시 해 보세요"
