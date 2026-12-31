"""e클래스가 흔들릴 때 — 서버 오류 · 느린 응답 · 도중에 풀린 로그인 · 깨진 목록 파일 · 잘못 저장된 글. 받아 둔 것은 어떤 경우에도 지킨다
(2026-12-31). e클래스는 주소마다 답을 적어 둔 대역이다: 진짜 e클래스에도 학교 로그인 화면에도 접속하지 않는다."""
import json
import shutil
from contextlib import nullcontext
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from eclass import collect, feed, runner, service
from eclass import config as C

SSO = "https://sso.jnu.ac.kr/Idp/Login.aspx"
SOON = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d 23:59")
LATER = (datetime.now() + timedelta(days=9)).strftime("%Y-%m-%d 23:59")
OS, NET = "운영체제[1] (CSE1001)", "컴퓨터네트워크[2] (CSE1002)"
BUSY = [(502, "<h1>502 Bad Gateway</h1>"), (503, "점검 중"), (429, "too many"), TimeoutError("Timeout 60000ms exceeded.")]
BUSY_IDS = ["502", "503", "429", "timeout"]


def day(ago: int = 0) -> str:
    return (datetime.now() - timedelta(days=ago)).strftime("%Y-%m-%d")


class Answer:
    def __init__(self, url, status, body, headers=None):
        self.url, self.status = url, status
        self._body = body if isinstance(body, bytes) else body.encode()
        self.headers = {"content-type": "text/html; charset=utf-8", **(headers or {})}

    def text(self):
        return self._body.decode()

    def body(self):
        return self._body


class Window:
    """로그인된 요청 창구 하나 (Playwright APIRequestContext 대역)."""

    def __init__(self, site):
        self.site = site

    def get(self, url, max_redirects=None, timeout=None):
        return self.site.answer(url, timeout)

    def fetch(self, url, method="GET"):
        return self.site.answer(url)

    def dispose(self):
        pass


class Eclass:
    """주소마다 답을 적어 둔 e클래스. 답: 글자(200) · (상태, 본문[, 머리]) · 예외. 적어 두지 않은 주소는 404."""

    def __init__(self):
        self.pages: dict = {}
        self.asked: list[str] = []
        self.timeouts: dict = {}
        self.state = "ok"                   # 세션 확인의 답
        self.can_login = True
        self.logins = 0
        self.on_ask = lambda path: None     # 요청이 올 때마다 — 도중에 로그인이 풀리는 것 등을 흉내 낸다

    def answer(self, url, timeout=None):
        path = url.removeprefix(C.BASE_URL).replace("?lang=ko", "")
        self.asked.append(path)
        self.timeouts[path] = timeout
        self.on_ask(path)
        if self.state == "expired" and path not in ("", SSO):
            return Answer(url, 303, "", {"location": f"{C.BASE_URL}/login/index.php"})
        a = self.pages.get(path, (404, "없는 주소"))
        if isinstance(a, Exception):
            raise a
        return Answer(url, *(a if isinstance(a, tuple) else (200, a)))

    # -- 화면 만들기 -----------------------------------------------------
    def course(self, cid, name, *acts):
        """acts: (모듈, 번호, 이름)"""
        courses = self.pages.setdefault("courses", {})
        courses[cid] = name
        self.pages["/local/ubion/user/index.php"] = '<div class="course_lists">' + "".join(
            f'<a href="/course/view.php?id={i}">{n}</a>' for i, n in courses.items()) + "</div>"
        self.pages[f"/course/view.php?id={cid}"] = '<ul><li id="section-1">' + "".join(
            f'<div class="activity {m}" id="module-{i}"><a href="/mod/{m}/view.php?id={i}"><span class="instancename">{n}</span></a></div>'
            for m, i, n in acts) + "</li></ul>"

    def assignment(self, cmid, due, submitted=False, files=()):
        links = "".join(f'<a href="{f}">첨부</a>' for f in files)
        cls = ' class="submissionstatussubmitted"' if submitted else ""
        self.pages[f"/mod/assign/view.php?id={cmid}"] = (
            f'<div id="intro">과제 설명 {links}</div><div class="submissionstatustable"><table class="generaltable">'
            f'<tr><td>제출 여부</td><td{cls}>{"제출 완료" if submitted else "제출 안 함"}</td></tr>'
            f'<tr><td>종료 일시</td><td>{due}</td></tr></table></div>')

    def quiz(self, cmid, due):
        self.pages[f"/mod/quiz/view.php?id={cmid}"] = f'<div class="quizinfo"><p>종료 일시: {due}</p></div>'

    def calendar(self, *events):
        """events: (모듈, 번호, 이름, 과목, 날짜 글자)"""
        self.pages["/calendar/view.php?view=upcoming"] = "".join(
            f'<div class="event"><h3 class="referer"><a href="/mod/{m}/view.php?id={i}">{n}</a></h3>'
            f'<div class="course"><a href="#">{c}</a></div><div class="date">{d}</div></div>' for m, i, n, c, d in events)

    def board(self, cmid, *posts):
        """posts: (글 번호, 제목, 작성일)"""
        self.pages[f"/mod/ubboard/view.php?id={cmid}"] = "<table>" + "".join(
            f'<tr><td><a href="/mod/ubboard/article.php?id={cmid}&bwid={b}">{t}</a></td><td>{d}</td></tr>' for b, t, d in posts) + "</table>"

    def post(self, cmid, bwid, title, posted, text, files=()):
        links = "".join(f'<a href="{f}">첨부</a>' for f in files)
        self.pages[f"/mod/ubboard/article.php?id={cmid}&bwid={bwid}"] = (
            f'<div class="ubboard_view"><div class="subject"><h3>{title}</h3></div><div class="info"><span class="writer">교수</span>'
            f'<span class="date">{posted} 10:00</span></div><div class="content">{text}</div>{links}</div>')

    def file(self, path, body=b"%PDF-1.4"):
        self.pages[path] = (200, body, {"content-type": "application/pdf"})


