"""저장소 — SQLite 한 파일 (data/scholarship.db). 표준 라이브러리만.

판정(시스템)과 진행 상태(사용자)는 **다른 표**다 (F11 5절 '두 축 분리').
  notices     수집한 공지·상시 장학 + 추출한 요건(req JSON). 수집기(자식 프로세스)가 쓴다
  user_state  사용자가 뒤집은 판정 · 진행 상태(신청 예정 → 신청함 → 선정/탈락 · 관심 없음) · 캘린더·할 일 연결 · 알림 기록
  sources     원천마다 켜고 끈 것(사용자) · 마지막 수집 결과 · 잇달아 실패한 횟수(fail_count · failed_since) · 찾아 둔 학과 게시판
  meta        updated_at · rev(바뀔 때마다 1씩 — 타일 숫자를 다시 셀지) · baseline_at(첫 수집 = 알림 기준선) · catalog_at
              · title_key_ver(같은 글 묶음을 지은 제목 키의 판)
판정 결과는 저장하지 않는다 — 부를 때마다 지금 프로필로 계산한다(재판정 규칙 F11 5절: 프로필이 바뀌면 전체 재판정).
신청서 초안(drafts 표)·초안 재료(meta materials)는 2026-11-19 폐기 — 예전 DB 에 남은 것은 _migrate 가 지운다.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Callable, Iterator, Optional

from . import config as C
from .textutil import printable, title_key, to_date

REFRESH_COMMIT_SEC = 0.3        # 공지를 다시 뽑는 동안 이만큼마다 저장한다 — 쓰기 잠금을 오래 잡지 않게 (refresh_stale)
# 같은 제목의 글이 이만큼 뒤에 또 올라오면 (group)
NEW_ROUND_DAYS = 30             # 다른 모집이다 — 학기마다 같은 제목으로 올리는 안내
REPOST_DAYS = 7                 # 마감이 더 늦으면 기간을 늘려 다시 올린 글이다

SCHEMA = """
CREATE TABLE IF NOT EXISTS notices (
    id            TEXT PRIMARY KEY,
    source        TEXT NOT NULL,
    source_name   TEXT NOT NULL,
    unit_key      TEXT,
    kind          TEXT NOT NULL DEFAULT 'notice',
    title         TEXT NOT NULL,
    url           TEXT NOT NULL,
    posted_at     TEXT,
    writer        TEXT,
    category      TEXT,
    body          TEXT NOT NULL DEFAULT '',
    attach_text   TEXT NOT NULL DEFAULT '',
    attachments   TEXT NOT NULL DEFAULT '[]',
    image_only    INTEGER NOT NULL DEFAULT 0,
    content_hash  TEXT NOT NULL DEFAULT '',
    is_result     INTEGER NOT NULL DEFAULT 0,
    title_key     TEXT NOT NULL DEFAULT '',
    dup_of        TEXT,
    req           TEXT,
    extract_ver   INTEGER NOT NULL DEFAULT 0,
    reader_ver    INTEGER NOT NULL DEFAULT 0,
    first_seen    TEXT NOT NULL,
    fetched_at    TEXT NOT NULL,
    changed_at    TEXT
);
CREATE INDEX IF NOT EXISTS notices_title_key ON notices(title_key);
CREATE INDEX IF NOT EXISTS notices_extract_ver ON notices(extract_ver);
CREATE TABLE IF NOT EXISTS user_state (
    notice_id       TEXT PRIMARY KEY,
    override        TEXT,
    override_reason TEXT,
    override_at     TEXT,
    progress        TEXT,
    progress_at     TEXT,
    applied_at      TEXT,
    result_at       TEXT,
    amount          TEXT,
    note            TEXT,
    calendar_id     TEXT,
    todos           TEXT NOT NULL DEFAULT '{}',
    alerted_at      TEXT,
    deadline_alerts TEXT NOT NULL DEFAULT '[]',
    asked_applied   INTEGER NOT NULL DEFAULT 0,
    moved_from      TEXT
);
CREATE TABLE IF NOT EXISTS sources (
    key           TEXT PRIMARY KEY,
    enabled       INTEGER,
    last_run_at   TEXT,
    last_ok_at    TEXT,
    last_count    INTEGER,
    last_new      INTEGER,
    last_error    TEXT,
    discovered    TEXT,
    discovered_at TEXT,
    fail_count    INTEGER NOT NULL DEFAULT 0,
    failed_since  TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

_initialized: set[str] = set()
_init_lock = threading.Lock()          # 처음 여는 일은 한 번에 한 요청만 — 첫 화면은 여러 요청이 같은 순간에 연다


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def loads(s: Optional[str], default: Any = None) -> Any:
    try:
        return json.loads(s) if s else default
    except ValueError:
        return default


def _migrate(con: sqlite3.Connection) -> None:
    """예전 DB 를 지금 모양으로 — 앱을 새 판으로 처음 열 때(프로세스마다 첫 연결) 한 번 돈다. 여러 번 돌아도 같다.
      - reader_ver 칸(첨부·이미지를 읽은 방법의 판, 2026-10-25 HWP·OCR)을 붙인다. 원천마다 잇달아 실패한 횟수도 (2026-12-31).
      - 신청서 초안 폐기(2026-11-19): 초안(drafts 표)과 초안 재료(meta materials — 이름·학번·연락처·진로·형편)를 지운다.
        진행 상태 '초안 대기'(draft)는 '신청 예정'(approved)으로 — 초안을 만든 글은 신청하려던 글이고 마감 D-3·D-1 알림도 이어서 받는다.
      - 제목 키의 판(config.TITLE_KEY_VERSION)이 바뀌었으면 같은 글 묶음을 한 번 다시 짓는다 (2026-11-19)."""
    add_columns(con)
    drop_drafts(con)
    con.execute("UPDATE user_state SET progress = 'approved' WHERE progress = 'draft'")
    if get_meta(con, "title_key_ver") != str(C.TITLE_KEY_VERSION):
        regroup(con)
        set_meta(con, "title_key_ver", str(C.TITLE_KEY_VERSION))


def add_columns(con: sqlite3.Connection) -> None:
    """나중에 생긴 칸을 예전 DB 에 붙인다. F12(activity.store)도 같은 모양의 표라 이 함수를 쓴다."""
    for table, col, decl in (("notices", "reader_ver", "INTEGER NOT NULL DEFAULT 0"), ("user_state", "moved_from", "TEXT"),
                             ("sources", "fail_count", "INTEGER NOT NULL DEFAULT 0"), ("sources", "failed_since", "TEXT")):
        if col not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def drop_drafts(con: sqlite3.Connection) -> bool:
    """폐기한 신청서 초안(drafts 표)·초안 재료(meta materials)를 지운다 — 지운 자리는 0 으로 덮어(secure_delete) 이름·학번·연락처가
    DB 파일의 빈 페이지에 남지 않게 한다. F12(activity.store)도 같은 모양이라 이 함수를 쓴다. 지운 것이 있으면 True."""
    had = bool(con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'drafts'").fetchone()
               or get_meta(con, "materials") is not None)
    if had:
        con.execute("PRAGMA secure_delete = ON")
        con.execute("DROP TABLE IF EXISTS drafts")
        set_meta(con, "materials", None)
        con.execute("PRAGMA secure_delete = OFF")
    return had


def refresh_stale(con: sqlite3.Connection, stale_sql: str, args: tuple,
                  rebuild: Callable[[sqlite3.Connection, sqlite3.Row], Any], lock: threading.Lock) -> int:
    """규칙 판(EXTRACT_VERSION)이 바뀐 뒤 처음 목록을 부를 때 — 판이 낮은 공지(stale_sql)를 rebuild 로 다시 뽑아 저장한다.
    다시 뽑은 수를 돌려준다. F12(activity)도 같은 모양의 표에 이 함수를 쓴다.
      - 한 번에 한 요청만 한다(lock). 같이 들어온 요청은 끝나기를 기다렸다가 저장된 결과를 쓴다 — 같은 일을 두 번 하지 않는다.
      - REFRESH_COMMIT_SEC 마다 저장해 쓰기 잠금을 오래 잡지 않는다.
      - 부른 쪽이 이미 쓰는 중(트랜잭션)이면 하지 않는다 — 그 트랜잭션을 중간에 저장하거나 서로 기다리며 멈추지 않게.
        그때는 공지마다(service._info·_req) 다시 뽑는다.
    예전에는 목록 요청이 공지를 하나씩 다시 뽑으며 끝까지 쓰기 잠금을 잡았다 — 대외활동 600건에 15초, 같이 들어온
    상태 확인(/api/status)이 'database is locked' 로 실패했다(2026-11-19 실측, 2026-11-23 고침)."""
    if con.in_transaction or not con.execute(f"{stale_sql} LIMIT 1", args).fetchall():
        return 0
    with lock:
        rows = con.execute(stale_sql, args).fetchall()      # 기다리는 사이 다른 요청이 다 뽑았으면 빈 목록
        last = time.monotonic()
        for i, row in enumerate(rows, 1):
            rebuild(con, row)
            if time.monotonic() - last >= REFRESH_COMMIT_SEC or i == len(rows):
                con.commit()
                last = time.monotonic()
        return len(rows)


class Rereader:
    """새 버전으로 바꾼 뒤 처음 켰을 때, 모아 둔 공지를 뒤에서 다시 읽는다(refresh). 수백 건이면 몇 초가 걸려 첫 화면(/api/status)이
    그동안 비어 있었다 (2026-12-31). F12(activity.api)도 쓴다."""

    def __init__(self, connect: Callable[[], Any], stale: Callable[[sqlite3.Connection], bool],
                 refresh: Callable[[sqlite3.Connection], Any]) -> None:
        self._connect, self._stale, self._refresh = connect, stale, refresh
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._failed = False

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def busy(self, con: sqlite3.Connection) -> bool:
        """지금 다시 읽는 중인가 — 읽을 것이 있으면 시작한다. 한 번 실패했으면 맡기지 않는다(부른 쪽이 직접 읽다 까닭을 보여 준다)."""
        with self._lock:
            if not self.running() and not self._failed and self._stale(con):
                self._thread = threading.Thread(target=self._work, name="reread-notices", daemon=True)
                self._thread.start()
            return self.running()

    def _work(self) -> None:
        try:
            with self._connect() as con:
                self._refresh(con)
        except Exception:                       # noqa: BLE001
            self._failed = True
            traceback.print_exc()               # backend.log 로 간다


def _new_round(new: dict, old: dict) -> bool:
    """같은 제목의 뒤엣글이 새 모집인가 — 앞글의 마감이 지난 뒤에 올라왔거나(2차 모집), 한참 뒤에 마감을 늘려 다시 올렸다."""
    gap = (new["day"] - old["day"]).days if new["day"] and old["day"] else 0
    if not old["end"]:
        return False
    if new["day"] and new["day"] > to_date(old["end"]) and (new["end"] or gap >= REPOST_DAYS):
        return True
    return bool(new["end"] and new["end"][:10] > old["end"][:10] and (new["strong"] or not old["strong"]) and gap >= REPOST_DAYS)


def _face(posts: list[dict]) -> dict:
    """여러 게시판에 올라온 같은 글 가운데 목록에 보일 하나 — 내가 손댄 글 > '관심 없음'으로 치운 글(다시 꺼내지 않는다)
    > 신청 기간이 적힌 글(마감이 늦은 쪽) > 먼저 올라온 글."""
    best = posts[0]
    for r in posts[1:]:
        if _rank(r) > _rank(best):
            best = r
    return best


def _rank(r: dict) -> tuple:
    return r["kept"], r["skipped"], r["end"][:10] if r["strong"] else ""


def group(con: sqlite3.Connection, key: str, col: str = "req") -> list[str]:
    """제목 키가 같은 글들 가운데 목록에 보일 글을 정한다(나머지는 dup_of 로 묶는다). 묶음에서 풀려 새로 보이는 글의 id 를 돌려준다.
      - 여러 게시판에 올라온 같은 글은 하나만 (_face)
      - 마감 뒤에 다시 올렸거나 마감을 늘려 다시 올린 글은 뒤엣글을 보이고 새로 알린다 (_new_round) — 예전에는 지난 앞글 뒤에 숨어
        보이지 않았다 (2026-12-31)
      - NEW_ROUND_DAYS 넘게 떨어진 글은 다른 모집이라 둘 다 보인다 · 내가 손댄 글(진행 상태·판정 바꾸기)은 숨기지 않는다
    F12(activity.store)도 같은 모양의 표에 이 함수를 쓴다 (col = 신청 기간이 든 칸)."""
    rows = []
    for r in con.execute(f"SELECT n.id, n.posted_at, n.first_seen, n.dup_of, n.{col} AS info, s.progress, s.override, s.alerted_at "
                         "FROM notices n LEFT JOIN user_state s ON s.notice_id = n.id WHERE n.title_key = ? AND n.id NOT LIKE 'cat:%'",
                         (key,)):
        p = (loads(r["info"], None) or {}).get("period") or {}
        rows.append({"id": r["id"], "day": to_date(r["posted_at"] or r["first_seen"]), "seen": r["first_seen"], "was": r["dup_of"],
                     "end": p.get("end"), "strong": bool(p.get("end") and p.get("strong")), "alerted": r["alerted_at"],
                     "skipped": r["progress"] == "skipped",
                     "kept": bool(r["override"] or (r["progress"] and r["progress"] != "skipped"))})
    rows.sort(key=lambda r: (str(r["day"] or ""), r["seen"], r["id"]))
    rounds: list[tuple[list[dict], bool]] = []                 # (같은 모집의 글들, 바로 앞 모집을 가린다)
    for r in rows:
        top = _face(rounds[-1][0]) if rounds and len(key) >= 8 else None
        if top is None or (r["day"] and top["day"] and (r["day"] - top["day"]).days >= NEW_ROUND_DAYS):
            rounds.append(([r], False))
        elif _new_round(r, top):
            rounds.append(([r], True))
        else:
            rounds[-1][0].append(r)
    shown: dict[str, Optional[str]] = {}
    face, hides = None, False
    for posts, hides_previous in reversed(rounds):
        own = _face(posts)
        alerted = next((r["alerted"] for r in posts if r["alerted"]), None)
        if alerted and not own["alerted"]:
            put_state(con, own["id"], alerted_at=alerted)       # 같은 글을 두 번 알리지 않게
        face, hides = (face if hides else own), hides_previous
        for r in posts:
            shown[r["id"]] = None if r is face or r["kept"] else face["id"]
    for r in rows:
        if shown[r["id"]] != r["was"]:
            con.execute("UPDATE notices SET dup_of = ? WHERE id = ?", (shown[r["id"]], r["id"]))
    return [r["id"] for r in rows if r["was"] and shown[r["id"]] is None]


def regroup(con: sqlite3.Connection, key_fn: Callable[[str], str] = title_key, col: str = "req") -> dict:
    """저장된 공지의 제목 키를 key_fn 으로 다시 매기고 같은 글 묶음(dup_of)을 처음부터 다시 짓는다 (group).
    묶음에서 풀려 새로 보이는 글은 알림을 보낸 것으로 친다(alerted_at) — 오래전에 모은 글이 새 공지 알림으로 쏟아지지 않게.
    F12(activity.store)도 같은 모양의 표에 이 함수를 쓴다."""
    keys: set[str] = set()
    n = 0
    for r in con.execute("SELECT id, title, title_key FROM notices").fetchall():
        tk = key_fn(r["title"])
        if tk != r["title_key"]:
            con.execute("UPDATE notices SET title_key = ? WHERE id = ?", (tk, r["id"]))
        keys.add(tk)
        n += 1
    freed = [i for tk in sorted(keys) for i in group(con, tk, col)]
    stamp = now_iso()
    for i in freed:
        con.execute("INSERT INTO user_state(notice_id, alerted_at) VALUES (?, ?) ON CONFLICT(notice_id) "
                    "DO UPDATE SET alerted_at = COALESCE(alerted_at, excluded.alerted_at)", (i, stamp))
    return {"rows": n, "freed": len(freed)}


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    C.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(C.DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout = 15000")
        with _init_lock:
            if str(C.DB_PATH) not in _initialized or not C.DB_PATH.exists():
                con.execute("PRAGMA journal_mode = WAL")
                con.executescript(SCHEMA)
                _migrate(con)
                con.commit()
                _initialized.add(str(C.DB_PATH))
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def get_meta(con: sqlite3.Connection, key: str) -> Optional[str]:
    r = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return r["value"] if r else None


def set_meta(con: sqlite3.Connection, key: str, value: Optional[str]) -> None:
    if value is None:
        con.execute("DELETE FROM meta WHERE key = ?", (key,))
        return
    con.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value))


