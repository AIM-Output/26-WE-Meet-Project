"""학기가 바뀔 때 (전역 결정 G8 · F6-R60~R65) — e클래스 목록이 통째로 새 학기로 넘어가도 지난 학기 과제·글은 남는다."""
import json
from datetime import datetime

import pytest
from conftest import COURSES, FakePush, assign, cal, write_data

from eclass import collect, feed, notify, reconcile, semesters, service
from eclass import config as C

FALL = {"id": "2026-2", "label": "2026년 2학기"}
WINTER = {"id": "2026-W", "label": "2026년 겨울학기"}
W_COURSE = [{"id": "90001", "name": "기초수학[1] (MAT1001)", "url": "https://sel.jnu.ac.kr/course/view.php?id=90001", "activities": []}]
DEC1 = datetime(2026, 12, 1, 12, 0)
DEC23 = datetime(2026, 12, 23, 12, 0)
DEC26 = datetime(2026, 12, 26, 12, 0)


def items(con):
    return {r["id"]: r for r in con.execute("SELECT * FROM items")}


def ids(out):
    return {a["id"] for a in out["items"]}


def fall(con, when=DEC1, **kw):
    """2학기 — 낸 과제 · 안 낸 과제(12/20 마감) · 아직 남은 과제(12/30 마감)."""
    write_data([assign(1, "2026-10-01 23:59", submitted="제출 완료"), assign(2, "2026-12-20 23:59"), assign(3, "2026-12-30 23:59", course=0)],
               stamp="2026-12-01 12:00", semester=FALL, **kw)
    return reconcile.apply(con, now=when)


def test_flip_keeps_last_semester(db, calendar):
    fall(db)
    write_data([], stamp="2026-12-23 12:00", courses=W_COURSE, semester=WINTER)
    assert reconcile.apply(db, now=DEC23)["removed"] == 0
    assert all(r["removed_at"] is None for r in items(db).values())
    out = service.list_assignments(db, now=DEC26)
    assert out["semester"] == "2026-W"
    assert ids(out) == {"dl:2", "dl:3"}                       # 지난 학기 것이라도 마감 전이거나 2주 안의 미제출은 함께 보인다
    assert all(a["carry"] and a["semester"] == "2026-2" and a["semesterName"] == "2학기" for a in out["items"])
    assert [(s["id"], s["current"], s["count"]) for s in out["semesters"]] == [("2026-W", True, 2), ("2026-2", False, 3)]
    assert ids(service.list_assignments(db, now=DEC26, semester="2026-2")) == {"dl:1", "dl:2", "dl:3"}
    assert ids(service.list_assignments(db, now=DEC26, semester="all")) == {"dl:1", "dl:2", "dl:3"}
    assert {e["id"] for e in service.calendar_events(db, DEC26)} == {"dl:1", "dl:2", "dl:3"}     # 캘린더에는 그대로 남는다
    # 두 주가 지나면 지난 마감은 이번 학기 화면에서 내려간다 — 2학기를 고르면 여전히 있다
    jan = service.list_assignments(db, now=datetime(2027, 1, 14, 9, 0))
    assert ids(jan) == set() and jan["counts"] == {"open": 0, "done": 0, "past": 0}


def test_item_i_checked_stays_in_view(db, calendar):
    """지난 학기 과제를 이번 화면에서 '내가 체크함' 하면 완료 탭에 남는다 — 바로 사라지면 되돌릴 수 없다 (F6-R64)."""
    fall(db)
    write_data([], stamp="2026-12-23 12:00", courses=W_COURSE, semester=WINTER)
    reconcile.apply(db, now=DEC23)
    a = service.patch(db, "dl:3", user_done=True, now=DEC26)
    assert a["done"] and a["carry"]
    out = service.list_assignments(db, now=DEC26, tab="done")
    assert ids(out) == {"dl:3"}                              # e클래스가 제출을 확인한 과제(dl:1)는 지난 학기에만
    assert out["counts"] == {"open": 0, "done": 1, "past": 1}


def test_summary_counts_this_term_only(db, calendar):
    fall(db)
    write_data([], stamp="2026-12-23 12:00", courses=W_COURSE, semester=WINTER)
    reconcile.apply(db, now=DEC23)
    s = service.summary(db, DEC26)
    assert s["counts"] == {"total": 2, "open": 1, "soon": 0, "overdue": 1, "new": 0}
    assert s["semester"] == "2026-W" and s["list"]["semester"] == "2026-W" and s["list"]["courses"] == 1
    assert s["list"]["label"] == "2026년 겨울학기"