@pytest.fixture
def site(db, state, tmp_path, monkeypatch):
    """과목 둘(과제 하나씩, 네트워크 과제는 냈다)과 공지 하나가 있는 e클래스."""
    import playwright.sync_api
    for p in C.DATA_DIR.iterdir():
        if p.is_dir():
            shutil.rmtree(p)
    s = Eclass()
    s.pages[""] = "첫 화면"
    s.pages[SSO] = "로그인 화면"
    s.course("101", OS, ("assign", "11", "1주차 과제"), ("ubboard", "190", "공지사항"))
    s.course("102", NET, ("assign", "21", "보고서"))
    s.assignment("11", SOON)
    s.assignment("21", LATER, submitted=True)
    s.calendar()
    s.board("190", ("1", "개강 안내", day(3)))
    s.post("190", "1", "개강 안내", day(3), "첫 수업 안내")
    (tmp_path / "login-record").touch()

    def reauthenticate(p):
        s.logins += 1
        if s.can_login:
            s.state = "ok"
        return s.can_login

    login = SimpleNamespace(STATE_FILE=tmp_path / "none", CRED_FILE=tmp_path / "login-record",
                            config=SimpleNamespace(use_browsers=lambda: None, SSO_LOGIN_URL=SSO), saved_state=lambda: None,
                            session_state=lambda req, timeout=0: s.state, session_ok=lambda req: s.state == "ok",
                            reauthenticate=reauthenticate)
    monkeypatch.setattr(collect, "_c3_login", lambda: login)
    monkeypatch.setattr(C, "REQUEST_INTERVAL", 0)
    p = SimpleNamespace(request=SimpleNamespace(new_context=lambda **kw: Window(s)))
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", lambda: nullcontext(p))
    return s


def sync(site) -> dict:
    site.asked.clear()
    return runner.run_once("button")


def ledger(db) -> dict:
    return {r["cmid"]: (r["due"], r["submitted"], r["description"], r["removed_at"] is not None) for r in db.execute("SELECT * FROM items")}


def manifest() -> dict:
    return json.loads(C.MANIFEST_FILE.read_text(encoding="utf-8"))


def post_file(key):
    return collect.abs_path(manifest()["posts"][key]["path"])


def files() -> dict:
    """수집기가 적는 JSON 의 내용 (갱신 시각은 빼고)."""
    out = {f.name: json.loads(f.read_text(encoding="utf-8")) for f in (C.COURSES_FILE, C.ASSIGNMENTS_FILE)}
    for a in out["assignments.json"]:
        a.pop("fetched_at")
    for c in out["courses.json"]:
        c.pop("read_at")
    return out


# ---------------------------------------------------------------- 서버 오류

@pytest.mark.parametrize("trouble", BUSY, ids=BUSY_IDS)
@pytest.mark.parametrize("page", ["/course/view.php?id=102", "/mod/assign/view.php?id=21", "/local/ubion/user/index.php",
                                  "/calendar/view.php?view=upcoming"], ids=["course", "assign", "list", "calendar"])
def test_server_error_keeps_everything_and_is_retried(site, db, page, trouble):
    """예전에는 오류 화면을 진짜 화면으로 읽었다 — 과목 화면이면 과제가 모두 '사라짐', 과제 화면이면 낸 과제가 '제출 안 함'."""
    assert sync(site)["exit_code"] == 0
    before, saved = ledger(db), files()
    good = site.pages[page]
    site.pages[page] = trouble
    rec = sync(site)
    assert rec["exit_code"] == C.EXIT_NETWORK and "https" not in rec["error"]
    assert ledger(db) == before and files() == saved
    site.pages[page] = good
    assert sync(site)["exit_code"] == 0 and ledger(db) == before