def touch(con: sqlite3.Connection) -> None:
    """화면이 다시 부르게 updatedAt 을 올린다 (/api/status 의 scholarship.updatedAt)."""
    set_meta(con, "updated_at", now_iso())
    con.execute("INSERT INTO meta(key, value) VALUES ('rev', '1') "
                "ON CONFLICT(key) DO UPDATE SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)")


def stamp(con: sqlite3.Connection) -> tuple:
    """저장된 것이 바뀌었는지 보는 표시 — 1분마다 부르는 타일 숫자를 그대로 다시 써도 되는가 (service.status_summary).
    updated_at 은 초 단위라 같은 초에 두 번 바뀐 것을 놓친다 → 바뀔 때마다 1씩 오르는 rev 를 같이 본다."""
    return get_meta(con, "rev"), get_meta(con, "updated_at"), con.execute("SELECT MAX(rowid) FROM notices").fetchone()[0]


# ── 공지 ────────────────────────────────────────────────────

def notice_rows(con: sqlite3.Connection, since: str) -> list[sqlite3.Row]:
    """목록에 보일 공지 — 같은 글로 묶인 것은 빼고, since(YYYY-MM-DD) 뒤에 올라온 것 + 내가 손댄 것 + 상시 장학.
    학기가 몇 번 지나면 끝난 공지가 수천 건이 된다 — 1분마다 부르는 곳에서 옛 본문까지 다 읽지 않게 (2026-12-31)."""
    return con.execute("SELECT * FROM notices WHERE dup_of IS NULL AND (COALESCE(posted_at, first_seen) >= ? OR kind = 'catalog' "
                       "OR id IN (SELECT notice_id FROM user_state WHERE progress IS NOT NULL OR override IS NOT NULL)) "
                       "ORDER BY COALESCE(posted_at, first_seen) DESC", (since,)).fetchall()


