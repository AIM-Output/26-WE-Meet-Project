"""종류마다 무엇을 추려 올리나 — 기능이 내놓는 모양 그대로의 재료로. 진짜 기능과 맞는지는 백엔드 test_phone_data.py 가 본다."""
import ast
import json
import re
from datetime import date
from pathlib import Path

from phone import config as C
from phone import picks

TODAY = date(2026, 10, 14)


def event(kind, title, start, end=None, all_day=False, **props):
    return {"id": "1", "title": title, "start": start, "end": end, "allDay": all_day, "editable": False,
            "extendedProps": {"kind": kind, "color": "#33644d", **props}}


def test_schedule_leaves_out_what_belongs_to_other_picks():
    lesson = dict(room="공7-210", state="scheduled", sessionKind="regular", attendance="absent", memo="늦잠", level="danger")
    out = picks.schedule([
        event("deadline", "과제 이름", "2026-10-14T23:30:00", "2026-10-14T23:59:00"),
        event("exam", "중간고사", "2026-10-20", all_day=True),
        event("study", "과제 이름 하기", "2026-10-14T10:00:00", "2026-10-14T11:00:00"),
        event("class", "운영체제", "2026-10-14T13:00:00", "2026-10-14T14:15:00", **lesson),
        event("class", "자료구조", "2026-10-14T09:00:00", "2026-10-14T10:15:00", **{**lesson, "state": "canceled", "room": None}),
        event("user", "치과", "2026-10-14T16:30", None, isTodo=False, done=False, memo="신분증\n챙기기"),
        event("user", "책 반납", "2026-10-15", None, True, isTodo=True, done=True, memo=""),
        event("academic", "수강신청", "2026-10-16", "2026-10-19", True, marker=None),
    ])
    assert out == {"events": [
        {"title": "자료구조", "start": "2026-10-14T09:00", "end": "2026-10-14T10:15", "color": "#33644d", "kind": "class", "off": True},
        {"title": "운영체제", "start": "2026-10-14T13:00", "end": "2026-10-14T14:15", "color": "#33644d", "kind": "class", "place": "공7-210"},
        {"title": "치과", "start": "2026-10-14T16:30", "color": "#33644d", "kind": "mine", "memo": "신분증 챙기기"},
        {"title": "책 반납", "start": "2026-10-15", "color": "#33644d", "kind": "todo", "done": True},
        {"title": "수강신청", "start": "2026-10-16", "end": "2026-10-18", "color": "#33644d", "kind": "academic"},      # 마지막 날로
    ]}


def assignment(title, due, **more):
    return {"id": title, "title": title, "courseShort": "운영체제", "courseColor": "#285a8c", "type": "과제", "due": due, "submitted": False,
            "userDone": False, "done": False, "url": "https://sel.jnu.ac.kr/mod/assign/view.php?id=1", "description": "본문", "estimateHours": 3, **more}


def test_assignments():
    out = picks.assignments([
        assignment("끝낸 것", "2026-10-10T23:59:00", submitted=True, done=True),
        assignment("오래전 것", "2026-09-01T23:59:00"),
        assignment("마감 없음", None),
        assignment("마감 없이 끝낸 것", None, done=True),
        assignment("늦은 것", "2026-10-12T23:59:00"),
        assignment("곧", "2026-10-15T00:00:00", url="javascript:alert(1)"),
    ], "2026-10-14T12:01:33", TODAY)
    assert out["checked"] == "2026-10-14T12:01" and "setup" not in out
    assert [a["title"] for a in out["items"]] == ["늦은 것", "곧", "마감 없음", "끝낸 것"]
    assert out["items"][1] == {"title": "곧", "course": "운영체제", "color": "#285a8c", "type": "과제", "due": "2026-10-15T00:00"}
    assert out["items"][3]["submitted"] and "본문" not in json.dumps(out, ensure_ascii=False)
    assert picks.assignments([], None, TODAY) == {"setup": True, "items": []}      # e클래스를 연결한 적이 없다
    assert picks.assignments([], "2026-10-14T12:01:33", TODAY) == {"checked": "2026-10-14T12:01", "items": []}


def test_posts():
    post = {"title": "휴강 안내", "courseShort": "운영체제", "courseColor": "#285a8c", "kindLabel": "공지", "postedAt": "2026-10-13T09:12:00",
            "excerpt": "가" * 161, "attachments": [{"name": "a.pdf"}], "url": "https://sel.jnu.ac.kr/1", "read": False, "localPath": "C:/Users/홍길동"}
    assert picks.posts([post], None) == {"items": [
        {"title": "휴강 안내", "course": "운영체제", "color": "#285a8c", "type": "공지", "at": "2026-10-13T09:12", "text": "가" * 161, "files": 1,
         "url": "https://sel.jnu.ac.kr/1"}]}