def test_one_page_that_stays_broken_does_not_stop_the_rest_for_good(site, db):
    """늘 오류인 화면 하나 — 처음에는 잠깐 멈춘 것으로 보고 다시 하고, 또 그러면 그 화면만 건너뛴다."""
    sync(site)
    before = ledger(db)
    site.pages["/mod/assign/view.php?id=21"] = (500, "error")
    site.calendar(("assign", "21", "보고서", NET, LATER))         # 캘린더 줄에는 제출 상태가 없다
    site.assignment("11", LATER)
    assert [sync(site)["exit_code"] for _ in range(2)] == [C.EXIT_NETWORK, 0]
    now = ledger(db)
    assert now["11"][0] == LATER                                      # 다른 과목은 새로 읽었다
    assert now["21"] == before["21"]                                  # 못 읽은 과제는 전에 읽은 그대로 (제출 완료)
    stamp = C.MANIFEST_FILE.stat().st_mtime_ns
    assert sync(site)["exit_code"] == 0 and C.MANIFEST_FILE.stat().st_mtime_ns == stamp      # 계속 세느라 목록을 고쳐 쓰지 않는다
    site.assignment("21", LATER, submitted=True)
    assert sync(site)["exit_code"] == 0 and manifest()["busy_pages"] == {}      # 다시 열리면 센 것을 지운다


def test_many_broken_pages_of_one_kind_cost_one_run(site, db):
    """화면마다 세면 고장 난 퀴즈가 일곱이면 수집이 일곱 번 이어 실패한다 — 그동안 새 과제가 하나도 안 보인다."""
    site.course("101", OS, ("assign", "11", "1주차 과제"), *(("quiz", str(30 + i), f"퀴즈 {i}") for i in range(7)))
    for i in range(7):
        site.pages[f"/mod/quiz/view.php?id={30 + i}"] = (500, "error")
    assert [sync(site)["exit_code"] for _ in range(2)] == [C.EXIT_NETWORK, 0]
    assert ledger(db)["11"][0] == SOON and list(manifest()["busy_pages"]) == ["/mod/quiz/view.php"]


def test_no_course_page_answers_is_retried_like_a_lost_connection(site, db):
    sync(site)
    before = ledger(db)
    site.pages["/course/view.php?id=101"] = site.pages["/course/view.php?id=102"] = (503, "점검 중")
    assert [sync(site)["exit_code"] for _ in range(3)] == [C.EXIT_NETWORK] * 3 and ledger(db) == before


@pytest.mark.parametrize("page", ["/course/view.php?id=102", "/mod/assign/view.php?id=21"], ids=["course", "assign"])
@pytest.mark.parametrize("answer", [(404, "없음"), (500, "error")], ids=["404", "500"])
def test_deleted_work_disappears_even_when_another_page_never_opens(site, db, page, answer):
    """닫힌 화면 하나가 늘 있어도 다른 과목에서 지워진 과제는 사라진다 — 예전에는 끝까지 남아 마감 알림까지 갔다."""
    site.course("101", OS, ("assign", "11", "1주차 과제"), ("assign", "12", "2주차 과제"))
    site.assignment("12", LATER)
    sync(site)
    before = ledger(db)
    site.pages[page] = answer
    while sync(site)["exit_code"]:
        pass
    assert ledger(db) == before
    site.course("101", OS, ("assign", "11", "1주차 과제"))              # 교수가 2주차 과제를 지웠다
    site.pages[page] = answer
    assert sync(site)["exit_code"] == 0
    now = ledger(db)
    assert now["12"][3] and not now["11"][3] and now["21"] == before["21"]


def test_moved_deadline_is_seen_while_the_assignment_page_does_not_open(site, db):
    """못 여는 과제는 전에 읽은 마감을 지킨다(나에게만 늦춰 준 마감은 과제 화면에만 있다). 그래도 캘린더의 날짜가 바뀌면 그 날짜를 쓴다."""
    site.calendar(("assign", "21", "보고서", NET, SOON))                 # 캘린더에는 모두의 마감, 과제 화면에는 나에게만 늦춰 준 마감
    sync(site)
    assert ledger(db)["21"][0] == LATER
    site.pages["/mod/assign/view.php?id=21"] = (404, "없음")
    assert sync(site)["exit_code"] == 0 and ledger(db)["21"][0] == LATER
    sooner = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d 23:59")
    site.calendar(("assign", "21", "보고서", NET, sooner))
    for _ in range(2):
        assert sync(site)["exit_code"] == 0
        due, submitted, _description, _removed = ledger(db)["21"]
        assert due == sooner and submitted                             # 낸 것은 낸 그대로


