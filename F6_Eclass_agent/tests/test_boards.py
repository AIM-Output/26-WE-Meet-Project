"""공지마다 게시판을 새로 만드는 과목 — 게시판 이름과 설명을 공지로 읽는다 (F6-R74~R77, 2026-12-31).
화면 모양은 2026-12-31 에 실제 과목에서 본 것을 그대로 따랐다(이름과 내용은 지어낸 것)."""
import json
import sqlite3
from datetime import datetime, timedelta

import pytest
from bs4 import BeautifulSoup
from conftest import FakePush
from test_server_errors import OS, day, hours_pass, manifest, post_file, site, sync  # noqa: F401 — site 는 fixture

from eclass import boards, collect, feed, store
from eclass import config as C

COURSE = "/course/view.php?id=101"
PROF, TA, STUDENT = "김하늘", "이바다", "박구름"
STAFF_BOX = (f'<div class="professor-info"><div class="media-body"><h4 class="media-heading">{PROF}<sub>교수님</sub> </h4><ul class="prof_menus">'
             '<li><a class="prof prof_message" href="#">쪽지</a></li><li class="dropdown"><a class="dropdown-toggle" href="#">수업조교</a>'
             f'<ul class="dropdown-menu"><li><a href="#"><img src="face.png"/>{TA}</a></li></ul></li></ul></div></div>')


def soup(html):
    return BeautifulSoup(html, "html.parser")


def board_page(text=None, *posts, write=True):
    """게시판 화면. posts: (주소의 글 번호, 제목, 작성자, 작성일)"""
    rows = "".join(f'<tr><td>1</td><td><a href="/mod/ubboard/article.php?id=1&bwid={b}">{t}</a></td><td>{w}</td><td>{d}</td><td>3</td></tr>'
                   for b, t, w, d in posts) or '<tr><td colspan="5">등록된 게시물이 없습니다.</td></tr>'
    return ('<div class="ubboard_list">' + (f'<div class="box generalbox"><div class="no-overflow">{text}</div></div>' if text is not None else "")
            + '<table class="ubboard_table"><colgroup><col class="number"/><col/><col class="writer"/><col class="date"/><col class="hit"/></colgroup>'
            f'<tbody>{rows}</tbody></table><div class="ubboard_footer"><div class="button_area"><a href="view.php?id=1">목록</a>'
            + ('<a href="https://sel.jnu.ac.kr/mod/ubboard/write.php?id=1">쓰기</a>' if write else "") + "</div></div></div>")


def make(site, *items, staff=True):
    """과목 101 의 게시판들 — items: (번호, 이름, 게시판 화면)"""
    site.course("101", OS, ("assign", "11", "1주차 과제"), ("ubboard", "190", "공지사항"), *(("ubboard", i, n) for i, n, _ in items))
    if staff:
        site.pages[COURSE] += STAFF_BOX
    for i, _, page in items:
        site.pages[f"/mod/ubboard/view.php?id={i}"] = page


def opened(site):
    return [p.partition("id=")[2] for p in site.asked if p.startswith("/mod/ubboard/view.php")]


def named(cmid):
    return manifest()["posts"].get(f"{cmid}:board")


def read_before(hours):
    """지난 수집이 과목 화면을 읽은 때를 앞으로 당긴다."""
    courses = json.loads(C.COURSES_FILE.read_text(encoding="utf-8"))
    for c in courses:
        c["read_at"] = (datetime.now() - timedelta(hours=hours)).isoformat(timespec="seconds")
    collect.save_json(C.COURSES_FILE, courses)


# ---------------------------------------------------------------- 이름으로 가르기

@pytest.mark.parametrize("name", ["공지사항", "공지", "수업 공지사항", "2분반 공지", "[중요] 공지사항", "Notice", "Announcements", "2026-2학기 공지"])
def test_notice_boards_are_read_whole_and_their_name_says_nothing(name):
    assert boards.sort_of(name) == ("all", False, False) and not boards.is_files(name)


@pytest.mark.parametrize("name", ["자료실", "강의자료", "강의자료실 (2분반)", "11월 5일 강의자료", "보강 자료실", "Course Materials"])
def test_file_boards_are_read_whole(name):
    assert boards.sort_of(name) == ("all", False, False) and boards.is_files(name)