def notice(con: sqlite3.Connection, nid: str) -> Optional[sqlite3.Row]:
    return con.execute("SELECT * FROM notices WHERE id = ?", (nid,)).fetchone()


def upsert_notice(con: sqlite3.Connection, n: dict) -> str:
    """수집기가 부른다. 반환: new / changed / same. 바뀐 공지는 changed_at 을 남긴다(상세의 changedAt).
    이미 있는 공지의 묶음(dup_of)은 그대로 둔다 — 그것은 group 이 정한다."""
    old = notice(con, n["id"])
    now = now_iso()
    cols = ("source", "source_name", "unit_key", "kind", "title", "url", "posted_at", "writer", "category", "body",
            "attach_text", "attachments", "image_only", "content_hash", "is_result", "title_key", "dup_of", "req",
            "extract_ver", "reader_ver")
    vals = {k: printable(v) if isinstance(v, str) else v for k, v in ((k, n.get(k)) for k in cols)}
    vals["attachments"] = printable(dumps(n.get("attachments") or []))
    vals["req"] = printable(dumps(n["req"])) if n.get("req") is not None else None
    vals["image_only"] = int(bool(n.get("image_only")))
    vals["reader_ver"] = int(n.get("reader_ver") or 0)
    vals["is_result"] = int(bool(n.get("is_result")))
    if old is None:
        con.execute(f"INSERT INTO notices(id, {', '.join(cols)}, first_seen, fetched_at) "
                    f"VALUES (?, {', '.join('?' * len(cols))}, ?, ?)",
                    (n["id"], *[vals[k] for k in cols], now, now))
        return "new"
    note_moved(con, n["id"], old["req"], vals["req"])
    changed = old["content_hash"] != vals["content_hash"]
    cols = tuple(k for k in cols if k != "dup_of")
    con.execute(f"UPDATE notices SET {', '.join(f'{k} = ?' for k in cols)}, fetched_at = ?"
                + (", changed_at = ?" if changed else "") + " WHERE id = ?",
                (*[vals[k] for k in cols], now, *([now] if changed else []), n["id"]))
    return "changed" if changed else "same"