def test_eclass_not_switched_yet_after_close(db, calendar):
    """종강 다음 날(12/22) — 학사일정은 계절학기인데 e클래스는 아직 2학기 과목을 보여 준다."""
    fall(db, when=datetime(2026, 12, 22, 9, 0))
    s = service.summary(db, datetime(2026, 12, 22, 9, 0))
    assert s["semester"] == "2026-W" and s["list"]["semester"] == "2026-2"
    assert {c["semester"] for c in service.courses(db)} == {"2026-2"}


def test_no_courses_at_all_after_flip(db, calendar):
    """계절학기를 안 듣는 학생 — 목록이 비어도 지난 학기는 남는다."""
    fall(db)
    write_data([], stamp="2026-12-23 12:00", courses=[], semester=WINTER)
    assert reconcile.apply(db, now=DEC23)["removed"] == 0
    assert service.courses(db) == []
    assert semesters.eclass_state(db)["semester"] == "2026-W" and semesters.eclass_state(db)["courses"] == 0


def test_dropped_course_in_the_same_semester_is_still_removed(db, calendar):
    fall(db)
    write_data([assign(1, "2026-10-01 23:59", submitted="제출 완료"), assign(2, "2026-12-20 23:59")], stamp="2026-12-02 12:00",
               courses=[COURSES[1]], semester=FALL)
    assert reconcile.apply(db, now=datetime(2026, 12, 2, 12, 0))["removed"] == 1      # 수강 취소 — 예전 그대로
    assert items(db)["dl:3"]["removed_at"]
    dropped = {c["id"]: c["dropped"] for c in service.all_courses(db)}
    assert dropped == {COURSES[0]["id"]: True, COURSES[1]["id"]: False}
    # 다시 담으면(목록에 돌아오면) 취소 표시를 푼다
    write_data([assign(3, "2026-12-30 23:59", course=0)], stamp="2026-12-03 12:00", semester=FALL)
    reconcile.apply(db, now=datetime(2026, 12, 3, 12, 0))
    assert not any(c["dropped"] for c in service.all_courses(db)) and items(db)["dl:3"]["removed_at"] is None


def test_past_course_still_visited_updates_and_removes(db, calendar):
    """끝난 뒤 2주 동안 함께 본 지난 학기 과목 — 늦은 제출이 반영되고, 교수가 지운 과제는 사라짐으로."""
    fall(db)
    past = [{**COURSES[1], "semester": "2026-2", "activities": [{"mod": "assign", "cmid": "2", "name": "과제2"}]}]
    write_data([assign(2, "2026-12-20 23:59", submitted="제출 완료")], stamp="2026-12-23 12:00", courses=W_COURSE, semester=WINTER, past=past)
    r = reconcile.apply(db, now=DEC23)
    got = items(db)
    assert got["dl:2"]["submitted"] == 1 and r["submitted"] == 1
    assert got["dl:1"]["removed_at"] and r["removed"] == 1        # 이 과목은 봤는데 과제 1 이 없다 → 삭제
    assert got["dl:3"]["removed_at"] is None                      # 과목 0 은 이번에 못 봤다 → 그대로
    acts = {c["id"]: c["activityCount"] for c in service.all_courses(db)}
    assert acts[COURSES[1]["id"]] == 1


def test_calendar_only_row_does_not_blank_a_past_course(db, calendar):
    """지난 학기 과목을 안 본 회차에 캘린더에만 남은 과제 — 정식 과목 이름·제출 상태를 지우지 않는다."""
    fall(db)
    row = {**cal(3, "2026-12-31 23:59", mod="assign", course=0), "course": "운영체제", "course_id": ""}
    write_data([], deadlines=[row], stamp="2026-12-23 12:00", courses=W_COURSE, semester=WINTER)
    reconcile.apply(db, now=DEC23)
    r = items(db)["dl:3"]
    assert (r["course"], r["course_id"], r["source"], r["status"]) == (COURSES[0]["name"], COURSES[0]["id"], "assign", "제출 안 함")
    assert (r["due"], r["prev_due"]) == ("2026-12-31 23:59", "2026-12-30 23:59")       # 마감이 바뀐 것은 받는다