@pytest.mark.parametrize("name", [
    "강의실 변경 알림 (3호관 101호로 변경됨)", "1, 2 주차 수업은 동영상 수업으로 대체", "15일 부터는 정상 대면 수업 진행함", "중간고사 (10월 20일)",
    "11월 5일 휴강 안내 (수업 없음)", "11월 19일 수업 휴강합니다.", "12월 3일 휴강 (보강주 수업 진행)", "내일 휴강", "과제 제출 기한 연장",
    "12월 8일 수업은 동영상으로 진행합니다. 수업에 나오지 마세요.", "기말 성적 (100점으로 환산됨)", "종강", "출석 확인 바랍니다",
    "발표회 연기", "No class on Oct 20", "Class canceled"])
def test_a_name_that_tells_something_is_a_notice(name):
    assert boards.sort_of(name) == ("staff", True, False)


@pytest.mark.parametrize("name", ["중간고사 성적", "과제 1", "프로젝트", "발표 순서", "정보강의실 사용", "연휴 강의 영상", "연기 실습", "Midterm exam"])
def test_other_names_are_a_notice_only_with_a_description(name):
    assert boards.sort_of(name) == ("staff", None, False)


@pytest.mark.parametrize("name", ["안내사항", "알림방", "게시판", "3분반 게시판", "News"])
def test_plain_names_have_only_the_posts_of_the_staff(name):
    assert boards.sort_of(name) == ("staff", False, False)


@pytest.mark.parametrize("name", ["강좌 Q&A", "QnA", "질의응답", "질문과 답변", "익명 게시판", "자유게시판", "3주차 토론", "팀빌딩 게시판", "1조", "A조",
                                  "과제 제출", "레포트 제출 게시판", "건의함", "Team 3", "Discussion Forum"])
def test_boards_of_the_students_are_not_opened(name):
    assert boards.sort_of(name).posts == ""


def test_names_that_do_both():
    assert boards.sort_of("휴강 공지") == boards.sort_of("10월 20일 휴강 공지") == ("all", True, False)
    assert boards.sort_of("강의자료 변경 안내") == ("all", True, False)
    assert boards.sort_of("팀 발표 일정 안내") == ("staff", True, False)
    assert boards.sort_of("조별 발표자료") == ("all", False, True)              # 학생이 쓸 수 있으면 교수·조교 것만
    for name in ("Q&A 및 공지", "공지 / QnA", "공지사항 및 질의응답", "공지와 질문", "공지사항과 자유게시판"):
        assert boards.sort_of(name) == ("all", False, True), name            # 두 가지를 담는 곳일 뿐 — 설명이 있어도 공지가 아니다
    assert boards.sort_of("팀별 과제 공지") == ("all", None, True)
    assert boards.sort_of("학과 소식", "notice") == ("all", None, False)        # e클래스가 공지 종류로 만든 게시판
    assert boards.sort_of("함께 나누기", "qna").posts == ""


def test_reading_the_real_shape_of_the_pages():
    link = soup('<a href="#"><img class="activityicon" src="theme/image.php?image=course_format%2Fmod_icon%2Fubboard_notice"/>공지사항</a>').a
    assert boards.kind_of(link) == "notice" and boards.kind_of(soup('<a><img src="image.php?component=ubboard&image=icon"/></a>').a) == ""
    assert boards.staff_of(soup(STAFF_BOX)) == {PROF, TA}
    page = soup(board_page("<p>12월 <b>3일</b>\n 휴강</p><p><br></p>보강 주에 합니다.<img src='1.png'>", ("7", "글", STUDENT, day())))
    row = page.select_one("tbody tr")
    assert boards.writer_of(row, page) == STUDENT and boards.can_write(page)
    assert boards.text_of(boards.description_of(page)).splitlines() == [
        "12월 3일 휴강", "보강 주에 합니다.", "(사진이나 영상 1개가 있습니다 — e클래스에서 볼 수 있습니다)"]
    assert boards.description_of(soup(board_page())) is None
    with pytest.raises(LookupError):
        boards.description_of(soup("<h1>점검 안내</h1>"))


# ---------------------------------------------------------------- 수집