@pytest.mark.parametrize("status", [403, 404])
def test_a_page_that_is_not_open_to_me_loses_only_itself(site, db, status):
    sync(site)
    before = ledger(db)
    site.pages["/mod/assign/view.php?id=21"] = (status, "볼 수 없습니다")
    site.assignment("11", LATER)
    assert sync(site)["exit_code"] == 0
    now = ledger(db)
    assert now["21"] == before["21"] and now["11"][0] == LATER


@pytest.mark.parametrize("answer", [(404, "없음"), "<h1>e클래스 점검 안내</h1>"], ids=["404", "notice"])
def test_course_page_that_did_not_come_keeps_its_work(site, db, answer):
    sync(site)
    before, saved = ledger(db), files()["courses.json"]
    site.pages["/course/view.php?id=102"] = answer
    assert sync(site)["exit_code"] == 0
    assert ledger(db) == before
    assert files()["courses.json"] == saved                           # 활동 목록도 빈 목록으로 덮어쓰지 않는다


def test_no_course_page_at_all_is_an_error(site, db):
    sync(site)
    before, saved = ledger(db), files()
    site.pages["/course/view.php?id=101"] = site.pages["/course/view.php?id=102"] = (404, "없음")
    rec = sync(site)
    assert rec["exit_code"] == C.EXIT_ERROR and ledger(db) == before and files() == saved


def test_new_course_without_activities_is_not_an_error(site, db):
    """개강 직전의 빈 과목 — 전에도 활동이 없었으면 화면을 의심하지 않는다."""
    site.course("103", "새 과목[1] (CSE1003)")
    site.pages["/course/view.php?id=103"] = "<p>아직 아무것도 없습니다</p>"
    rec = sync(site)
    assert rec["exit_code"] == 0 and rec["counts"]["errors"] == 0 and rec["counts"]["courses"] == 3


# ---------------------------------------------------------------- 게시판 글

@pytest.mark.parametrize(("trouble", "code"), [*((t, C.EXIT_NETWORK) for t in BUSY), ((404, "없음"), 0), ("<h1>점검 안내</h1>", 0)],
                         ids=[*BUSY_IDS, "404", "notice"])
def test_post_that_did_not_open_is_not_saved_empty(site, db, trouble, code):
    """예전에는 빈 글로 저장하고 다시는 받지 않았다 — 휴강·시험 공지를 놓친다."""
    sync(site)
    site.board("190", ("2", "휴강 안내", day()), ("3", "과제 안내", day()), ("1", "개강 안내", day(3)))
    site.pages["/mod/ubboard/article.php?id=190&bwid=2"] = trouble
    site.post("190", "3", "과제 안내", day(), "과제 본문")
    assert sync(site)["exit_code"] == code
    assert "190:2" not in manifest()["posts"]
    if code == 0:
        assert "과제 본문" in post_file("190:3").read_text(encoding="utf-8")      # 뒤의 글은 그대로 받는다
    site.post("190", "2", "휴강 안내", day(), "다음 주 휴강")
    assert sync(site)["exit_code"] == 0
    assert "다음 주 휴강" in post_file("190:2").read_text(encoding="utf-8")


def old_post(key, title, text, path=None, posted=None):
    """예전 판이 저장해 둔 글 — 목록에 표시(posts_version)가 없다."""
    m = manifest()
    folder = C.DATA_DIR / OS / "게시판" / "공지사항"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / (path or f"{title}.md")
    f.write_text(f"# {title}\n\n- 작성일: {posted or day(40)}\n\n## 본문\n\n{text}\n", encoding="utf-8")
    m["posts"][key] = {"url": f"{C.BASE_URL}/mod/ubboard/article.php?id=190&bwid={key[4:]}", "path": collect.rel_path(f), "title": title,
                       "date": posted or day(40), "attachments": [], "attachment_keys": [], "fetched_at": "2026-10-01T12:00:00",
                       "course_id": "101", "course": OS, "cmid": "190", "activity": "공지사항", "post": title, "part": "boards"}
    m.pop("posts_version", None)
    collect.save_json(C.MANIFEST_FILE, m)
    return f