def test_upgrade_restores_what_the_old_code_removed(db, calendar):
    """예전 코드가 학기가 넘어갈 때 전부 사라짐으로 돌려 놓은 원장 — 앱을 올리면 한 번 되돌린다. 알림은 없다."""
    fall(db)
    db.execute("UPDATE items SET removed_at = '2026-12-23T12:14:20' WHERE id IN ('dl:2', 'dl:3')")
    db.execute("UPDATE items SET removed_at = '2026-11-02T08:00:00' WHERE id = 'dl:1'")        # 교수가 학기 중에 지운 과제
    db.execute("DELETE FROM courses")
    db.execute("DELETE FROM meta WHERE key IN ('terms_version', 'eclass_semester', 'eclass_courses')")
    write_data([], stamp="2026-12-23 12:14", courses=W_COURSE)                                  # 예전 수집기는 학기 머리글을 안 적었다
    out = semesters.ensure(db, DEC26)
    assert out["restored"] == 2
    got = items(db)
    assert got["dl:2"]["removed_at"] is None and got["dl:3"]["removed_at"] is None and got["dl:1"]["removed_at"]
    assert semesters.ensure(db, DEC26) is None                                                  # 한 번만
    sem = {c["id"]: c["semester"] for c in service.all_courses(db)}
    assert sem == {COURSES[0]["id"]: "2026-2", COURSES[1]["id"]: "2026-2", "90001": "2026-W"}
    push = FakePush()
    notify.deliver(db, push, now=DEC26)
    assert not [k for k in push.rows if "new" in k]


def test_upgrade_in_mid_semester_restores_nothing(db, calendar):
    fall(db)
    db.execute("UPDATE items SET removed_at = '2026-11-02T08:00:00' WHERE id = 'dl:3'")
    db.execute("DELETE FROM courses")
    db.execute("DELETE FROM meta WHERE key = 'terms_version'")
    write_data([assign(1, "2026-10-01 23:59", submitted="제출 완료"), assign(2, "2026-12-20 23:59")], stamp="2026-12-01 12:00", courses=[COURSES[1]])
    assert semesters.ensure(db, DEC1)["restored"] == 0
    assert items(db)["dl:3"]["removed_at"]


def test_colors_survive_the_flip(db, calendar):
    fall(db)
    before = {c["id"]: c["color"] for c in service.courses(db)}
    write_data([], stamp="2026-12-23 12:00", courses=W_COURSE, semester=WINTER)
    reconcile.apply(db, now=DEC23)
    after = {c["id"]: c["color"] for c in service.all_courses(db)}
    assert all(after[k] == v for k, v in before.items())
    a = next(x for x in service.list_assignments(db, now=DEC26, semester="2026-2")["items"] if x["id"] == "dl:3")
    assert a["courseColor"] == before[COURSES[0]["id"]]


def test_semester_without_header(db, calendar):
    """머리글을 못 읽은 회차 — 아는 과목이면 그 학기, 전에 보던 과목이 하나도 없으면 다음 학기로 넘어간 것."""
    fall(db)
    assert semesters.list_semester(db, COURSES, None, datetime(2026, 12, 22)) == "2026-2"
    assert semesters.list_semester(db, W_COURSE, None, datetime(2026, 12, 20)) == "2026-W"      # 종강 전에 먼저 넘어갔다
    assert semesters.list_semester(db, W_COURSE, None, DEC26) == "2026-W"
    assert semesters.list_semester(db, [], WINTER, DEC26) == "2026-W"


def test_watch_last_semester_for_two_weeks(db, calendar):
    fall(db)
    names = lambda now: [c["id"] for c in semesters.watch(db, W_COURSE, WINTER, now)]     # noqa: E731
    both = [COURSES[0]["id"], COURSES[1]["id"]]
    assert names(DEC23) == both and names(datetime(2027, 1, 4, 23, 0)) == both            # 종강 12/21 + 14일 (성적 제출 마감)
    assert names(datetime(2027, 1, 5, 0, 0)) == []
    assert semesters.watch(db, COURSES, FALL, DEC1) == []                                  # 학기 중에는 지금 목록만
    assert semesters.watch(db, [COURSES[1]], FALL, DEC1) == []                             # 같은 학기인데 빠진 과목 = 수강 취소


# ---------------------------------------------------------------- 수집기

@pytest.fixture()
def sync_obj():
    return collect.Sync(object(), {"files": {}, "posts": {}}, dry=True)


def test_past_course_errors_do_not_block_this_term(sync_obj, monkeypatch):
    acts = {"5": {"mod": "assign", "cmid": "5", "name": "과제", "title": "과제", "url": "u"}}

    def find(c, course):
        if course["id"] == "bad":
            raise ValueError("화면을 못 읽음")
        return {} if course["id"] == "closed" else acts

    def assignment(self, course, act):
        if course["id"] == "soft":
            raise ValueError("과제 하나 실패")

    monkeypatch.setattr(collect, "find_activities", find)
    monkeypatch.setattr(collect.Sync, "collect_assignment", assignment)
    monkeypatch.setattr(collect.Sync, "collect_videos", lambda *a: None)
    past = [{"id": i, "name": i, "url": "u", "semester": "2026-2"} for i in ("bad", "soft", "closed", "ok")]
    sync_obj.visit_past(past, {"assign"})
    assert [c["id"] for c in sync_obj.past_index] == ["ok"]           # 끝까지 읽은 과목만 — 나머지는 원장이 건드리지 않는다
    assert sync_obj.stats["error"] == 0 and sync_obj.stats["past_error"] == 2


