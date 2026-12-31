"""저장소 — SQLite 한 파일 (data/activity.db). 표준 라이브러리만. F11 scholarship.db 와 같은 모양에 대외활동 칸을 더했다.

관심사 등급(시스템)과 진행 상태(사용자)는 **다른 표**다 (F11 5절 '두 축 분리'를 그대로).
  notices     수집한 공지 + 추출한 정보(info JSON: 분류·주관·대상·장소·기간·혜택·서류·방법). 수집기(자식 프로세스)가 쓴다
  user_state  사용자가 뒤집은 등급 · 진행 상태(담음 → 지원함 → 선정/탈락 · 관심 없음) · 캘린더·할 일 연결 · 알림 기록
  sources     원천마다 켜고 끈 것(사용자, F11 과 따로) · 마지막 수집 결과 · 잇달아 실패한 횟수 · 찾아 둔 학과 공지 게시판
  llm_grades  LLM 관련도 판단 캐시 — (공지, 관심사 해시) 마다 한 번 (F12-R21, 관심사를 바꾸면 다시)
  meta        updated_at · rev(바뀔 때마다 1씩) · baseline_at(첫 수집 = 알림 기준선) · alert_day(하루 알림 수) · llm_day
              · title_key_ver(같은 글 묶음을 지은 제목 키의 판)
등급은 저장하지 않는다 — 부를 때마다 지금 관심사로 계산한다(F12-R15: 관심사를 바꾸면 기존 공지를 다시 판정).
신청서 초안(drafts 표)·초안 재료(meta materials)는 2026-11-19 폐기 — 예전 DB 에 남은 것은 _migrate 가 지운다.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator, Optional

from . import config as C
# 나중에 생긴 칸 · 예전 초안 지우기 · 규칙 판이 바뀐 공지 다시 뽑기 · 같은 글 묶기 · 잇달아 실패한 횟수는 F11 것을 그대로 (표 모양이 같다)
from scholarship import store as f11store
from scholarship.store import (Rereader, add_columns, broken_sources, count_failures, drop_drafts, newly_broken,  # noqa: F401
                               note_moved, refresh_stale)             # service·collect·api 가 store. 로 부른다
from scholarship.textutil import printable

SCHEMA = """
CREATE TABLE IF NOT EXISTS notices (
    id            TEXT PRIMARY KEY,
    source        TEXT NOT NULL,
    source_name   TEXT NOT NULL,
    unit_key      TEXT,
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
    title_key     TEXT NOT NULL DEFAULT '',
    dup_of        TEXT,
    info          TEXT,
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
    override_at     TEXT,
    progress        TEXT,
    progress_at     TEXT,
    saved_at        TEXT,
    applied_at      TEXT,
    result_at       TEXT,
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
CREATE TABLE IF NOT EXISTS llm_grades (
    notice_id  TEXT NOT NULL,
    ihash      TEXT NOT NULL,
    grade      TEXT NOT NULL,
    reason     TEXT,
    at         TEXT NOT NULL,
    PRIMARY KEY (notice_id, ihash)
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
    """예전 DB 를 지금 모양으로 — 프로세스마다 첫 연결에서 돈다. 여러 번 돌아도 같다.
      - reader_ver 칸(첨부·이미지를 읽은 방법의 판, 2026-10-25 HWP·OCR)을 붙인다. 원천마다 잇달아 실패한 횟수도 (2026-12-31).
      - 신청서 초안 폐기(2026-11-19): 초안(drafts 표)·초안 재료(meta materials)를 지운다(F11 drop_drafts — 지운 자리는 0 으로).
        진행 상태 '초안 대기'(draft)·'제출 예정'(approved)은 '담음'(saved)으로 — 지원하려던 글이라 담아 둔 것으로 남긴다.
      - 제목 키의 판(config.TITLE_KEY_VERSION)이 바뀌었으면 같은 글 묶음을 한 번 다시 짓는다 (2026-11-19)."""
    add_columns(con)
    drop_drafts(con)
    con.execute("UPDATE user_state SET progress = 'saved', saved_at = COALESCE(saved_at, progress_at) "
                "WHERE progress IN ('draft', 'approved')")
    if get_meta(con, "title_key_ver") != str(C.TITLE_KEY_VERSION):
        regroup(con)
        set_meta(con, "title_key_ver", str(C.TITLE_KEY_VERSION))


def group(con: sqlite3.Connection, key: str) -> list[str]:
    """같은 제목의 글들 가운데 보일 글을 정한다 (F11 store.group — 2차 모집·기간 연장은 뒤엣글)."""
    return f11store.group(con, key, "info")


def regroup(con: sqlite3.Connection) -> dict:
    """같은 글 묶음을 처음부터 다시 짓는다 — F11 과 같은 규칙·같은 제목 키."""
    return f11store.regroup(con, col="info")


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
    """화면이 다시 부르게 updatedAt 을 올린다 (/api/status 의 activity.updatedAt)."""
    f11store.touch(con)


def stamp(con: sqlite3.Connection) -> tuple:
    """저장된 것이 바뀌었는지 보는 표시 (F11 store.stamp) + 관련도 판단이 더 들어왔는지."""
    return (*f11store.stamp(con), con.execute("SELECT COUNT(*) FROM llm_grades").fetchone()[0])


# ── 공지 ────────────────────────────────────────────────────

def notice_rows(con: sqlite3.Connection, since: str) -> list[sqlite3.Row]:
    """목록에 보일 공지 — 같은 글로 묶인 것은 빼고, since(YYYY-MM-DD) 뒤에 올라온 것 + 내가 손댄 것.
    학기가 몇 번 지나면 끝난 공지가 수천 건이 된다 — 1분마다 부르는 곳에서 옛 본문까지 다 읽지 않게 (2026-12-31)."""
    return con.execute("SELECT * FROM notices WHERE dup_of IS NULL AND (COALESCE(posted_at, first_seen) >= ? "
                       "OR id IN (SELECT notice_id FROM user_state WHERE progress IS NOT NULL OR override IS NOT NULL)) "
                       "ORDER BY COALESCE(posted_at, first_seen) DESC", (since,)).fetchall()


def notice(con: sqlite3.Connection, nid: str) -> Optional[sqlite3.Row]:
    return con.execute("SELECT * FROM notices WHERE id = ?", (nid,)).fetchone()


def upsert_notice(con: sqlite3.Connection, n: dict) -> str:
    """수집기가 부른다. 반환: new / changed / same. 바뀐 공지는 changed_at 을 남긴다(상세의 changedAt)."""
    old = notice(con, n["id"])
    now = now_iso()
    cols = ("source", "source_name", "unit_key", "title", "url", "posted_at", "writer", "category", "body", "attach_text",
            "attachments", "image_only", "content_hash", "title_key", "dup_of", "info", "extract_ver", "reader_ver")
    vals = {k: printable(v) if isinstance(v, str) else v for k, v in ((k, n.get(k)) for k in cols)}
    vals["attachments"] = printable(dumps(n.get("attachments") or []))
    vals["info"] = printable(dumps(n["info"])) if n.get("info") is not None else None
    vals["image_only"] = int(bool(n.get("image_only")))
    vals["reader_ver"] = int(n.get("reader_ver") or 0)
    if old is None:
        con.execute(f"INSERT INTO notices(id, {', '.join(cols)}, first_seen, fetched_at) "
                    f"VALUES (?, {', '.join('?' * len(cols))}, ?, ?)",
                    (n["id"], *[vals[k] for k in cols], now, now))
        return "new"
    note_moved(con, n["id"], old["info"], vals["info"])
    changed = old["content_hash"] != vals["content_hash"]
    cols = tuple(k for k in cols if k != "dup_of")          # 이미 있는 공지의 묶음은 group 이 정한다
    con.execute(f"UPDATE notices SET {', '.join(f'{k} = ?' for k in cols)}, fetched_at = ?"
                + (", changed_at = ?" if changed else "") + " WHERE id = ?",
                (*[vals[k] for k in cols], now, *([now] if changed else []), n["id"]))
    return "changed" if changed else "same"


def follow_deadlines(con: sqlite3.Connection, move) -> int:
    return f11store.follow_deadlines(con, move, "info")


def set_info(con: sqlite3.Connection, nid: str, info: dict, ver: int) -> None:
    old = con.execute("SELECT info FROM notices WHERE id = ?", (nid,)).fetchone()
    note_moved(con, nid, old["info"] if old else None, dumps(info))
    con.execute("UPDATE notices SET info = ?, extract_ver = ? WHERE id = ?", (dumps(info), ver, nid))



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


def overrides(con: sqlite3.Connection) -> dict[str, bool]:
    return {r["key"]: bool(r["enabled"]) for r in con.execute("SELECT key, enabled FROM sources WHERE enabled IS NOT NULL")}


# ── LLM 관련도 판단 캐시 ────────────────────────────────────

def llm_grades(con: sqlite3.Connection, ihash: str) -> dict[str, dict]:
    return {r["notice_id"]: {"grade": r["grade"], "reason": r["reason"]}
            for r in con.execute("SELECT * FROM llm_grades WHERE ihash = ?", (ihash,))}


def put_llm_grade(con: sqlite3.Connection, nid: str, ihash: str, grade: str, reason: Optional[str]) -> None:
    con.execute("INSERT INTO llm_grades(notice_id, ihash, grade, reason, at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(notice_id, ihash) DO UPDATE SET grade = excluded.grade, reason = excluded.reason, at = excluded.at",
                (nid, ihash, grade, (reason or "")[:200] or None, now_iso()))