def test_post_saved_empty_by_an_older_version_is_read_once_more(site, db):
    sync(site)
    lost = old_post("190:5", "시험 안내", "")
    picture = old_post("190:6", "사진 공지", "")
    site.post("190", "5", "시험 안내", day(40), "기말고사 12월 14일")
    site.post("190", "6", "사진 공지", day(40), "")
    assert sync(site)["exit_code"] == 0
    assert "기말고사 12월 14일" in lost.read_text(encoding="utf-8") and picture.exists()
    sync(site)
    assert not [p for p in site.asked if "bwid=5" in p or "bwid=6" in p]      # 한 번만 — 원래 글자가 없는 글을 수집마다 다시 묻지 않는다


def test_two_posts_with_one_title_on_one_day_get_a_file_each(site, db):
    site.board("190", ("8", "공지", day(1)), ("7", "공지", day(1)))
    site.post("190", "7", "공지", day(1), "첫 번째 글")
    site.post("190", "8", "공지", day(1), "두 번째 글")
    sync(site)
    assert "첫 번째 글" in post_file("190:7").read_text(encoding="utf-8")
    assert "두 번째 글" in post_file("190:8").read_text(encoding="utf-8")
    assert post_file("190:8").name == f"{day(1)}_공지.md" and post_file("190:7").name == f"{day(1)}_공지_7.md"


def test_posts_that_share_one_file_heal_by_themselves(site, db):
    sync(site)
    other = post_file("190:1")
    shared = old_post("190:7", "공지", "두 번째 글", path="공지.md")
    old_post("190:8", "공지", "두 번째 글", path="공지.md")
    site.post("190", "7", "공지", day(40), "첫 번째 글")
    site.post("190", "8", "공지", day(40), "두 번째 글")
    assert sync(site)["exit_code"] == 0
    texts = {k: post_file(k).read_text(encoding="utf-8") for k in ("190:7", "190:8")}
    assert "첫 번째 글" in texts["190:7"] and "두 번째 글" in texts["190:8"]
    assert post_file("190:7") != post_file("190:8") and shared.exists() and post_file("190:1") == other      # 멀쩡한 글의 이름은 그대로


# ---------------------------------------------------------------- 받은 글 다시 읽기

def hours_pass(hours=7):
    """시간이 지난 것처럼 — 글을 읽은 시각을 앞으로 당긴다."""
    def earlier(at):
        return (datetime.fromisoformat(at) - timedelta(hours=hours)).isoformat(timespec="seconds")

    m = manifest()
    for p in m["posts"].values():
        p["fetched_at"] = earlier(p["fetched_at"])
    collect.save_json(C.MANIFEST_FILE, m)
    checked = C.DATA_DIR / "posts_checked.json"
    if checked.exists():
        collect.save_json(checked, {k: earlier(at) for k, at in json.loads(checked.read_text(encoding="utf-8")).items()})


def test_corrected_post_is_updated_without_a_new_alert(site, db):
    """교수가 같은 글에서 시험 날짜를 고쳤다 — 파일이 바뀌어 시험·출결이 읽고, '새 글' 알림은 다시 울리지 않는다."""
    from conftest import FakePush
    sync(site)
    site.board("190", ("2", "시험 안내", day()), ("1", "개강 안내", day(3)))
    site.post("190", "2", "시험 안내", day(), "중간고사 10월 20일")
    sync(site)
    push = FakePush()
    assert feed.deliver(db, push) == 1
    db.commit()
    f = post_file("190:2")
    hours_pass()
    site.post("190", "2", "시험 안내 (수정)", day(), "중간고사 10월 27일")
    assert sync(site)["counts"]["feedNew"] == 0
    assert post_file("190:2") == f and "10월 27일" in f.read_text(encoding="utf-8") and "10월 20일" not in f.read_text(encoding="utf-8")
    assert feed.deliver(db, push) == 0 and len(push.rows) == 1
    assert "10월 27일" in feed.detail(db, "post:190:2")["body"]


def test_unchanged_post_file_is_left_alone(site, db):
    sync(site)
    f = post_file("190:1")
    before = (f.stat().st_mtime_ns, f.read_bytes())
    hours_pass()
    assert sync(site)["exit_code"] == 0
    assert "/mod/ubboard/article.php?id=190&bwid=1" in site.asked
    assert (f.stat().st_mtime_ns, f.read_bytes()) == before


def test_second_look_without_changes_leaves_the_list_alone(site, db):
    """manifest.json 이 바뀌면 출결·강의자료·시험이 글을 전부 다시 훑는다 — 다시 읽었어도 달라진 글이 없으면 건드리지 않는다."""
    sync(site)
    hours_pass()
    before = (C.MANIFEST_FILE.stat().st_mtime_ns, C.MANIFEST_FILE.read_bytes())
    assert sync(site)["exit_code"] == 0
    assert "/mod/ubboard/article.php?id=190&bwid=1" in site.asked
    assert (C.MANIFEST_FILE.stat().st_mtime_ns, C.MANIFEST_FILE.read_bytes()) == before