def set_req(con: sqlite3.Connection, nid: str, req: dict, ver: int) -> None:
    old = con.execute("SELECT req FROM notices WHERE id = ?", (nid,)).fetchone()
    note_moved(con, nid, old["req"] if old else None, dumps(req))
    con.execute("UPDATE notices SET req = ?, extract_ver = ? WHERE id = ?", (dumps(req), ver, nid))


def deadline_of(info: Optional[str]) -> Optional[str]:
    """뽑아 둔 것(req·info 칸)의 신청 마감(행사는 열리는 날) — 'YYYY-MM-DD' 또는 'YYYY-MM-DDTHH:MM'."""
    p = (loads(info, None) or {}).get("period") or {}
    return p.get("day") or p.get("end")


def note_moved(con: sqlite3.Connection, nid: str, was: Optional[str], now: Optional[str]) -> None:
    """캘린더에 넣어 둔 공지의 마감이 바뀌었으면 넣을 때의 마감을 적어 둔다 — 앱이 그 일정을 옮긴다 (follow_deadlines).
    예전에는 게시판이 마감을 늘리거나 당겨도 캘린더에는 처음 날짜가 남았다 (2026-12-31)."""
    a, b = deadline_of(was), deadline_of(now)
    if a and a != b:
        con.execute("UPDATE user_state SET moved_from = COALESCE(moved_from, ?) WHERE notice_id = ? AND calendar_id IS NOT NULL", (a, nid))