def test_every_board_named_like_a_notice_becomes_one(site, db):
    sync(site)
    make(site, ("501", "11월 5일 휴강 안내 (수업 없음)", board_page("<p>휴강합니다.</p>")), ("502", "강의실 변경 알림", board_page()),
         ("503", "중간고사 성적", board_page("<img src='/pluginfile.php/1/mod_ubboard/intro/a.png'>")), ("504", "과제 모음", board_page()),
         ("505", "강좌 Q&A", board_page("<p>질문하세요</p>")))
    out = sync(site)
    assert out["exit_code"] == 0 and out["counts"]["feedNew"] == 3
    assert opened(site) == ["190", "501", "502", "503", "504"]                  # 학생 게시판은 열지 않는다
    post = named("501")
    assert (post["title"], post["activity"], post["url"]) == (
        "11월 5일 휴강 안내 (수업 없음)", boards.NAMED, f"{C.BASE_URL}/mod/ubboard/view.php?id=501")
    text = post_file("501:board").read_text(encoding="utf-8")
    assert text.startswith("# 11월 5일 휴강 안내 (수업 없음)\n") and text.partition("## 본문\n")[2].strip() == "휴강합니다."
    assert "사진이나 영상 1개" in post_file("503:board").read_text(encoding="utf-8")
    assert not named("504") and not named("505")
    push = FakePush()
    assert feed.deliver(db, push) == 3
    titles = {r["title"] for r in push.rows.values()}
    assert "공지 · 운영체제 · 강의실 변경 알림" in titles
    (item,) = [i for i in feed.list_items(db)["items"] if i["id"] == "post:502:board"]
    assert (item["kind"], item["board"], item["excerpt"], item["isNew"]) == ("notice", boards.NAMED, "", True)


def test_boards_that_were_there_before_are_kept_without_an_alert(site, db):
    """이 기능이 없던 판에서 올라왔다 — 학기 내내 쌓인 게시판을 한꺼번에 알리지 않는다. 그 뒤에 생긴 것은 알린다."""
    make(site, ("501", "11월 5일 휴강 안내", board_page()), ("502", "강의실 변경 알림", board_page()))
    sync(site)
    m = manifest()
    for key in ("501:board", "502:board"):
        collect.abs_path(m["posts"].pop(key)["path"]).unlink()
    m.pop("old_boards")
    collect.save_json(C.MANIFEST_FILE, m)
    (C.DATA_DIR / "posts_checked.json").unlink()
    db.execute("DELETE FROM feed WHERE id LIKE '%:board'")
    db.commit()

    page = site.pages.pop("/mod/ubboard/view.php?id=502")                      # 처음 도는 수집에서 하나는 열리지 않았다
    make(site, ("501", "11월 5일 휴강 안내", board_page()), ("502", "강의실 변경 알림", (404, "없음")), ("503", "12월 3일 휴강", board_page()))
    sync(site)
    site.pages["/mod/ubboard/view.php?id=502"] = page
    sync(site)
    push = FakePush()
    assert feed.deliver(db, push) == 1
    assert [r["title"] for r in push.rows.values()] == ["공지 · 운영체제 · 12월 3일 휴강"]
    items = {i["title"]: i["read"] for i in feed.list_items(db)["items"] if i["id"].endswith(":board")}
    assert items == {"11월 5일 휴강 안내": True, "강의실 변경 알림": True, "12월 3일 휴강": False}


def test_only_what_the_professor_and_the_assistants_wrote(site, db):
    page = board_page("<p>발표 순서를 정합니다.</p>", ("5", "순서 확정", PROF, day()), ("6", "저희 조는 다음에 할게요", STUDENT, day()), ("7", "장소", TA, day()))
    make(site, ("501", "발표 순서", page), ("502", "안내사항", board_page(None, ("8", "교재 안내", PROF, day()), ("9", "교재 팝니다", STUDENT, day()))),
         ("503", "조별 발표자료", board_page(None, ("10", "양식", PROF, day()), ("11", "3조 발표자료", STUDENT, day()))))
    for cmid, bwid, title in (("1", "5", "순서 확정"), ("1", "7", "장소"), ("1", "8", "교재 안내"), ("1", "10", "양식")):
        site.post(cmid, bwid, title, day(), "본문")
    assert sync(site)["exit_code"] == 0
    assert {k for k in manifest()["posts"]} == {"190:1", "501:5", "501:7", "501:board", "502:8", "503:10"}
    assert not [p for p in site.asked if p.endswith(("bwid=6", "bwid=9", "bwid=11"))]
    saved = "\n".join(f.read_text(encoding="utf-8") for f in C.DATA_DIR.rglob("*") if f.suffix in (".md", ".json"))
    assert "다음에 할게요" not in saved and "교재 팝니다" not in saved and STUDENT not in saved
    assert PROF not in C.COURSES_FILE.read_text(encoding="utf-8")
    kinds = {i["title"]: i["kind"] for i in feed.list_items(db)["items"]}
    assert (kinds["교재 안내"], kinds["양식"], kinds["발표 순서"]) == ("notice", "board", "notice")