@pytest.mark.parametrize("content", ["", "[]", '{"190:1": '])
def test_damaged_check_times_do_not_stop_the_run(site, db, content):
    sync(site)
    hours_pass()
    (C.DATA_DIR / "posts_checked.json").write_text(content, encoding="utf-8")
    assert sync(site)["exit_code"] == 0
    assert "/mod/ubboard/article.php?id=190&bwid=1" in site.asked


def test_only_recent_posts_are_read_again_oldest_check_first(site, db):
    posts = [(str(n), f"글 {n}", day(n)) for n in range(1, 20)]
    site.board("190", *posts)
    for b, t, d in posts:
        site.post("190", b, t, d, f"본문 {b}")
    sync(site)

    def again():
        sync(site)
        return [p.partition("bwid=")[2] for p in site.asked if "bwid=" in p]

    assert again() == []                                              # 방금 읽은 글은 다시 읽지 않는다
    hours_pass()
    first = again()
    hours_pass()
    second = again()
    assert len(first) == len(second) == 8                             # 수집 한 번에 여덟 개까지
    assert {*map(int, first), *map(int, second)} == {*range(1, 15)}    # 오래 안 본 것부터 돌아가며, 2주가 지난 글은 보지 않는다


@pytest.mark.parametrize("answer", [(404, "없음"), "<h1>점검 안내</h1>", '<div class="ubboard_view"></div>', (503, "점검 중"),
                                    ConnectionResetError("ECONNRESET")], ids=["404", "notice", "empty", "503", "cut"])
def test_saved_post_survives_a_bad_second_look(site, db, answer):
    sync(site)
    text = post_file("190:1").read_text(encoding="utf-8")
    hours_pass()
    site.pages["/mod/ubboard/article.php?id=190&bwid=1"] = answer
    assert sync(site)["exit_code"] == 0                               # 덤으로 하는 일이라 수집을 실패로 만들지 않는다
    assert post_file("190:1").read_text(encoding="utf-8") == text


# ---------------------------------------------------------------- 로그인

def test_login_that_ends_midway_is_renewed_and_the_run_goes_on(site, db):
    """예전에는 이미 읽은 과제까지 버리고 '로그인이 필요합니다'로 끝났다."""
    def expire(path):
        if path == "/mod/assign/view.php?id=21" and not site.logins:
            site.state = "expired"
    site.on_ask = expire
    assert sync(site)["exit_code"] == 0 and site.logins == 1
    assert set(ledger(db)) == {"11", "21"} and "190:1" in manifest()["posts"]
    assert site.asked.count("/mod/assign/view.php?id=11") == 1        # 앞서 읽은 화면은 다시 읽지 않는다


def test_login_is_renewed_only_once_per_run(site, db):
    def expire(path):
        if path.startswith(("/mod/assign", "/calendar")):
            site.state = "expired"
    site.on_ask = expire
    assert sync(site)["exit_code"] == C.EXIT_LOGIN and site.logins == 1


def test_one_page_that_always_asks_for_login_is_skipped(site, db):
    site.pages["/mod/assign/view.php?id=21"] = (303, "", {"location": f"{C.BASE_URL}/login/index.php"})
    assert sync(site)["exit_code"] == 0 and site.logins == 0
    assert set(ledger(db)) == {"11"}


@pytest.mark.parametrize("down", ["", SSO], ids=["eclass", "sso"])
def test_server_down_is_not_a_missing_login(site, db, down):
    """다시 로그인하지 못한 까닭이 서버라면 '로그인이 필요합니다'가 아니다 — 잠시 뒤 다시 한다."""
    site.state, site.can_login = "expired", False
    assert sync(site)["exit_code"] == C.EXIT_LOGIN
    site.pages[down] = (503, "점검 중")
    assert sync(site)["exit_code"] == C.EXIT_NETWORK


def test_slow_session_check_does_not_type_the_password(site, db):
    site.state = "unreachable"
    assert sync(site)["exit_code"] == C.EXIT_NETWORK and site.logins == 0


# ---------------------------------------------------------------- 깨진 목록 파일

def test_broken_manifest_goes_on_from_the_copy_of_the_last_run(site, db):
    site.course("101", OS, ("assign", "11", "1주차 과제"), ("ubboard", "190", "공지사항"), ("ubfile", "12", "강의자료"))
    site.pages["/mod/ubfile/view.php?id=12"] = '<a href="/pluginfile.php/1/week1.pdf">받기</a>'
    site.file("/pluginfile.php/1/week1.pdf")
    sync(site)
    assert sync(site)["exit_code"] == 0                               # 두 번째 수집이 시작할 때 사본을 남긴다
    broken = C.MANIFEST_FILE.read_bytes()[:200]
    C.MANIFEST_FILE.write_bytes(broken)
    assert sync(site)["exit_code"] == 0
    assert "/pluginfile.php/1/week1.pdf" not in site.asked            # 받아 둔 파일을 다시 받지 않는다
    assert set(manifest()["posts"]) == {"190:1"} and len(manifest()["files"]) == 1
    (kept,) = C.DATA_DIR.glob("manifest.broken-*.json")
    assert kept.read_bytes() == broken                                # 깨진 파일은 지우지 않고 이름을 붙여 둔다
    kept.unlink()


