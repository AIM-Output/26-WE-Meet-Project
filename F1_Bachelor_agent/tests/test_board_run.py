"""게시판 하나를 도는 동안 생기는 일 — 안 열리는 글 · 점검 화면 · 끊긴 붙임 · 다시 볼 글 고르기 · 종료 코드 (2026-12-31)."""
import json
from datetime import date, datetime, timedelta

import pytest
import requests

from bachelor import config as C
from bachelor import extract, pipeline, schedule, service, store
from bachelor.sources import base, jnu_board, k2web
from bachelor.sources.base import FormatChanged, Http, NotOpen, SourceError
from bachelor.textutil import find_spans

from test_register_notify import P3

TODAY = date.today()
CFG = {"key": "jnu_notice", "name": "학교 학사 공지", "kind": "k2web", "base": "https://b.test", "site": "s", "board": "1",
       "category": "9", "categoryParam": "bbsOpenWrdSeq", "url": "https://b.test"}


def ymd(d):
    return f"{d:%Y.%m.%d}"


class Site:
    """K2Web 게시판 흉내 — 글 {번호: (제목, 본문, 붙임 이름)}. bad[번호] = 예외나 화면 글자. 페이지 하나에 per 개."""

    def __init__(self, posts, per=20):
        self.posts, self.per, self.bad, self.files, self.lost, self.opened = posts, per, {}, {}, 0, []
        self.pages_down = set()

    def soup(self, url):
        from bs4 import BeautifulSoup
        if "artclList" in url:
            page = int(url.split("page=")[1].split("&")[0])
            if page in self.pages_down:
                raise SourceError("접속 실패 (ReadTimeout): " + url)
            ids = sorted(self.posts, reverse=True)[(page - 1) * self.per:page * self.per]
            rows = "".join(f"<tr><td>{i}</td><td class='td-subject'><a href='/bbs/s/1/{i}/artclView.do'>{self.posts[i][0]}</a></td>"
                           f"<td class='td-date'>{ymd(TODAY)}</td></tr>" for i in ids)
            return BeautifulSoup(f"<table class='board-table'><tbody>{rows}</tbody></table>", "lxml")
        pid = int(url.split("/")[-2])
        self.opened.append(pid)
        if pid in self.bad:
            if isinstance(self.bad[pid], Exception):
                raise self.bad[pid]
            return BeautifulSoup(self.bad[pid], "lxml")
        title, body, att = self.posts[pid]
        link = f"<div class='view-file'><a href='/f/{att}/download.do'>{att}</a></div>" if att else ""
        return BeautifulSoup(f"<div class='view-info'><h2 class='view-title'>{title}</h2></div><div class='view-con'>{body}</div>{link}",
                             "lxml")

    def download(self, url, max_mb=0):
        got = self.files.get(url.split("/")[-2])
        if got is None:
            self.lost += 1
        return got


def notice(n):
    d = TODAY + timedelta(days=20 + n)
    return f"수강신청 {n}차 안내", f"<p>- 신청 기간: {d.year}. {d.month}. {d.day}. ~ {d.year}. {d.month}. {d.day}.</p>", None


@pytest.fixture()
def board(db, monkeypatch):
    monkeypatch.setattr(pipeline, "load_local_profile", lambda: P3)
    return Site({n: notice(n) for n in range(1, 13)})


def run(site, **kw):
    return pipeline.run_board(CFG, site, False, kw.pop("pages", 1), None)


def events(db):
    return {e["title"]: e["start"] for e in service.list_events(db, P3)}


def test_one_dead_post_does_not_stop_the_board(db, board):
    board.bad = {9: NotOpen("HTTP 403"), 5: SourceError("접속 실패 (ReadTimeout)")}
    st = run(board)
    assert st["posts"] == 10 and st["unread"] == 2 and len(events(db)) == 10
    board.bad = {}
    assert run(board)["new"] == 2 and len(events(db)) == 12                            # 다음 수집에서 마저 읽는다


