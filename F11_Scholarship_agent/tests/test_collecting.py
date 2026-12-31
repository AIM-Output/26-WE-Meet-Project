"""자동 수집이 접속 문제·게시판 고장·며칠 쉬었다 켠 때에도 공지를 놓치거나 망가뜨리지 않는가 (2026-12-31 배포 전 점검)."""
import io
import json
import zipfile
from datetime import date, datetime, timedelta

import pytest
import requests
from conftest import TODAY, add_notice

from scholarship import attachments, boards, collect, config as C, notify, runner, service, store
from scholarship.sources.base import FormatChanged, Http, Lost, Post, SourceError, plain_error
from scholarship.textutil import title_key

KEY = "jnu_scholarship"
BODY = "신청기간 : 2026. 12. 28. ~ 2027. 1. 6.\n지원자격 : 직전학기 평점평균 3.0 이상인 재학생"


class Board:
    """가짜 게시판 — posts 를 쪽마다 20건씩. broken 은 그 글 번호의 상세에서 낼 오류."""

    def __init__(self, posts, bodies=None, broken=None, files=None):
        self.posts, self.bodies, self.broken, self.files = posts, bodies or {}, broken or {}, files or {}
        self.pages = []

    def list_posts(self, cfg, http, pages):
        self.pages.append(pages)
        return [Post(native_id=str(n), title=t, url=f"https://example.invalid/{n}", posted_at=d) for n, t, d in self.posts[:pages * 20]]

    def fetch_detail(self, p, cfg, http):
        if p.native_id in self.broken:
            raise self.broken[p.native_id]
        p.body = self.bodies.get(p.native_id, "안내합니다.\n" + BODY)
        p.attachments = list(self.files.get(p.native_id, []))
        return p


class Net:
    offline = False
    count = 0

    def __init__(self, *a, files=None, **k):
        self.files = files or {}

    def download(self, url, max_mb=0):
        return self.files.get(url)


@pytest.fixture
def sync(monkeypatch):
    """run(게시판, 접속) → 종료 코드. 원천은 장학안내 하나만 읽는다."""
    from scholarship import sources
    from scholarship.sources import base
    logs = []
    monkeypatch.setattr(collect, "_log", logs.append)

    def run(board, net=None, keys=(KEY,), **kw):
        monkeypatch.setitem(sources.COLLECTORS, "jnu_board", board)
        monkeypatch.setattr(base, "Http", lambda: net or Net())
        return collect.run(list(keys), {}, **kw)

    run.logs = logs
    for f in (C.LAST_RUN_FILE, C.LOCK_FILE):
        f.unlink(missing_ok=True)
    return run


def stored():
    with store.connect() as con:
        return {r["id"]: dict(r) for r in con.execute("SELECT * FROM notices")}


def src():
    with store.connect() as con:
        return dict(store.source_rows(con)[KEY])


def today(n=0):
    return (date.today() - timedelta(days=n)).isoformat()


# ── 게시판이 고장 났을 때 ──────────────────────────────────────

def test_list_that_became_empty_is_a_failure(sync):
    assert sync(Board([(1, "[장학안내] 가나 장학생 선발", today(1))])) == 0
    assert sync(Board([])) == 4                                          # 모아 둔 글이 있는데 목록이 통째로 비었다
    assert "모양이 바뀐" in src()["last_error"]
    assert "www:1" in stored()


def test_empty_list_of_a_new_board_is_fine(sync):
    assert sync(Board([])) == 0


def test_every_post_failing_fails_the_board(sync):
    posts = [(n, f"[장학안내] 장학생 선발 {n}호", today(1)) for n in range(1, 5)]
    assert sync(Board(posts, broken={str(n): SourceError("HTTP 500: https://x") for n in range(1, 5)})) == 4
    assert src()["last_error"] == "글 4건을 하나도 받지 못했습니다"


def test_one_failing_post_does_not_fail_the_board(sync):
    posts = [(n, f"[장학안내] 장학생 선발 {n}호", today(1)) for n in range(1, 5)]
    assert sync(Board(posts, broken={"2": ValueError("bad")})) == 0
    assert sorted(stored()) == ["www:1", "www:3", "www:4"]