def test_past_course_network_error_keeps_what_was_collected(sync_obj, monkeypatch):
    seen = []

    def find(c, course):
        seen.append(course["id"])
        raise TimeoutError("Timeout 60000 exceeded")

    monkeypatch.setattr(collect, "find_activities", find)
    sync_obj.visit_past([{"id": "a", "name": "a", "url": "u"}, {"id": "b", "name": "b", "url": "u"}], {"assign"})
    assert seen == ["a"] and sync_obj.past_index == [] and sync_obj.stats["error"] == 0
    monkeypatch.setattr(collect, "find_activities", lambda c, course: (_ for _ in ()).throw(collect.SessionExpired("login")))
    with pytest.raises(collect.SessionExpired):
        sync_obj.visit_past([{"id": "a", "name": "a", "url": "u"}], {"assign"})


def test_course_list_header(monkeypatch):
    from bs4 import BeautifulSoup
    html = ('<div class="course_semester"><div class="well"><div class="current_year">2026년 겨울학기</div></div></div>'
            '<div class="course_lists"><table><tbody class="my-course-lists"></tbody></table></div>')

    class Page:
        def page(self, url):
            return BeautifulSoup(html, "html.parser")

    got = collect.find_courses(Page())
    assert list(got) == [] and got.semester == WINTER
    plain = collect.CourseList([1])
    assert plain.semester is None


# ---------------------------------------------------------------- 새 글·자료

def manifest(posts):
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    m = {"files": {}, "posts": {}}
    for i, (course, title, posted) in enumerate(posts):
        m["posts"][f"1:{i}"] = {"url": f"https://sel.jnu.ac.kr/mod/ubboard/article.php?id=1&bwid={i}", "path": f"data\\x\\{i}.md",
                                "title": title, "date": posted, "attachments": [], "fetched_at": posted.replace(" ", "T") + ":00",
                                "course_id": course["id"], "course": course["name"], "cmid": "1", "activity": "공지사항", "post": title}
    m["files"]["/1/mod_ubfile/content/0/w1.pdf"] = {
        "url": "u", "path": "data\\x\\수업자료\\w1.pdf", "size": 10, "downloaded_at": "2026-09-05T10:00:00", "uploaded_at": "2026-09-05T09:00:00",
        "course_id": COURSES[0]["id"], "course": COURSES[0]["name"], "cmid": "900", "activity": "수업자료"}
    C.MANIFEST_FILE.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")


def test_feed_follows_the_term(db, calendar):
    acts = [{"mod": "ubfile", "cmid": "900", "name": "수업자료"}]
    fall(db, courses=[{**COURSES[0], "activities": acts}, COURSES[1]])
    manifest([(COURSES[0], "9월 공지", "2026-09-10 10:00"), (COURSES[1], "성적 공고 안내", "2026-12-22 15:00")])
    feed.sync(db, DEC1, force=True)
    url = db.execute("SELECT url FROM feed WHERE kind = 'material'").fetchone()["url"]
    assert url.endswith("/mod/ubfile/view.php?id=900")
    write_data([], stamp="2026-12-23 12:00", courses=W_COURSE, semester=WINTER)
    reconcile.apply(db, now=DEC23)
    feed.sync(db, DEC23, force=True)
    assert db.execute("SELECT url FROM feed WHERE kind = 'material'").fetchone()["url"] == url      # 주소를 잃지 않는다
    now = feed.list_items(db, semester=None, now=DEC26)
    assert now["semester"] == "2026-W" and [(i["title"], i["carry"], i["semesterName"]) for i in now["items"]] == [("성적 공고 안내", True, "2학기")]
    assert now["counts"]["all"] == 1
    past = feed.list_items(db, semester="2026-2", now=DEC26)
    assert {i["title"] for i in past["items"]} == {"9월 공지", "성적 공고 안내", "w1.pdf"}
    db.execute("UPDATE feed SET read_at = NULL")
    assert feed.summary(db, DEC26) == {**feed.summary(db, DEC26), "total": 1, "unread": 1, "unreadNotices": 1}
    assert feed.mark_read(db, None, semester=None, now=DEC26) == 1                                  # '모두 읽음'은 보이는 것만
    assert db.execute("SELECT COUNT(*) FROM feed WHERE read_at IS NULL").fetchone()[0] == 2