def test_exams():
    exam = {"title": "중간고사", "course": "운영체제", "color": "#285a8c", "date": "2026-10-20", "time": "13:00", "endTime": "14:15", "place": "",
            "scope": {"note": "1~5장", "weeks": [1]}, "isAuto": False, "needsReview": False, "timeFromClass": True, "ready": False,
            "study": {"total": 10, "percent": 40}, "plan": None, "noticeUrl": "https://sel.jnu.ac.kr/1"}
    block = {"course": "운영체제", "color": "#285a8c", "time": "19:00", "endTime": "19:38", "pages": 15, "minutes": 38, "kind": "study", "done": True}
    out = picks.exams(
        [exam, {**exam, "isAuto": True, "needsReview": True, "study": None, "plan": {"progress": {"percent": 0}}}],
        [{"date": "2026-10-14", "blocks": [block, {**block, "pages": 0, "kind": "review", "time": None, "endTime": None, "done": False}]},
         {"date": "2026-10-20", "blocks": []}])
    assert out["items"] == [
        {"title": "중간고사", "course": "운영체제", "color": "#285a8c", "date": "2026-10-20", "time": "13:00", "end": "14:15", "scope": "1~5장",
         "percent": 40, "classTime": True},
        {"title": "중간고사", "course": "운영체제", "color": "#285a8c", "date": "2026-10-20", "time": "13:00", "end": "14:15", "scope": "1~5장",
         "percent": 0, "guess": True, "classTime": True}]
    assert out["days"] == [{"date": "2026-10-14", "blocks": [
        {"course": "운영체제", "color": "#285a8c", "time": "19:00", "end": "19:38", "pages": 15, "minutes": 38, "done": True},
        {"course": "운영체제", "color": "#285a8c", "minutes": 38, "review": True}]}]


def test_attendance():
    counts = {"effectiveAbsent": 0, "allowed": 7.5, "spareSessions": 7, "remaining": 7.5, "lateCounted": 0, "excusedCount": 1, "presentCount": 12}
    course = {"short": "운영체제", "color": "#285a8c", "excluded": False, "timetable": {"text": "월 5·6교시"}, "summary": {"level": "safe", **counts}}
    out = picks.attendance([
        course, {**course, "excluded": True},
        {**course, "short": "자료구조", "summary": {**counts, "level": "over", "effectiveAbsent": 9, "remaining": -1.5, "spareSessions": 0}},
        {**course, "short": "캡스톤", "timetable": {"text": ""}, "summary": {**counts, "level": None}}])
    assert out["items"][0] == {"title": "운영체제", "color": "#285a8c", "when": "월 5·6교시", "level": "safe", "absent": 0, "allowed": 7.5, "left": 7,
                               "late": 0, "excused": 1, "present": 12}
    assert (out["items"][1]["absent"], out["items"][1]["over"]) == (9, 1.5)
    assert out["items"][2] == {"title": "캡스톤", "color": "#285a8c"} and len(out["items"]) == 3


def notice(nid, deadline, **more):
    return {"id": nid, "title": nid, "org": "학생과", "url": "https://www.jnu.ac.kr/1", "kind": "notice", "postedAt": "2026-10-01", "firstSeen": None,
            "verdict": "needs_review", "label": "확인 필요", "hint": "소득구간 8 초과", "sensitive": True, "failCount": 1,
            "deadline": deadline, "progress": None, "progressLabel": None, **more}


def test_scholarships_do_not_tell_whether_i_qualify():
    items = [notice("나", "2026-10-30T18:00:00", verdict="eligible", label="해당"), notice("가", "2026-10-20", verdict="ineligible"), notice("다", None),
             notice("지남", "2026-10-13"), notice("결과 발표", None, verdict="not_applicable"), notice("끝남", "2026-10-01", verdict="expired"),
             notice("상시 안내", None, kind="catalog", verdict="eligible"),
             notice("신청한 것", "2026-10-02", verdict="expired", progress="applied", progressLabel="신청함"),
             notice("옛날에 신청한 것", "2026-03-02", verdict="expired", progress="applied", progressLabel="신청함")]
    out = picks.scholarships(items, TODAY)
    assert [i["title"] for i in out["items"]] == ["신청한 것", "가", "나", "다"]          # 앱의 순서(해당 먼저)가 아니라 마감 순
    assert out["items"][0]["progress"] == "신청함" and out["items"][2] == {
        "title": "나", "org": "학생과", "deadline": "2026-10-30T18:00", "posted": "2026-10-01", "url": "https://www.jnu.ac.kr/1"}
    changed = [{**i, "verdict": "eligible" if i["verdict"] in ("ineligible", "needs_review") else i["verdict"], "hint": ""} for i in items]
    assert picks.scholarships(changed, TODAY) == out                                 # 판정이 달라도 올라가는 것은 같다