def test_board_stops_after_lost_connections(sync):
    posts = [(n, f"[장학안내] 장학생 선발 {n}호", today(1)) for n in range(1, 9)]
    board = Board(posts, broken={str(n): Lost("접속 실패 (ConnectTimeout): https://x") for n in range(2, 9)})
    assert sync(board) == 4
    assert "접속하지 못했습니다" in src()["last_error"] and "https" not in src()["last_error"]
    assert sum("상세 실패" in x for x in sync.logs) == C.MAX_LOST          # 나머지 글까지 하나하나 기다리지 않는다
    assert "www:1" in stored()                                           # 받은 것은 남는다


def test_post_that_cannot_be_stored_does_not_block_the_rest(sync):
    """PDF 에서 나온 짝 없는 서로게이트 하나가 그 게시판 전체를 매번 막던 것."""
    posts = [(n, f"[장학안내] 장학생 선발 {n}호", today(1)) for n in range(1, 4)]
    assert sync(Board(posts, bodies={"1": "수식 \ud835 이 있는 본문\n" + BODY})) == 0
    rows = stored()
    assert sorted(rows) == ["www:1", "www:2", "www:3"]
    assert "\ud835" not in rows["www:1"]["body"]


def test_blank_page_never_replaces_what_was_read(sync):
    posts = [(1, "[장학안내] 가나 장학생 선발", today(1))]
    sync(Board(posts))
    before = stored()["www:1"]
    assert sync(Board(posts, bodies={"1": ""})) == 0                     # '점검 중' 화면 — 200 인데 내용이 없다
    assert stored()["www:1"]["body"] == before["body"]


def test_all_pages_blank_means_the_site_changed(sync):
    posts = [(n, f"[장학안내] 장학생 선발 {n}호", today(1)) for n in (1, 2)]
    assert sync(Board(posts, bodies={"1": "", "2": " "})) == 4
    assert "모양이 바뀐" in src()["last_error"] and not stored()