def test_board_gives_up_when_posts_keep_failing(db, board):
    board.bad = {n: SourceError("접속 실패 (ReadTimeout)") for n in range(1, 11)}        # 두 글을 읽은 뒤 연결이 끊겼다
    with pytest.raises(SourceError):
        run(board)
    assert board.opened == [12, 11, 10, 9] and len(events(db)) == 2                     # 재시도까지 한 글 둘에서 그만둔다
    board.bad, board.opened = {n: NotOpen("HTTP 403") for n in range(1, 13)}, []
    with pytest.raises(NotOpen):
        run(board)
    assert len(board.opened) == C.MAX_REFUSED


def test_all_posts_dropped_is_a_failure(db, board):
    board.posts = {1: notice(1)}
    board.bad = {1: SourceError("접속 실패 (ReadTimeout)")}
    with pytest.raises(SourceError):
        run(board)
    board.bad = {1: NotOpen("HTTP 404")}                                                 # 지운 글 하나뿐이면 게시판 탓이 아니다
    assert run(board)["unread"] == 1


def test_maintenance_page_keeps_what_was_read(db, board):
    """'점검 중' 화면을 정상 응답으로 주는 날 — 뽑아 둔 일정이 지워졌다가 다음 날 '신규'로 돌아오지 않게."""
    run(board)
    before = events(db)
    board.bad = {12: "<h1>시스템 점검 중입니다</h1>", 11: "<h1>시스템 점검 중입니다</h1>"}
    st = run(board)
    assert st["removed"] == 0 and st["unread"] == 2 and events(db) == before


def test_second_list_page_failure_keeps_the_first(db, board):
    board.per, board.pages_down = 8, {2}
    assert run(board, pages=2)["posts"] == 8
    board.pages_down = {1}
    with pytest.raises(SourceError):
        run(board, pages=2)


@pytest.mark.parametrize("mod, table", [(k2web, "board-table"), (jnu_board, "board_list")])
def test_changed_row_markup_is_reported(mod, table):
    """목록 표는 있는데 글을 하나도 못 읽으면 '글 0건'이 아니라 형식 변경이다 — 빈 게시판은 그대로 0건."""
    from bs4 import BeautifulSoup

    class H:
        def __init__(self, rows):
            self.html = f"<table class='{table}'><tbody>{rows}</tbody></table>"

        def soup(self, url):
            return BeautifulSoup(self.html, "lxml")

    cfg = {**CFG, "list_path": "/l.aspx", "params": {}}
    assert mod.list_posts(cfg, H("<tr><td colspan='5'>등록된 글이 없습니다.</td></tr>"), 1) == []
    with pytest.raises(FormatChanged):
        mod.list_posts(cfg, H("<tr><td>1</td><td class='new-name'><a href='/x'>글</a></td><td>2026.12.31</td></tr>"), 1)


def test_recheck_goes_around_every_recent_post(db, board, monkeypatch):
    """고친 글을 다시 볼 때 날마다 새 글 8건만 보지 않는다 — 본 지 가장 오래된 것부터."""
    run(board)
    seen = set()
    for n in range(2):
        db.execute("UPDATE posts SET fetched_at = ? WHERE post_id IN (%s)" % ",".join(str(i) for i in seen or {0}),
                   (f"2999-01-0{n + 1}T00:00:00",))
        db.commit()
        board.opened = []
        assert run(board)["skipped"] == 12
        assert len(board.opened) == C.RECHECK_MAX
        seen |= set(board.opened)
    assert seen == set(board.posts)
    title, _body, _ = board.posts[1]                                                     # 가장 오래된 글이 고쳐졌다
    d = TODAY + timedelta(days=40)
    board.posts[1] = (title, f"<p>- 신청 기간: {d.year}. {d.month}. {d.day}.</p>", None)
    for _ in range(2):
        run(board)
    assert events(db)["수강신청 1차"] == d.isoformat()