def activity(aid, grade, status="open", **more):
    return {"id": aid, "title": aid, "org": "SW사업단", "url": "https://x.kr", "categoryLabel": "공모전", "grade": grade, "status": status,
            "deadline": None, "postedAt": "2026-10-01", "firstSeen": None, "place": None, "progress": None, "progressLabel": None, **more}


def test_opportunities():
    items = [activity("맞음", "match"), activity("관련", "related"), activity("밖", "other"), activity("마감", "match", "expired"),
             activity("담은 것", "other", progress="saved", progressLabel="담음", place="정보마루")]
    out = picks.opportunities(items, TODAY)["items"]
    assert [i["title"] for i in out] == ["맞음", "관련", "담은 것"] and out[0]["match"] and "match" not in out[1]
    assert out[2] == {"title": "담은 것", "org": "SW사업단", "type": "공모전", "place": "정보마루", "progress": "담음", "url": "https://x.kr"}
    everything = picks.opportunities([activity(str(n), None) for n in range(400)], TODAY)["items"]       # 관심사를 적지 않았다
    assert len(everything) == C.MAX_ROWS


def test_graduation_has_no_courses_or_grades():
    area = {"key": "교필", "label": "교양필수", "required": 12.0, "earned": 12.0, "short": 0.0, "ok": False, "courses": [{"name": "글쓰기", "grade": "A+"}],
            "missingCourses": [{"name": "영어회화"}]}
    status = {"data": {"count": 40}, "verdict": "부족", "total": {"required": 130, "earned": 98.0, "remaining": 32.0, "geOver": 0}, "areas": [area],
              "checks": [{"label": "역량 교양", "required": 9.0, "earned": 6.0, "state": "short", "courses": [{"name": "심리학"}]}],
              "certifications": [{"label": "영어", "required": True, "state": "todo", "memo": "토익 700"}, {"label": "봉사", "required": False, "state": "done"}],
              "gpa": {"current": {"value": 3.9}}, "courses": [{"name": "글쓰기", "grade": "A+"}], "headline": "영어회화 1과목", "reasons": {"shorts": ["평점 미달"]}}
    out = picks.graduation(status)
    assert out == {"verdict": "부족", "required": 130, "earned": 98.0, "left": 32.0,
                   "areas": [{"title": "교양필수", "required": 12.0, "earned": 12.0}],
                   "checks": [{"title": "역량 교양", "required": 9.0, "earned": 6.0, "state": "short"}],
                   "certs": [{"title": "영어", "state": "todo"}]}
    assert picks.graduation({**status, "data": {"count": 0}}) == {"setup": True}


def test_too_big_a_list_loses_its_tail():
    rows = [{"title": f"{n:04d}" + "가" * 200} for n in range(400)]
    small = {"checked": "2026-10-14T12:00", "items": rows[:3]}
    assert picks.fit(small) == {"checked": "2026-10-14T12:00", "items": rows[:3]}
    out = picks.fit({"checked": "2026-10-14T12:00", "items": list(rows)})
    assert len(json.dumps(out, ensure_ascii=False).encode()) <= C.MAX_DATA
    assert 150 < len(out["items"]) < 400 and out["items"][0] == rows[0] and out["checked"]


def test_the_phone_shows_every_cell_we_upload():
    """휴대폰 화면이 쓰지 않는 칸은 올리지 않는다 — 한쪽에서만 이름을 바꾼 것도 여기서 걸린다."""
    tree = ast.parse(Path(picks.__file__).read_text(encoding="utf-8"))
    cells = {k.arg for c in ast.walk(tree) if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "_row" for k in c.keywords if k.arg}
    cells |= {k.value for d in ast.walk(tree) if isinstance(d, ast.Dict) for k in d.keys if isinstance(k, ast.Constant)}
    assert {"title", "due", "off", "absent", "areas", "schedule"} <= cells
    page = Path(__file__).resolve().parents[2] / "server" / "public" / "m"
    code = "".join((page / name).read_text(encoding="utf-8") for name in ("views.js", "phone.js"))
    assert not {cell for cell in cells if not re.search(rf"\b{cell}\b", code)}