@pytest.mark.parametrize("content", [b"", b"\0" * 100, b"[]", b'{"files": {'], ids=["empty", "zeros", "list", "cut"])
def test_broken_manifest_without_a_copy_starts_over(site, db, content):
    C.MANIFEST_FILE.write_bytes(content)
    assert sync(site)["exit_code"] == 0
    assert set(manifest()["posts"]) == {"190:1"} and set(ledger(db)) == {"11", "21"}
    for p in C.DATA_DIR.glob("manifest.broken-*.json"):
        p.unlink()


# ---------------------------------------------------------------- 이름 · 큰 파일

LONG = "Deep Residual Learning for Image Recognition (He et al.) - read sections 1 to 4 before class and submit a one page summary"


def test_title_cut_at_a_space_does_not_stop_the_run(site, db):
    """80자에서 자른 끝이 공백인 활동 이름 — Windows 에서 그 자료 하나로 모든 수집이 멈췄다."""
    assert collect.sanitize(LONG).endswith(" ")
    site.course("101", OS, ("assign", "11", "1주차 과제"), ("ubfile", "12", LONG), ("ubboard", "190", f"공지 {LONG[:77]} 게시판"))
    site.pages["/mod/ubfile/view.php?id=12"] = '<a href="/pluginfile.php/1/week1.pdf">받기</a>'
    site.file("/pluginfile.php/1/week1.pdf")
    assert sync(site)["exit_code"] == 0
    (f,) = manifest()["files"].values()
    assert collect.abs_path(f["path"]).read_bytes() == b"%PDF-1.4" and post_file("190:1").exists()
    assert set(ledger(db)) == {"11", "21"}


def test_folder_names_that_exist_today_do_not_change():
    for name in ("운영체제[1] (CSE1001)", "공지사항", " 앞뒤 공백. ", "a" * 200, LONG[:79], ""):
        assert collect.folder_name(name) == collect.sanitize(name)


def test_long_file_name_keeps_its_extension():
    base = C.BASE_URL + "/pluginfile.php/1/"
    name = collect.filename_of(base + "가" * 90 + ".pdf")
    assert len(name) == 80 and name.endswith("가.pdf")
    assert collect.filename_of(base + "week1.pdf") == "week1.pdf"
    assert collect.filename_of(base + "b" * 76 + ".pdf") == "b" * 76 + ".pdf"      # 여든 자까지는 예전 이름 그대로


def test_downloaded_file_with_a_cut_name_gets_its_extension_back(site, db):
    """예전에 확장자까지 잘려 저장된 파일은 자료 화면에 보이지 않았다 — 다시 받지 않고 이름만 고친다."""
    path = "/pluginfile.php/1/" + "b" * 90 + ".pdf"
    site.course("101", OS, ("ubfile", "12", "강의자료"))
    site.pages["/mod/ubfile/view.php?id=12"] = f'<a href="{path}">받기</a>'
    kept = C.DATA_DIR / OS / "강의자료" / ("b" * 80)
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"old")
    collect.save_json(C.MANIFEST_FILE, {"files": {path: {"url": C.BASE_URL + path, "path": collect.rel_path(kept), "uploaded_at": None}}, "posts": {}})
    assert sync(site)["exit_code"] == 0 and path not in site.asked
    (f,) = kept.parent.iterdir()
    assert f.name == "b" * 76 + ".pdf" and f.read_bytes() == b"old"
    assert manifest()["files"][path]["path"] == collect.rel_path(f)


def test_file_error_is_not_a_network_error():
    assert not collect.is_network_error(FileNotFoundError(2, "No such file or directory"))      # 이름에 'enotfound' 가 들어 있다
    assert not collect.is_network_error(PermissionError(13, "Permission denied"))
    assert collect.is_network_error(ConnectionResetError(10054, "reset"))