def test_lost_attachment_is_read_again(db, board, monkeypatch):
    """붙임을 받다 끊겼으면 다 읽은 글로 치지 않는다 — 다음 수집에서 붙임의 날짜가 나온다."""
    d = TODAY + timedelta(days=30)
    text = f"1. 신청 기간: {d.year}. {d.month}. {d.day}."
    monkeypatch.setattr(pipeline, "_pdf_text", lambda data: data.decode("utf-8"))
    board.posts = {1: ("휴학 신청 안내", "<p>자세한 내용은 붙임 참조</p>", "휴학 안내.pdf")}
    assert run(board)["posts"] == 1 and events(db) == {}
    assert run(board)["posts"] == 0                                                      # 아직도 못 받는다 — 있던 것을 건드리지 않는다
    board.files["휴학 안내.pdf"] = text.encode("utf-8")
    assert run(board)["new"] == 1 and list(events(db).values()) == [d.isoformat()]
    # 규칙이 바뀌어 다시 읽는 날 붙임이 끊겨도 이미 읽은 일정은 남는다
    board.files.clear()
    monkeypatch.setattr(C, "EXTRACT_VERSION", C.EXTRACT_VERSION + 1)
    assert run(board)["unread"] == 1 and list(events(db).values()) == [d.isoformat()]


def test_download_retries_only_when_the_line_dropped(monkeypatch):
    monkeypatch.setattr(base.time, "sleep", lambda s: None)
    http, calls = Http(interval=0), []

    class R:
        def __init__(self, status=200, ctype="application/pdf", body=b"ok"):
            self.status_code, self.headers, self.body = status, {"content-type": ctype}, body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(str(self.status_code))

        def iter_content(self, n):
            yield self.body

    answers = []

    def get(url, **kw):
        calls.append(url)
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(http.s, "get", get)
    answers[:] = [requests.ConnectionError("끊김"), R()]
    assert http.download("u") == b"ok" and http.lost == 0 and len(calls) == 2
    calls.clear()
    answers[:] = [R(404)]
    assert http.download("u") is None and http.lost == 0 and len(calls) == 1             # 없는 파일 — 다시 받아도 같다
    answers[:] = [R(ctype="text/html; charset=utf-8")]
    assert http.download("u") is None and http.lost == 0
    answers[:] = [requests.ConnectionError("끊김"), R(503)]
    assert http.download("u") is None and http.lost == 1


# ── 종료 코드 · 그날 수집을 했는가 ─────────────────────────

@pytest.fixture()
def offline(db, monkeypatch):
    C.STATE_DIR.mkdir(parents=True, exist_ok=True)
    C.LAST_RUN_FILE.unlink(missing_ok=True)

    def down(*a, **k):
        raise SourceError("접속 실패 (ConnectionError)")

    monkeypatch.setattr(pipeline, "load_local_profile", lambda: {})                     # 소속을 아직 안 넣은 사람
    monkeypatch.setattr(pipeline, "ocr_engine", lambda: None)
    for name in ("run_table", "run_board"):
        monkeypatch.setattr(pipeline, name, down)
    db.commit()
    yield monkeypatch
    C.LAST_RUN_FILE.unlink(missing_ok=True)


def test_offline_is_a_full_failure_without_a_department(offline):
    """③·④ 는 소속이 없어 접속하지 않았다 — 나머지가 다 끊겼으면 '일부 실패(1)'가 아니라 전부 실패(4)다 → 예약 수집이 다시 한다."""
    assert pipeline.run() == 4
    assert schedule.decide(datetime.now())["run"] is True
    offline.setattr(pipeline, "run_table", lambda *a, **k: {"count": 1})
    assert pipeline.run() == 1
    assert schedule.decide(datetime.now())["run"] is False


