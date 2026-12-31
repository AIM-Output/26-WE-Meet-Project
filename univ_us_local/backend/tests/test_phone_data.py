"""휴대폰에 올릴 자료 — 진짜 기능들이 내놓는 것에서 고른 종류의 것만 나오나 (C5).

무엇을 추리는지는 C5_Phone_agent/tests/test_picks.py 가 본다. 여기서는 기능과의 이음매를 본다: 기능 하나가 칸 이름을 바꾸면 그 종류가
말없이 멈추는데, 그것을 잡는다. 자료 자리는 기능을 처음 부르기 전에 정해야 하므로 파이썬을 따로 띄워(이 파일을 그대로 실행) 빈 폴더에
기능마다 한두 건씩 넣고 app.phone._build 를 부른다."""
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
COURSE = {"id": "74245", "name": "운영체제[2] (CIS2001)", "url": "https://sel.jnu.ac.kr/course/view.php?id=74245",
          "activities": [{"mod": "ubboard", "cmid": "1", "name": "공지사항 게시판"}]}


def soon(days: int = 1) -> date:
    """앞으로 days 일 뒤부터의 첫 평일."""
    day = date.today() + timedelta(days=days)
    while day.weekday() > 4:
        day += timedelta(days=1)
    return day


def seed() -> None:
    from app import activity, attendance, eclass_data, exams, graduation, scholarship
    from app import main  # noqa: F401 — 합친 캘린더를 엮는다
    from calendar_core import store as c1
    day, today = soon().isoformat(), date.today()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    c1.init()
    c1.create_event(title="치과", start=f"{day}T16:30:00", memo="신분증")

    data = eclass_data.f6.C.DATA_DIR
    data.mkdir(parents=True, exist_ok=True)
    note = data / COURSE["name"] / "게시판" / "공지사항 게시판" / "a.md"
    note.parent.mkdir(parents=True)
    note.write_text("# 휴강\n\n## 본문\n\n다음 주는 쉽니다\n", encoding="utf-8")
    task = {"course_id": COURSE["id"], "course": COURSE["name"], "cmid": "9", "name": "과제 3", "due": f"{day} 23:59", "submitted": "제출 안 함",
            "url": "https://sel.jnu.ac.kr/mod/assign/view.php?id=9", "remaining": "", "graded": "", "status": {}, "description": "본문",
            "attachments": [], "fetched_at": now}
    post = {"url": "https://sel.jnu.ac.kr/mod/ubboard/article.php?id=1&bwid=1", "path": f"data\\{COURSE['name']}\\게시판\\공지사항 게시판\\a.md",
            "title": "휴강", "date": now, "attachments": [], "fetched_at": now, "course_id": COURSE["id"], "course": COURSE["name"], "cmid": "1",
            "activity": "공지사항 게시판", "post": "휴강"}
    for file, body in ((eclass_data.f6.C.COURSES_FILE, [COURSE]), (eclass_data.f6.C.ASSIGNMENTS_FILE, [task]),
                       (eclass_data.f6.C.DEADLINES_FILE, {"updated_at": now, "items": []}),
                       (eclass_data.f6.C.MANIFEST_FILE, {"files": {}, "posts": {"1:1": post}})):
        file.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    eclass_data.f6.R.append_run({"started_at": f"{today}T04:00:00", "finished_at": f"{today}T04:02:00", "exit_code": 0, "attempt": 1})
    eclass_data.deliver()                      # 앱처럼 원장에 옮기고 알림을 만든 뒤에 올린다

    f3 = attendance.f3
    term = f3.AC.semester_of(today)
    with f3.store.connect() as con:
        f3.service.set_semester(con, term, {"start": (today - timedelta(days=30)).isoformat(), "end": (today + timedelta(days=60)).isoformat()})
        f3.service.add_manual_course(con, {"name": "자료구조", "meetings": [{"weekday": soon().weekday(), "periods": [2]}]}, semester=term)

    f5 = exams.f5
    with f5.store.connect() as con:
        exam = f5.service.add_exam(con, {"courseId": COURSE["id"], "type": "quiz", "date": soon(8).isoformat(), "time": "13:00", "scopeNote": "1~5장"},
                                   eclass_data.load_all_courses)
        f5.service.create_plan(con, exam["id"], {"totalPages": 60}, get_courses=eclass_data.load_all_courses)

    for folder, build, more in ((scholarship.f11, "build_req", {"kind": "notice", "is_result": False}), (activity.f12, "build_info", {})):
        package = folder.__package__
        collect = __import__(f"{package}.collect", fromlist=["collect"])
        row = {"id": "www:1", "source": "jnu_notice" if folder is activity.f12 else "jnu_scholarship", "source_name": "학교", "unit_key": None,
               "title": "[모집] 겨울 장학생 선발" if folder is scholarship.f11 else "[모집공고] 창업 경진대회 참가자 모집", "url": "https://www.jnu.ac.kr/1",
               "posted_at": today.isoformat(), "writer": "학생과", "category": None, "body": f"신청기간: {today} ~ {day} 18:00", "attach_text": "",
               "attachments": [], "image_only": False, "content_hash": "x", "title_key": "x", "dup_of": None, "extract_ver": folder.C.EXTRACT_VERSION, **more}
        row[build.removeprefix("build_")] = getattr(collect, build)(row, None)
        with folder.store.connect() as con:
            folder.store.upsert_notice(con, row)

    with graduation.f2.store.connect() as con:
        graduation.f2.service.add_manual(con, {"name": "글쓰기", "credits": 3, "grade": "A+"}, set())