def test_an_assistant_who_is_not_on_the_course_page(site, db):
    """과목 화면에는 교수와 대표 조교만 나온다(2026-12-31 실측) — 학생이 쓸 수 없는 공지사항에 글을 올린 사람도 교수·조교다."""
    page = board_page(None, ("5", "순서 확정", "최노을", day()), ("6", "교재 팝니다", STUDENT, day()))
    make(site, ("501", "발표 순서", page), ("502", "자료실", board_page(None, ("7", "요약", STUDENT, day()))), staff=False)
    site.post("1", "5", "순서 확정", day(), "본문")
    site.post("1", "7", "요약", day(), "본문")
    sync(site)
    assert set(manifest()["posts"]) == {"190:1", "502:7"}                       # 학생도 쓰는 자료실의 글쓴이는 아직 누구인지 모른다
    for write in (True, False):
        site.pages["/mod/ubboard/view.php?id=190"] = board_page(None, ("1", "개강 안내", "최노을", day()), write=write)
        hours_pass()
        sync(site)
        assert ("501:5" in manifest()["posts"]) is not write
    assert "501:6" not in manifest()["posts"]


def test_files_in_the_description_are_kept(site, db):
    make(site, ("501", "보고서 양식 안내", board_page('<p>양식입니다. <a href="/pluginfile.php/1/mod_ubboard/intro/form.hwp">양식</a></p>')))
    site.file("/pluginfile.php/1/mod_ubboard/intro/form.hwp")
    sync(site)
    (path,) = named("501")["attachments"]
    assert collect.abs_path(path).name == "form.hwp" and collect.abs_path(path).exists()
    (item,) = [i for i in feed.list_items(db)["items"] if i["id"] == "post:501:board"]
    assert item["attachments"] == ["form.hwp"]


def test_two_boards_with_the_same_name(site, db):
    make(site, ("501", "휴강 안내", board_page("<p>11월 5일</p>")), ("502", "휴강 안내", board_page("<p>11월 19일</p>")))
    sync(site)
    assert "11월 5일" in post_file("501:board").read_text(encoding="utf-8") and "11월 19일" in post_file("502:board").read_text(encoding="utf-8")


def test_a_page_that_is_not_the_board_is_tried_again(site, db):
    make(site, ("501", "11월 5일 휴강 안내", "<h1>점검 안내</h1>"))
    assert sync(site)["exit_code"] == 0 and not named("501")
    make(site, ("501", "11월 5일 휴강 안내", board_page()))
    sync(site)
    assert named("501")


def test_nothing_is_read_when_the_staff_is_unknown(site, db):
    make(site, ("501", "안내사항", board_page(None, ("8", "교재 안내", PROF, day()))), staff=False)
    sync(site)
    assert opened(site) == ["190"] and set(manifest()["posts"]) == {"190:1"}


# ---------------------------------------------------------------- 다시 열기

def test_board_is_not_opened_every_time(site, db):
    make(site, ("501", "11월 5일 휴강 안내", board_page("<p>휴강</p>")), ("502", "과제 모음", board_page()))
    sync(site)
    before = C.MANIFEST_FILE.read_bytes()
    sync(site)
    assert opened(site) == ["190"]
    hours_pass()
    before = C.MANIFEST_FILE.read_bytes()
    sync(site)
    assert opened(site) == ["190", "501", "502"] and C.MANIFEST_FILE.read_bytes() == before      # 그대로면 목록도 그대로
    m = manifest()
    m["posts"]["501:board"].update(date="", about=day(20))
    collect.save_json(C.MANIFEST_FILE, m)
    hours_pass()
    sync(site)
    assert "501" not in opened(site)                                            # 오래된 것은 하루에 한 번
    hours_pass(18)
    sync(site)
    assert "501" in opened(site)


def test_changed_description_and_name_are_followed_without_a_new_alert(site, db):
    sync(site)
    make(site, ("501", "휴강 안내", board_page("<p>11월 5일 휴강합니다.</p>")))
    sync(site)
    push = FakePush()
    assert feed.deliver(db, push) == 1
    db.commit()
    hours_pass()
    make(site, ("501", "휴강 안내", board_page("<p>11월 6일 휴강합니다.</p>")))
    sync(site)
    assert "11월 6일" in post_file("501:board").read_text(encoding="utf-8")
    make(site, ("501", "휴강 취소 안내", board_page()))
    sync(site)                                                                  # 이름이 바뀌면 기다리지 않고 연다. 설명을 지웠으면 지운 대로
    text = post_file("501:board").read_text(encoding="utf-8")
    assert text.startswith("# 휴강 취소 안내\n") and "11월 6일" not in text
    assert feed.deliver(db, push) == 0
    assert feed.detail(db, "post:501:board")["title"] == "휴강 취소 안내"