def test_one_bad_file_does_not_stop_the_others(site, db, monkeypatch):
    site.course("101", OS, ("ubfile", "12", "강의자료"))
    site.pages["/mod/ubfile/view.php?id=12"] = "".join(f'<a href="/pluginfile.php/1/{n}.pdf">받기</a>' for n in "abc")
    for n in "abc":
        site.file(f"/pluginfile.php/1/{n}.pdf")
    real = collect.Sync.fetch_file

    def fetch(self, url, dest, meta):
        if url.endswith("/b.pdf"):
            raise OSError(22, "Invalid argument")
        return real(self, url, dest, meta)
    monkeypatch.setattr(collect.Sync, "fetch_file", fetch)
    rec = sync(site)
    assert rec["exit_code"] == 0 and rec["counts"]["errors"] == 1
    assert {p.rpartition("/")[2] for p in manifest()["files"]} == {"a.pdf", "c.pdf"}


def test_only_downloads_get_the_long_timeout(site, db):
    site.course("101", OS, ("ubfile", "12", "강의자료"))
    site.pages["/mod/ubfile/view.php?id=12"] = '<a href="/pluginfile.php/1/week1.pdf">받기</a>'
    site.file("/pluginfile.php/1/week1.pdf")
    sync(site)
    slow = {p for p, t in site.timeouts.items() if t}
    assert slow == {"/pluginfile.php/1/week1.pdf"} and site.timeouts["/pluginfile.php/1/week1.pdf"] >= 5 * 60 * 1000


# ---------------------------------------------------------------- 마감 먼저

@pytest.mark.parametrize("page", ["/mod/ubfile/view.php?id=12", "/mod/ubboard/view.php?id=190"], ids=["files", "board"])
def test_deadlines_are_kept_when_the_files_fail(site, db, page):
    """파일이 많은 첫 수집은 오래 걸린다 — 도중에 끊겨도 마감은 이미 적혀 있어 앱이 보여 준다."""
    site.course("101", OS, ("ubfile", "12", "강의자료"), ("ubboard", "190", "공지사항"), ("assign", "11", "1주차 과제"))
    site.pages["/mod/ubfile/view.php?id=12"] = '<a href="/pluginfile.php/1/week1.pdf">받기</a>'
    site.pages[page] = (503, "점검 중")
    assert sync(site)["exit_code"] == C.EXIT_NETWORK and not ledger(db)
    service.ensure_reconciled(db)                                     # 화면이 부르는 안전망
    assert {k: v[0] for k, v in ledger(db).items()} == {"11": SOON, "21": LATER}


def test_assignment_files_are_added_after_the_deadlines(site, db):
    site.assignment("11", SOON, files=["/pluginfile.php/2/guide.pdf"])
    site.file("/pluginfile.php/2/guide.pdf")
    first_saved = []
    real = collect.Sync.write_deadlines

    def write(self, events):
        first_saved.append(list(site.asked))
        return real(self, events)
    collect.Sync.write_deadlines = write
    try:
        assert sync(site)["exit_code"] == 0
    finally:
        collect.Sync.write_deadlines = real
    assert "/pluginfile.php/2/guide.pdf" not in first_saved[0]
    (a,) = [x for x in files()["assignments.json"] if x["cmid"] == "11"]
    assert collect.abs_path(a["attachments"][0]).name == "guide.pdf"
    assert json.loads(db.execute("SELECT attachments FROM items WHERE cmid = '11'").fetchone()[0])
    sync(site)
    (a,) = [x for x in files()["assignments.json"] if x["cmid"] == "11"]
    assert a["attachments"] and site.asked.count("/pluginfile.php/2/guide.pdf") == 0


# ---------------------------------------------------------------- 첫 수집과 알림

def test_first_sync_in_two_halves_brings_no_alerts(site, db):
    """첫 수집이 도중에 끊기고 다음 수집이 마저 끝낸다. 그 내내 앱은 상태를 묻는다 — 옛 글은 하나도 알리지 않고, 그 뒤의 새 글만 알린다."""
    from conftest import FakePush
    from eclass import api
    push = FakePush()
    old = [(str(n), f"글 {n}", day(n)) for n in range(1, 9)]
    site.board("190", *old)
    for b, t, d in old:
        site.post("190", b, t, d, "본문")
    site.pages["/mod/ubboard/article.php?id=190&bwid=5"] = (503, "점검 중")
    site.on_ask = lambda path: api.deliver(push)
    assert sync(site)["exit_code"] == C.EXIT_NETWORK
    site.post("190", "5", "글 5", day(5), "본문")
    assert sync(site)["exit_code"] == 0
    api.deliver(push)
    assert len(manifest()["posts"]) == 8 and not push.rows
    site.board("190", ("9", "휴강 안내", day()), *old)
    site.post("190", "9", "휴강 안내", day(), "다음 주 휴강")
    assert sync(site)["exit_code"] == 0
    api.deliver(push)
    assert [r["title"] for r in push.rows.values()] == ["공지 · 운영체제 · 휴강 안내"]