def main() -> None:
    sys.path[:0] = [str(BACKEND), str(BACKEND.parents[1] / "C0_Platform_agent")]
    from osenv import appdata
    appdata.apply(sys.argv[1])
    os.environ.pop("UNIVUS_DATA_ROOT")
    seed()
    from app import phone
    from phone.picks import PICKS
    now = datetime.now()
    since = now - timedelta(days=1)
    out = {name: phone._build(now, dict.fromkeys(picks, since))
           for name, picks in {"all": PICKS, "none": [], **{p: [p] for p in PICKS}}.items()}
    print(json.dumps(out, ensure_ascii=False))


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    off = dict.fromkeys(("F1_TASKS", "F6_TASKS", "F2_AUTOSYNC", "F11_AUTOSYNC", "F12_AUTOSYNC", "UNIVUS_UPDATE_CHECK", "UNIVUS_OCR", "C4_LLM"), "off")
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_DATA_DIR", "_STATE_DIR", "_DB"))}
    run = subprocess.run([sys.executable, __file__, str(tmp_path_factory.mktemp("앱 자료"))], capture_output=True, encoding="utf-8",
                         env={**env, **off, "PYTHONIOENCODING": "utf-8"}, timeout=120)
    assert run.returncode == 0, run.stderr[-3000:]
    assert "Traceback" not in run.stderr, run.stderr[-3000:]        # 자료 하나를 못 만들면 그것만 빼고 기록에 남긴다
    return json.loads(run.stdout)


def test_every_pick_has_its_data(built):
    items, keep, data = built["all"]
    day = soon().isoformat()
    assert keep == [] and set(data) == {"schedule", "assignments", "exams", "attendance", "posts", "scholarships", "opportunities", "graduation"}
    lesson, mine = [next(e for e in data["schedule"]["events"] if e["title"] == title) for title in ("자료구조", "치과")]
    assert lesson["kind"] == "class" and lesson["start"].startswith(day) and lesson["end"] > lesson["start"]
    assert {k: mine[k] for k in ("kind", "start", "memo")} == {"kind": "mine", "start": f"{day}T16:30", "memo": "신분증"}
    [task] = data["assignments"]["items"]
    assert (task["title"], task["course"], task["due"], task["type"]) == ("과제 3", "운영체제", f"{day}T23:59", "과제") and task["url"]
    assert data["assignments"]["checked"] == data["posts"]["checked"] == f"{date.today()}T04:02"
    [post] = data["posts"]["items"]
    assert (post["title"], post["course"], post["text"]) == ("휴강", "운영체제", "다음 주는 쉽니다")
    [exam] = [x for x in data["exams"]["items"] if x["title"] == "퀴즈"]
    assert (exam["course"], exam["date"], exam["time"], exam["scope"]) == ("운영체제", soon(8).isoformat(), "13:00", "1~5장")
    assert data["exams"]["days"] and data["exams"]["days"][0]["blocks"][0]["pages"]
    [course] = data["attendance"]["items"]
    assert course["title"] == "자료구조" and course["when"] and course["left"] >= 0 and course["level"] == "safe"
    [money], [contest] = data["scholarships"]["items"], data["opportunities"]["items"]
    assert money["deadline"].startswith(day) and money["url"] and contest["deadline"].startswith(day) and contest["type"]
    assert data["graduation"]["earned"] == 3 and data["graduation"]["verdict"]
    assert any(i["pick"] == "assignments" and i["ring"] for i in items)              # 마감 알림


def test_only_what_is_picked_leaves_the_features(built):
    assert built["none"] == [[], [], {}]
    everything = built["all"]
    for pick in set(built) - {"all", "none"}:
        items, _, data = built[pick]
        assert set(data) == {pick} & set(everything[2]) and all(i["pick"] == pick for i in items)
        assert data == {p: everything[2][p] for p in data}                           # 다른 것을 골랐는지에 따라 달라지지 않는다


if __name__ == "__main__":
    main()