def test_board_that_gets_posts_is_opened_every_time(site, db):
    make(site, ("501", "발표 일정 안내", board_page(None, ("5", "순서 확정", PROF, day()))))
    site.post("1", "5", "순서 확정", day(), "본문")
    sync(site)
    sync(site)
    assert "501" in opened(site)


def test_board_without_a_description_is_not_taken_for_a_broken_post(site, db):
    """예전 판이 비워 저장한 글을 찾아 다시 읽는 일(posts_version)이 설명 없는 게시판까지 글로 읽으려 하지 않는다."""
    make(site, ("501", "11월 5일 휴강 안내", board_page()))
    sync(site)
    m = manifest()
    m.pop("posts_version")
    collect.save_json(C.MANIFEST_FILE, m)
    sync(site)
    assert opened(site) == ["190"] and "recheck" not in named("501")


# ---------------------------------------------------------------- 올라온 날

def test_day_is_known_only_when_it_appeared_today(site, db):
    sync(site)
    make(site, ("501", "11월 5일 휴강 안내", board_page()))
    sync(site)
    assert (named("501")["date"], named("501")["about"]) == (day(), "")         # 오늘 앞서 본 과목 화면에는 없었다
    read_before(30)
    make(site, ("501", "11월 5일 휴강 안내", board_page()), ("502", "11월 19일 휴강 안내", board_page()))
    sync(site)
    assert (named("502")["date"], named("502")["about"]) == ("", day())         # 어제 만들었는지 오늘 만들었는지 모른다
    assert f"- 작성일: {day()} 무렵" in post_file("502:board").read_text(encoding="utf-8")
    items = {i["id"]: (i["postedAt"], i["postedAbout"]) for i in feed.list_items(db)["items"]}
    assert items["post:501:board"] == (f"{day()}T00:00:00", False) and items["post:502:board"] == (f"{day()}T00:00:00", True)


def test_day_is_guessed_from_what_was_made_later(site, db, monkeypatch):
    now = datetime(2026, 11, 20, 12, 0)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(collect, "datetime", Clock)
    m = {"files": {}, "posts": {}}
    for i, (cmid, at) in enumerate({"400": "2026-09-02T09:00:00", "520": "2026-11-06T10:00:00", "530": "2026-11-13T10:00:00",
                                    "540": "2025-10-01T10:00:00", "550": None, "": "2026-11-01T10:00:00"}.items()):
        m["files"][str(i)] = {"cmid": cmid, "uploaded_at": at}
    s = collect.Sync(None, m, True)
    s.semester = {"id": "2026-2", "label": ""}
    assert s._made_on({"id": "101"}, "501") == ("", "2026-11-06")               # 520 번 활동을 만들 때는 이미 있었다. 540 은 작년 과목에서 복사한 파일
    assert s._made_on({"id": "101"}, "535") == ("", "2026-11-20")
    s.before = {"101": {"read_at": "2026-11-09T08:00:00", "activities": []}}
    assert s._made_on({"id": "101"}, "501") == ("", "2026-11-13")               # 11월 9일에 본 화면에는 없었다 → 그보다 이른 것은 단서가 아니다
    s.before["101"]["activities"] = [{"cmid": "501"}]
    assert s._made_on({"id": "101"}, "501") == ("", "2026-11-06")


def test_notice_seen_today_stands_among_the_posts_of_today(site, db):
    """시각을 모르는 공지를 자정에 올라온 것으로 치면 그날 글의 맨 아래로 간다."""
    sync(site)
    at = f"{day()} 00:01"
    make(site, ("501", "11월 5일 휴강 안내", board_page()))
    site.board("190", ("2", "아침 공지", day()))
    site.post("190", "2", "아침 공지", day(), "본문")
    sync(site)
    m = manifest()
    m["posts"]["190:2"]["date"] = at
    collect.save_json(C.MANIFEST_FILE, m)
    feed.sync(db)
    assert [i["title"] for i in feed.list_items(db)["items"]][:2] == ["11월 5일 휴강 안내", "아침 공지"]


# ---------------------------------------------------------------- 예전 파일

def test_feed_of_an_older_version_gets_the_new_column(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    monkeypatch.setattr(C, "DB_PATH", path)
    con = sqlite3.connect(path)
    con.executescript(store.SCHEMA.replace("    about       INTEGER NOT NULL DEFAULT 0,\n", ""))
    con.execute("INSERT INTO feed (id, kind, title, posted_at, first_seen) VALUES ('post:1:1', 'notice', '글', '2026-10-01T10:00:00', '2026-10-01')")
    con.commit()
    con.close()
    for _ in range(2):
        store._initialized.discard(str(path))
        with store.connect() as con:
            assert feed.detail(con, "post:1:1")["postedAbout"] is False