def test_one_source_is_not_the_whole_day(offline):
    offline.setattr(pipeline, "run_table", lambda *a, **k: {"count": 1})
    offline.setattr(pipeline, "run_board", lambda *a, **k: {"count": 1})
    assert pipeline.run(keys=["jnu_calendar"], by="button") == 0
    assert schedule.decide(datetime.now())["run"] is True                                # 나머지 원천은 아직이다
    assert pipeline.run() == 0 and schedule.decide(datetime.now())["run"] is False
    assert pipeline.run(keys=["jnu_calendar"], by="button") == 0                          # 다 받은 뒤 하나만 더 받아도
    assert schedule.decide(datetime.now())["run"] is False                               # 그날 수집은 이미 했다
    last = json.loads(C.LAST_RUN_FILE.read_text(encoding="utf-8"))
    assert last["by"] == "button" and last["full"]["by"] == "manual"


def test_records_left_by_older_versions():
    slot = schedule.latest_slot(datetime.now()).isoformat(timespec="seconds")
    old = {"started_at": slot, "exit_code": 0, "by": "button"}
    assert schedule.ran_ok_since(datetime.fromisoformat(slot), {**old, "args": ["sync", "--by", "button"]})
    assert schedule.ran_ok_since(datetime.fromisoformat(slot), {**old, "args": ["sync", "--source", "jnu_calendar"]}) is None


# ── 날짜 읽기 ─────────────────────────────────────────────

def post(title, body, posted="2026-12-28"):
    return base.Post(post_id="1", title=title, url="https://x", posted_at=posted, writer="학사과", body=body)


def test_three_to_four_days_is_not_march_fourth():
    ctx = date(2026, 12, 28)
    assert find_spans("외국에서 송금 시 시간이 소요(3-4일)되므로", ctx) == []
    assert [s.start for s in find_spans("3월 4일", ctx)] == [date(2027, 3, 4)]
    assert [(s.start, s.end) for s in find_spans("2. 3-4일", ctx)] == [(date(2027, 2, 3), date(2027, 2, 4))]


def test_backwards_period_needs_a_look():
    cands = extract.from_post(post("휴학 신청 안내", "- 신청 기간: 2027. 1. 10. ~ 2027. 1. 3."), {})
    assert [(c.start, c.end) for c in cands] == [(date(2027, 1, 10), None)]
    assert cands[0].confidence < C.AUTO_THRESHOLD and "weekday_mismatch" in cands[0].flags
    cands = extract.from_post(post("휴학 신청 안내", "- 신청 기간: 2026. 12. 28. ~ 2026. 1. 8."), {})   # 해를 잘못 적은 연말 글
    assert (cands[0].start, cands[0].end) == (date(2026, 12, 28), date(2027, 1, 8))


def test_one_period_one_event():
    """이름 없는 줄('신청기간', '(미등록)')이 이름 있는 일정과 같은 기간이면 하나만 — 알림이 두 번 오지 않게."""
    body = "- 전과 신청: 2027. 1. 11.(월) 09:00 ~ 1. 13.(수) 17:00\n- 기간: 2027. 1. 11.(월) 09:00 ~ 1. 13.(수) 17:00"
    assert [c.title for c in extract.from_post(post("2027학년도 제1학기 전과 안내", body), {})] == ["전과 신청"]
    body = "- 기간: 2027. 1. 11.(월) 09:00 ~ 1. 13.(수) 17:00"
    assert len(extract.from_post(post("2027학년도 제1학기 전과 신청 안내", body), {})) == 1


def test_who_may_apply_is_not_an_event():
    body = "- 조기복학: 2027. 1. 4.(월) ~ 2. 5.(금)\n. 군휴학: 2027. 3. 22. 휴학 만료인 자부터\n. 군휴학: 2027. 3. 21. 휴학 만료인 자까지"
    assert [c.title for c in extract.from_post(post("휴학·복학 신청 안내", body), {})] == ["조기복학"]