def follow_deadlines(con: sqlite3.Connection, move: Callable[[str, str, str], None], col: str = "req") -> int:
    """마감이 바뀐 공지의 캘린더 일정을 새 마감으로 옮긴다. move(일정 id, 예전 마감, 새 마감) — 내가 손으로 옮긴 일정은 부른 쪽이 건드리지 않는다.
    F12(activity)도 같은 모양의 표에 이 함수를 쓴다."""
    rows = con.execute(f"SELECT s.notice_id, s.calendar_id, s.moved_from, n.{col} AS info FROM user_state s JOIN notices n "
                       "ON n.id = s.notice_id WHERE s.moved_from IS NOT NULL").fetchall()
    for r in rows:
        end = deadline_of(r["info"])
        if r["calendar_id"] and end and end != r["moved_from"]:
            move(r["calendar_id"], r["moved_from"], end)
        put_state(con, r["notice_id"], moved_from=None)
    return len(rows)


# ── 사용자 상태 ─────────────────────────────────────────────

def states(con: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {r["notice_id"]: r for r in con.execute("SELECT * FROM user_state")}


def state(con: sqlite3.Connection, nid: str) -> Optional[sqlite3.Row]:
    return con.execute("SELECT * FROM user_state WHERE notice_id = ?", (nid,)).fetchone()


def put_state(con: sqlite3.Connection, nid: str, **fields) -> None:
    if not fields:
        return
    con.execute("INSERT INTO user_state(notice_id) VALUES (?) ON CONFLICT(notice_id) DO NOTHING", (nid,))
    con.execute(f"UPDATE user_state SET {', '.join(f'{k} = ?' for k in fields)} WHERE notice_id = ?",
                (*fields.values(), nid))


# ── 원천 ────────────────────────────────────────────────────

def source_rows(con: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {r["key"]: r for r in con.execute("SELECT * FROM sources")}


def put_source(con: sqlite3.Connection, key: str, **fields) -> None:
    con.execute("INSERT INTO sources(key) VALUES (?) ON CONFLICT(key) DO NOTHING", (key,))
    if fields:
        con.execute(f"UPDATE sources SET {', '.join(f'{k} = ?' for k in fields)} WHERE key = ?", (*fields.values(), key))


def count_failures(con: sqlite3.Connection, results: dict[str, dict]) -> None:
    """원천마다 잇달아 실패한 횟수 — 하나라도 읽힌 수집에서만 센다(전부 안 된 날은 인터넷이 끊긴 것이지 게시판 탓이 아니다).
    F12(activity.store)도 같은 모양의 표에 이 함수를 쓴다."""
    if not any(r["ok"] for r in results.values()):
        return
    for key, r in results.items():
        if r["ok"]:
            con.execute("UPDATE sources SET fail_count = 0, failed_since = NULL WHERE key = ?", (key,))
        elif r.get("status") != "needs_profile":
            con.execute("UPDATE sources SET fail_count = fail_count + 1, failed_since = COALESCE(failed_since, ?) WHERE key = ?",
                        (now_iso(), key))


def broken_sources(con: sqlite3.Connection, on: list[dict]) -> list[dict]:
    """켜진 원천 가운데 BROKEN_RUNS 번 잇달아 못 읽은 것 — 새 공지가 없는 것과 게시판이 고장 난 것을 화면이 가르게 (요구사항정의서 F13 8절)."""
    rows = source_rows(con)
    return [{"key": r["key"], "name": r["name"], "since": rows[r["key"]]["failed_since"], "error": rows[r["key"]]["last_error"]}
            for r in on if r["key"] in rows and rows[r["key"]]["fail_count"] >= C.BROKEN_RUNS]


def newly_broken(con: sqlite3.Connection, broken: list[dict]) -> list[dict]:
    """아직 알리지 않은 고장 — 고쳐졌다가 다시 고장 나면(failed_since 가 바뀌면) 또 알린다. 부르면 알린 것으로 적는다."""
    told = loads(get_meta(con, "broken_told"), {}) or {}
    new = [b for b in broken if told.get(b["key"]) != b["since"]]
    now = {b["key"]: b["since"] for b in broken}
    if now != told:
        set_meta(con, "broken_told", dumps(now))
    return new


def overrides(con: sqlite3.Connection) -> dict[str, bool]:
    return {r["key"]: bool(r["enabled"]) for r in con.execute("SELECT key, enabled FROM sources WHERE enabled IS NOT NULL")}