def test_failed_attachment_keeps_the_text_read_before(sync):
    """다시 확인하다가 첨부 하나를 못 받았다고 '해당' + 마감이 '확인 필요'로 바뀌던 것."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"<w:p>{BODY.replace(chr(10), '</w:p><w:p>')}</w:p>")
    posts = [(1, "[장학안내] 가나 장학생 선발", today(1))]
    board = Board(posts, bodies={"1": "붙임 파일을 확인하세요."}, files={"1": [{"name": "공고.docx", "url": "f1"}]})
    sync(board, Net(files={"f1": buf.getvalue()}))
    first = stored()["www:1"]
    assert json.loads(first["req"])["period"]["end"] == "2027-01-06"
    sync(board, Net())                                                   # 이번에는 첨부가 안 받아진다
    again = stored()["www:1"]
    assert again["attach_text"] == first["attach_text"] and json.loads(again["req"])["period"]["end"] == "2027-01-06"
    assert json.loads(again["attachments"])[0]["read"] is True


# ── 며칠 만에 켰을 때 ─────────────────────────────────────────

def test_list_goes_back_to_the_last_collection(sync):
    old = [(n, f"[장학안내] 장학생 선발 {n}호", today(12)) for n in range(1, 11)]
    sync(Board(old))
    with store.connect() as con:
        store.put_source(con, KEY, last_ok_at=today(12) + "T18:00:00")
    posts = [(1000 - n, f"[장학안내] 새 장학생 선발 {n}호", today(n // 10)) for n in range(100)] + old       # 하루 10건씩 열흘
    board = Board(posts)
    assert sync(board) == 0
    assert board.pages[-1] > C.LIST_PAGES
    assert sum(1 for i in stored() if int(i.split(":")[1]) > 100) == 100


def test_quiet_board_reads_the_usual_pages(sync):
    posts = [(n, f"[장학안내] 장학생 선발 {n}호", today(n * 3)) for n in range(1, 11)]
    sync(Board(posts))
    board = Board(posts)
    sync(board)
    assert board.pages == [C.LIST_PAGES]


# ── 다시 시도 ───────────────────────────────────────────────

def last_run(started, code, results=None, **more):
    C.ensure_dirs()
    C.LAST_RUN_FILE.write_text(json.dumps({"started_at": started, "finished_at": started, "exit_code": code, "by": "schedule",
                                           "sources": results or {}, **more}), encoding="utf-8")


@pytest.fixture
def idle(monkeypatch):
    monkeypatch.setattr(runner, "_state", {"running": False, "started_at": None, "finished_at": None, "exit_code": None, "by": None})
    monkeypatch.setattr(runner, "_tries", {"slot": None, "n": 0})
    monkeypatch.setattr(runner, "_asked", {})
    monkeypatch.setattr(C, "pid_alive", lambda pid: False)
    started = []
    monkeypatch.setattr(runner, "start_sync", lambda keys=None, profile=None, by="button": started.append((keys, by)) or {})
    C.LOCK_FILE.unlink(missing_ok=True)
    yield started
    C.LAST_RUN_FILE.unlink(missing_ok=True)


NO = {"ok": False, "status": "error", "reason": "접속 실패"}
at = lambda h, m=0, d=9: datetime(2026, 10, d, h, m)     # noqa: E731


def test_offline_run_is_repeated_until_it_works(idle):
    last_run("2026-10-09T06:00:00", 4, {"a": NO, "b": NO}, offline=True)
    assert runner.plan(at(6, 20)) == (None, None)
    assert runner.plan(at(6, 31)) == ("retry", ["a", "b"])               # 예전에는 18시까지 아무것도 하지 않았다
    runner.maybe_autosync({}, at(6, 31))
    assert idle == [(["a", "b"], "retry")]
    assert runner.plan(at(6, 45)) == (None, None)                        # 두 번째는 1시간 뒤
    assert runner.plan(at(7, 1))[0] == "retry"
    for _ in range(9):
        runner.maybe_autosync({}, at(12))
    assert runner.plan(at(12))[0] == "retry"                             # 인터넷이 끊긴 것이면 횟수로 그만두지 않는다


def test_every_reason_is_accepted_by_the_command_line(monkeypatch):
    """앱이 붙이는 까닭을 명령줄이 모르면 수집이 뜨자마자 죽는다 — '다시 읽기'와 '학과를 바꿨을 때'가 그래서 한 번도 돌지 않을 뻔했다."""
    from scholarship import __main__ as cli
    monkeypatch.setattr(cli, "cmd_sync", lambda a: (a.by, a.source, a.college, a.dept))
    mine = {"college": "AI융합대학", "department": "인공지능학부"}
    for by in runner.BY:
        argv = runner._command(["my_dept"], mine, by)
        assert cli.main(argv[argv.index("sync"):]) == (by, ["my_dept"], "AI융합대학", "인공지능학부")


def test_only_lost_boards_are_retried_a_few_times(idle):
    last_run("2026-10-09T06:00:00", 2, {"a": {"ok": True}, "b": NO, "c": {**NO, "reason": "형식 변경 의심"}})
    assert runner.plan(at(6, 31)) == ("retry", ["b"])
    for _ in range(C.RETRY_MAX):
        runner.maybe_autosync({}, at(9))
    assert idle == [(["b"], "retry")] * C.RETRY_MAX
    assert runner.plan(at(12)) == (None, None)
    assert runner.plan(at(18, 1)) == ("schedule", None)


def test_partial_run_does_not_count_as_the_scheduled_one(idle):
    last_run("2026-10-09T18:01:00", 0, {"a": {"ok": True}}, full_started_at="2026-10-09T06:00:00")      # 18시 직후 원천 하나만 읽었다
    assert runner.plan(at(18, 2)) == ("schedule", None)
    assert runner.last_full() == "2026-10-09T06:00:00"


def test_partial_run_keeps_the_time_of_the_full_one(sync):
    sync(Board([]))
    assert json.loads(C.LAST_RUN_FILE.read_text(encoding="utf-8"))["full_started_at"] is None
    last_run("2026-10-09T06:00:00", 0)
    sync(Board([]), by="retry")
    assert runner.last_full() == "2026-10-09T06:00:00"


def test_run_that_stops_halfway_is_read_again(sync, idle, monkeypatch):
    def full_disk(con, results):
        raise OSError("디스크가 가득 찼습니다")
    monkeypatch.setattr(store, "count_failures", full_disk)
    with pytest.raises(OSError):
        sync(Board([(1, "근로장학생 모집", today())]), keys=())
    last = json.loads(C.LAST_RUN_FILE.read_text(encoding="utf-8"))
    assert last["exit_code"] == 4 and last["aborted"] is True            # 예전에는 읽은 곳이 다 성공이면 0(성공)으로 적었다
    assert last["full_started_at"] is None and not C.LOCK_FILE.exists()
    ended = datetime.fromisoformat(last["finished_at"])
    assert runner.plan(ended + timedelta(minutes=5)) == (None, None)
    by, keys = runner.plan(ended + timedelta(minutes=C.RETRY_AFTER_MIN + 1))
    assert by in ("retry", "schedule", "catchup") and keys is None       # 성공한 곳만 빼지 않고 전부 다시
    last_run("2026-10-09T06:00:00", 4, {"a": {"ok": True}}, aborted=True, full_started_at="2026-10-08T18:00:00")
    assert runner.plan(at(6, 20)) == (None, None) and runner.plan(at(6, 31)) == ("catchup", None)


# ── 바로 읽을 원천 ─────────────────────────────────────────

def test_new_department_is_read_right_away(idle, profile, monkeypatch):
    last_run("2026-10-09T06:00:00", 0, {"my_dept": {"ok": True}})
    homes = {"인공지능학부": "https://ai.example", "국어국문학과": "https://korean.example"}
    monkeypatch.setattr(service.registry, "homepage",
                        lambda level, p: {"homepage": homes[p["department"]], "listedAs": p["department"]} if level == "dept" else None)
    with store.connect() as con:
        for r in service.registry.resolve(profile, {}):
            store.put_source(con, r["key"], last_run_at="2026-10-09T06:00:00",
                             discovered=json.dumps({"homepage": homes["인공지능학부"]}) if r["kind"] == "profile_board" else None)
        asked = {}
        assert service.fresh_sources(con, profile, asked) == []
        changed = {**profile, "department": "국어국문학과"}
        assert service.fresh_sources(con, changed, asked) == ["my_dept"]
        assert service.fresh_sources(con, changed, asked) == []          # 한 번만 — 못 찾는 홈페이지를 1분마다 부르지 않는다
        con.execute("DELETE FROM sources WHERE key = 'jnu_notice'")
        assert service.fresh_sources(con, profile, {}) == ["jnu_notice"]  # 방금 켠 원천
    runner.maybe_autosync(changed, at(9), fresh=lambda asked: ["my_dept"])
    assert idle == [(["my_dept"], "profile")]


# ── 접속 (Http) ─────────────────────────────────────────────

def test_offline_is_noticed_after_two_servers(monkeypatch):
    http = Http(interval=0, retry_waits=(0, 0, 0))
    calls = []

    def get(url, **kw):
        calls.append(url)
        raise requests.ConnectionError("no route")

    monkeypatch.setattr(http.s, "get", get)
    for host in ("a", "b"):
        with pytest.raises(Lost):
            http.get(f"https://{host}.example/1")
    assert len(calls) == 8 and http.offline
    with pytest.raises(Lost):
        http.get("https://c.example/1")
    assert len(calls) == 9                                               # 끊긴 것을 알았으면 한 번만 묻는다


def test_attachment_is_asked_twice(monkeypatch):
    http = Http(interval=0, retry_waits=(0,))
    calls = []

    class Ok:
        status_code, headers = 200, {"content-type": "application/pdf"}

        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_content(self, n): return [b"%PDF"]

    def get(url, **kw):
        calls.append(url)
        if len(calls) == 1:
            raise requests.ConnectionError("reset")
        return Ok()

    monkeypatch.setattr(http.s, "get", get)
    assert http.download("https://a.example/f") == b"%PDF" and len(calls) == 2


def test_plain_errors_have_no_address():
    for e in (Lost("접속 실패 (ReadTimeout): https://www.jnu.ac.kr/x?y=1"), SourceError("HTTP 503: https://a.b"), FormatChanged("table.board_list"),
              ValueError("boom"), KeyError("x")):
        s = plain_error(e)
        assert "http" not in s and "Error" not in s and "table" not in s and len(s) > 8


def test_small_file_that_unpacks_huge_is_not_read(monkeypatch):
    monkeypatch.setattr(C, "MAX_UNPACKED_MB", 1)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"<w:p>" + b"a" * (3 << 20) + b"</w:p>")
    assert not attachments.read_text(buf.getvalue(), ".docx")


# ── 같은 제목의 글 ──────────────────────────────────────────

def add(con, nid, posted, body="", title="[장학안내] 국가근로장학생 추가모집 안내", **kw):
    add_notice(con, nid, title, body, posted=posted, **kw)
    con.execute("UPDATE notices SET first_seen = ? WHERE id = ?", (f"{posted}T09:00:00", nid))
    store.group(con, title_key(title))


def shown():
    with store.connect() as con:
        return {r["id"] for r in con.execute("SELECT id FROM notices WHERE dup_of IS NULL")}


P1, P2 = "신청기간 : 2026. 10. 1. ~ 2026. 10. 7.", "신청기간 : 2026. 10. 12. ~ 2026. 10. 20."


def test_second_round_is_shown_instead_of_the_closed_one():
    with store.connect() as con:
        add(con, "www:1", "2026-10-01", P1)
        store.put_state(con, "www:1", alerted_at="2026-10-01T09:00:00")
        add(con, "www:2", "2026-10-12", P2)
        assert store.state(con, "www:2") is None                         # 새 모집이므로 알림도 새로 간다
    assert shown() == {"www:2"}


def test_same_notice_on_another_board_stays_one():
    with store.connect() as con:
        add(con, "www:1", "2026-10-01", P1)
        add(con, "aisw:9", "2026-10-02", P1, source="my_dept")
    assert shown() == {"www:1"}


def test_copy_with_the_period_is_shown_without_a_second_alert():
    with store.connect() as con:
        add(con, "www:1", "2026-10-01", "붙임 참고")
        store.put_state(con, "www:1", alerted_at="2026-10-01T09:00:00")
        add(con, "aisw:9", "2026-10-01", P1, source="my_dept")
        assert store.state(con, "aisw:9")["alerted_at"] == "2026-10-01T09:00:00"
    assert shown() == {"aisw:9"}


def test_next_semester_notice_with_the_same_title_is_separate():
    with store.connect() as con:
        add(con, "www:1", "2026-03-02")
        add(con, "www:2", "2026-09-01")
    assert shown() == {"www:1", "www:2"}


def test_notice_i_am_applying_to_is_never_hidden():
    with store.connect() as con:
        add(con, "www:1", "2026-10-01", P1)
        store.put_state(con, "www:1", progress="approved")
        add(con, "www:2", "2026-10-12", P2)
    assert shown() == {"www:1", "www:2"}


def test_dismissed_notice_does_not_come_back_from_another_board():
    with store.connect() as con:
        add(con, "www:1", "2026-10-01", "붙임 참고")
        store.put_state(con, "www:1", progress="skipped")
        add(con, "aisw:9", "2026-10-01", P1, source="my_dept")
    assert shown() == {"www:1"}


# ── 알림 · 캘린더 · 고장 안내 ─────────────────────────────────

def alerts(con, profile, now):
    out = []
    notify.deliver(con, profile, lambda nid, ref, title, body, href: out.append((nid, title)), now)
    return out


def applying(con, marked="2026-10-02T10:00:00"):
    store.set_meta(con, "baseline_at", "2026-10-01T00:00:00")
    add_notice(con, "www:1", "[장학안내] 가나 장학생 선발", "신청기간 : 2026. 10. 1. ~ 2026. 10. 20.\n재학생")
    store.put_state(con, "www:1", progress="approved", progress_at=marked, alerted_at=marked)


def test_missed_deadline_alert_is_sent_when_the_app_opens(profile):
    with store.connect() as con:
        applying(con)
        assert alerts(con, profile, at(10, d=16)) == []
        late = alerts(con, profile, at(10, d=18))                        # D-3(17일)에는 앱을 켜지 않았다
        assert late == [("sch:dl:www:1:2026-10-20:d3", "장학 마감 D-2 · 가나 장학생 선발")]
        assert alerts(con, profile, at(11, d=18)) == []
        assert alerts(con, profile, at(10, d=20)) == [("sch:dl:www:1:2026-10-20:d1", "장학 마감 오늘 · 가나 장학생 선발")]
        assert alerts(con, profile, at(10, d=21)) == []


def test_marking_late_does_not_repeat_what_was_just_seen(profile):
    with store.connect() as con:
        applying(con, marked="2026-10-18T10:00:00")
        assert alerts(con, profile, at(11, d=18)) == []
        assert [t for _i, t in alerts(con, profile, at(10, d=19))] == ["장학 마감 D-1 · 가나 장학생 선발"]


def test_calendar_follows_a_changed_deadline():
    moved = []
    with store.connect() as con:
        add_notice(con, "www:1", "[장학안내] 가나 장학생 선발", "신청기간 : 2026. 10. 1. ~ 2026. 10. 12.")
        store.put_state(con, "www:1", calendar_id="7", progress="approved")
        add_notice(con, "www:1", "[장학안내] 가나 장학생 선발", "신청기간 : 2026. 10. 1. ~ 2026. 10. 26.")
        assert store.follow_deadlines(con, lambda *a: moved.append(a)) == 1
        assert moved == [("7", "2026-10-12", "2026-10-26")]
        assert store.follow_deadlines(con, lambda *a: moved.append(a)) == 0


def test_broken_board_is_told_once_until_it_recovers(profile):
    ok, bad = {"ok": True}, dict(NO)
    with store.connect() as con:
        store.set_meta(con, "baseline_at", "2026-10-01T00:00:00")
        for key in ("jnu_notice", KEY):
            store.put_source(con, key, last_run_at="2026-10-08T06:00:00")
        for _ in range(C.BROKEN_RUNS):
            assert service.overview(con, profile, TODAY)["broken"] == []
            store.count_failures(con, {"jnu_notice": ok, KEY: bad})
        store.count_failures(con, {"jnu_notice": bad, KEY: bad})          # 전부 안 된 때는 인터넷 문제 — 세지 않는다
        broken = service.overview(con, profile, TODAY)["broken"]
        assert [b["key"] for b in broken] == [KEY]
        first = alerts(con, profile, at(10))
        assert len(first) == 1 and "1곳을 읽지 못하고 있습니다" in first[0][1]
        assert alerts(con, profile, at(11)) == []
        store.count_failures(con, {"jnu_notice": ok, KEY: ok})
        assert service.overview(con, profile, TODAY)["broken"] == []


def test_tile_numbers_are_not_recounted_every_minute(profile, monkeypatch):
    calls = []
    real = service._status_summary
    monkeypatch.setattr(service, "_status_summary", lambda *a: calls.append(1) or real(*a))
    with store.connect() as con:
        add_notice(con, "www:1", "[장학안내] 가나 장학생 선발", "신청기간 : 2026. 10. 1. ~ 2026. 10. 20.\n재학생")
        a = service.status_summary(con, profile, TODAY)
        assert service.status_summary(con, profile, TODAY) == a and len(calls) == 1
        service.patch(con, "www:1", {"progress": "approved"})
        assert service.status_summary(con, profile, TODAY)["inProgress"] == 1 and len(calls) == 2
        service.status_summary(con, {**profile, "grade": 1}, TODAY)
        service.status_summary(con, profile, TODAY + timedelta(days=1))
        add_notice(con, "www:2", "[장학안내] 다라 장학생 선발", "")
        service.status_summary(con, profile, TODAY + timedelta(days=1))
        assert len(calls) == 5


def test_old_notices_leave_the_list_unless_i_touched_them(profile):
    with store.connect() as con:
        for n in (1, 2):
            add_notice(con, f"www:{n}", f"[장학안내] 옛 장학생 선발 {n}호", "", posted="2026-01-05")
        store.put_state(con, "www:2", progress="applied")
        assert [i["id"] for i in service.evaluate(con, profile, TODAY)] == ["www:2"]


def test_boards_module_is_only_loaded_by_the_collector():
    import subprocess
    import sys
    code = "import sys; from scholarship import service, collect; print('requests' in sys.modules, 'bs4' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=C.ROOT, capture_output=True, text=True)
    assert out.stdout.split() == ["False", "False"], out.stderr
    assert boards.MAY_BE_EMPTY
