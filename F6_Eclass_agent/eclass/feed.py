"""E클래스 새 글·자료 — 수집기가 이미 받아 둔 게시판 글·강의자료(manifest.json)를 '새로 올라왔다'는 소식으로 만든다. 표준 라이브러리만.

과제·마감(원장 items, reconcile.py)과는 따로 돈다 — 그쪽 흐름은 건드리지 않는다.

종류
    notice    공지 게시판 글 · 이름에 공지를 적은 게시판         → 한 건씩 알림 '공지 · 운영체제 · 중간고사 안내'
    board     자료실 글 (이름에 '자료')                      → 하루치를 묶어 '새 글·자료 N건'
    material  강의자료 파일 (ubfile·resource·folder 활동)     → 위와 같이 묶음
    (게시판 글·과제에 붙은 첨부 파일은 그 글·과제의 일부라 따로 세지 않는다)

학기 (F6-R60~R64): 과목의 학기로 묶고, 화면의 기본은 지금 학기다. 방금 끝난 학기의 글도 올라온 지 2주 안이면 함께 보인다(성적 공고 등).

전체 수집이 한 번 끝날 때까지 들어온 것은 기준선 — 이미 있던 글·자료를 '새 글'로 알리지 않고 읽은 것으로 둔다.
manifest 가 바뀔 때만(수정 시각·크기) 다시 읽는다. 수집기는 학생 글이 올라오는 게시판(Q&A·팀빌딩)을 모으지 않으므로 여기도 없다.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from . import boards, semesters, store
from . import config as C
from .semesters import Book, terms

KINDS = ("notice", "board", "material")
KIND_LABEL = {"notice": "공지", "board": "자료실 글", "material": "강의자료"}
POSTED_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2}))?")
EXCERPT = 160
OLD_POST_DAYS = 7               # 첫 전체 수집보다 이만큼 전에 올라온 글은 나중에 처음 보여도 '새 글'이 아니다
DEFAULT_SETTINGS = {"notices": True, "materials": True}


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _abs(rel: str) -> Path:
    return C.DATA_DIR.parent / str(rel or "").replace("\\", "/")


def _posted(raw: str) -> Optional[str]:
    """manifest 의 작성일(':\\r\\n\\t\\t2026-09-29 15:48' 처럼 지저분하다) → 'YYYY-MM-DDTHH:MM:00'."""
    m = POSTED_RE.search(raw or "")
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    h, mi = int(m.group(4) or 0), int(m.group(5) or 0)
    return f"{y:04d}-{mo:02d}-{d:02d}T{h:02d}:{mi:02d}:00"


def _stamp() -> Optional[str]:
    try:
        st = C.MANIFEST_FILE.stat()
    except OSError:
        return None
    return f"{st.st_mtime_ns}:{st.st_size}"


def incoming() -> Optional[dict[str, dict]]:
    """manifest.json + courses.json(+ 함께 본 지난 학기 과목) → {id: 행}. manifest 를 못 읽으면 None."""
    m = _read(C.MANIFEST_FILE, None)
    if not isinstance(m, dict):
        return None
    courses = [*(_read(C.PAST_COURSES_FILE, []) or []), *(_read(C.COURSES_FILE, []) or [])]
    mods = {str(a.get("cmid")): a.get("mod") for c in courses if isinstance(c, dict) for a in c.get("activities", []) or []}
    out: dict[str, dict] = {}
    for key, p in (m.get("posts") or {}).items():
        if not isinstance(p, dict):
            continue
        board = p.get("activity") or ""
        said = _posted(p.get("date", ""))
        out[f"post:{key}"] = {
            "kind": "board" if boards.is_files(board) else "notice", "course": p.get("course", ""), "course_id": str(p.get("course_id", "")),
            "board": board, "title": p.get("title") or p.get("post") or "(제목 없음)", "url": p.get("url", ""), "path": p.get("path", ""),
            "posted_at": said or _posted(p.get("about", "")) or _posted(Path(str(p.get("path", ""))).name),
            "about": int(not said and bool(p.get("about"))),
            "fetched_at": p.get("fetched_at"), "size": None,
            "attachments": json.dumps([Path(str(a).replace("\\", "/")).name for a in p.get("attachments") or []], ensure_ascii=False),
            "old": bool(p.get("old")),
        }
    for key, f in (m.get("files") or {}).items():
        if not isinstance(f, dict) or f.get("post"):
            continue
        cmid = str(f.get("cmid", ""))
        mod = mods.get(cmid)
        path = str(f.get("path", ""))
        slash = path.replace("\\", "/")                # 윈도는 'data\\과목\\…', 맥은 'data/과목/…' (collect.rel_path)
        if mod not in C.RESOURCE_MODULES and (mod is not None or "/게시판/" in slash or "/과제/" in slash):
            continue                                    # 게시판 글·과제의 첨부 — 그 글·과제의 일부
        out["file:" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]] = {
            "kind": "material", "course": f.get("course", ""), "course_id": str(f.get("course_id", "")),
            "board": f.get("activity", ""), "title": Path(path.replace("\\", "/")).name or key.rsplit("/", 1)[-1],
            "url": f"{C.BASE_URL}/mod/{mod}/view.php?id={cmid}" if mod and cmid else "", "path": path,
            # 올린 시각 = 파일 응답의 Last-Modified (collect.uploaded_at). 예전에 받은 파일은 다음 수집 때 채워진다
            "posted_at": f.get("uploaded_at") or None, "about": 0, "fetched_at": f.get("downloaded_at"),
            "size": int(f["size"]) if str(f.get("size", "")).isdigit() else None,
            "attachments": "[]",
        }
    return out


FIELDS = ("kind", "course", "course_id", "board", "title", "url", "path", "posted_at", "about", "fetched_at", "size", "attachments")


def sync(con: sqlite3.Connection, now: Optional[datetime] = None, force: bool = False, complete: bool = True) -> dict:
    """manifest → feed 표. 새로 본 것은 first_seen=지금. 결과 건수.
    전체 수집이 한 번 끝날 때까지는 모두 기준선(읽음·알림 안 함)이다. complete=끝까지 돈 전체 수집 뒤에 부른 것 — 그때만 기준선을 닫는다.
    앱은 첫 수집이 도는 중에도 1분마다 부른다(complete=False) — 예전에는 그때까지 받은 몇 건만 기준선이 되고 뒤이어 받은 옛 글이 모두
    '새 글'로 울렸다 (2026-12-31)."""
    stamp = _stamp()
    if stamp is None:
        return {"new": 0, "skipped": True}

    def done() -> bool:
        return (not force and store.get_meta(con, "feed_stamp") == stamp
                and (not complete or store.get_meta(con, "feed_baselined") is not None))

    if done():
        return {"new": 0, "skipped": True}
    with store.writing(con):
        if done():
            return {"new": 0, "skipped": True}       # 기다리는 사이 다른 요청이 반영했다
        return _sync(con, stamp, now or datetime.now(), complete)


def _sync(con: sqlite3.Connection, stamp: str, now: datetime, complete: bool) -> dict:
    ts = now.isoformat(timespec="seconds")
    rows = incoming()
    if rows is None:
        return {"new": 0, "skipped": True}           # 수집기가 바꿔 쓰는 순간 — 다음에 다시 본다. 빈 목록으로 읽으면 모든 글이 내려간 것이 된다
    existing = {r["id"]: r for r in con.execute("SELECT id, url, removed_at FROM feed")}
    closed = store.get_meta(con, "feed_baselined")
    old_before = (datetime.fromisoformat(closed) - timedelta(days=OLD_POST_DAYS)).isoformat(timespec="seconds") if closed else ""
    new = old = 0
    for iid, r in rows.items():
        if iid in existing and not r["url"]:
            r["url"] = existing[iid]["url"]             # 목록에서 빠진 지난 학기 과목 — 활동 종류를 몰라 주소를 못 만든다. 전에 알던 것을 지킨다
        vals = [r[k] for k in FIELDS]
        if iid in existing:
            con.execute(f"UPDATE feed SET {', '.join(f'{k} = ?' for k in FIELDS)}, removed_at = NULL WHERE id = ?", (*vals, iid))
            continue
        # 첫 수집에서 못 읽은 게시판의 옛 글이 나중에 들어와도 '새 글'이 아니다 (강의자료는 하루 한 줄로 묶여 그대로 둔다).
        # old = 게시판 이름을 공지로 읽기 전부터 있던 게시판 (collect.note_old_boards)
        baseline = not closed or r.get("old", False) or (r["kind"] != "material" and (r["posted_at"] or ts) < old_before)
        con.execute(f"INSERT INTO feed (id, {', '.join(FIELDS)}, first_seen, read_at, notified, baseline) "
                    f"VALUES (?, {', '.join('?' for _ in FIELDS)}, ?, ?, ?, ?)",
                    (iid, *vals, ts, ts if baseline else None, int(baseline), int(baseline)))
        new, old = new + (not baseline), old + baseline
    gone = [iid for iid, r in existing.items() if iid not in rows and not r["removed_at"]]
    con.executemany("UPDATE feed SET removed_at = ? WHERE id = ?", [(ts, i) for i in gone])
    store.set_meta(con, "feed_stamp", stamp)
    if complete and not closed:
        store.set_meta(con, "feed_baselined", ts)
    if new or old or gone:
        store.set_meta(con, "feed_updated_at", datetime.now().isoformat(timespec="milliseconds"))
    return {"new": new, "baseline": old, "removed": len(gone), "skipped": False}


# ---------------------------------------------------------------- 보기

def _short(course: str) -> str:
    return re.sub(r"\s*\[\d+\]\s*\([A-Za-z0-9]+\)\s*$", "", course or "").strip()


def _body(path: str) -> str:
    """수집기가 쓴 글 .md → 본문 (머리 목록·첨부 목록 빼고)."""
    try:
        lines = _abs(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    try:
        i = lines.index("## 본문")
        return "\n".join(lines[i + 1:]).strip()
    except ValueError:
        return "\n".join(l for l in lines[1:] if not l.startswith("- ") and not l.startswith("#")).strip()


def _semester(r: sqlite3.Row, book: Book) -> tuple[str, bool]:
    """(학기, 지난 학기 것이지만 지금 학기 화면에도 보일 것인가)."""
    sid = book.semester(r["course_id"], r["posted_at"], r["fetched_at"], r["first_seen"])
    return sid, book.carries(sid, semesters.parse_dt(_order_key(r)), True)


def view(r: sqlite3.Row, full: bool = False, book: Optional[Book] = None) -> dict:
    body = _body(r["path"]) if r["kind"] != "material" else ""
    flat = " ".join(body.split())
    out = {
        "id": r["id"], "kind": r["kind"], "kindLabel": KIND_LABEL.get(r["kind"], r["kind"]), "course": r["course"],
        "courseId": r["course_id"], "courseShort": _short(r["course"]), "board": r["board"], "title": r["title"], "url": r["url"],
        "postedAt": r["posted_at"], "postedAbout": bool(r["about"]), "fetchedAt": r["fetched_at"], "firstSeen": r["first_seen"],
        "size": r["size"],
        "attachments": json.loads(r["attachments"] or "[]"), "read": bool(r["read_at"]), "isNew": not r["baseline"] and not r["read_at"],
        "removed": bool(r["removed_at"]), "excerpt": flat[:EXCERPT] + ("…" if len(flat) > EXCERPT else ""),
        "localPath": r["path"],
    }
    if book:
        out["semester"], out["carry"] = _semester(r, book)
        out["semesterName"] = terms.short(out["semester"])
        out["courseColor"] = book.color(r["course_id"], r["course"]) or "#64748b"
    if full:
        out["body"] = body
    return out


def _order_key(r: sqlite3.Row) -> str:
    """올라온 순 — e클래스에 올라온 시각(글은 작성일, 파일은 Last-Modified). 모르면 받은 시각. 날짜만 아는 글을 그날 받았으면 받은 시각 —
    자정에 올라온 것으로 치면 방금 본 공지가 그날 글의 맨 아래로 간다."""
    posted, fetched = r["posted_at"] or "", r["fetched_at"] or ""
    if posted.endswith("T00:00:00") and fetched[:10] == posted[:10]:
        return fetched
    return posted or fetched or r["first_seen"] or ""


def _live(con: sqlite3.Connection, book: Book) -> list[tuple[sqlite3.Row, dict]]:
    """살아 있는 글·자료와 그 학기 — [(행, {semester, carry})]."""
    out = []
    for r in con.execute("SELECT * FROM feed WHERE removed_at IS NULL"):
        sid, carry = _semester(r, book)
        out.append((r, {"semester": sid, "carry": carry}))
    return out


def list_items(con: sqlite3.Connection, kind: Optional[str] = None, course: Optional[str] = None,
               unread: bool = False, limit: int = 300, semester: Optional[str] = "all", now: Optional[datetime] = None) -> dict:
    """GET /api/eclass/feed — semester 는 학기 id · None(지금 학기 + 2주 안에 올라온 지난 학기 것) · 'all'(전부). 건수도 그 학기 것만."""
    book = Book(con, now)
    live = _live(con, book)
    sid = semesters.resolve(semester, book.current)
    rows = [r for r, s in live if semesters.in_view(s, sid, book.current)]
    counts = {"all": len(rows), "unread": sum(1 for r in rows if not r["read_at"]), **{k: 0 for k in KINDS}}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    if kind in KINDS:
        rows = [r for r in rows if r["kind"] == kind]
    if course:
        rows = [r for r in rows if course in (r["course_id"], r["course"], _short(r["course"]))]
    if unread:
        rows = [r for r in rows if not r["read_at"]]
    rows.sort(key=_order_key, reverse=True)
    return {"items": [view(r, book=book) for r in rows[:limit]], "counts": counts,
            "updatedAt": store.get_meta(con, "feed_updated_at"), "settings": settings(con),
            "semester": sid, "semesters": semesters.options(book, [s for _, s in live])}


def detail(con: sqlite3.Connection, iid: str) -> Optional[dict]:
    r = con.execute("SELECT * FROM feed WHERE id = ?", (iid,)).fetchone()
    return view(r, full=True, book=Book(con)) if r else None


def mark_read(con: sqlite3.Connection, ids: Optional[list[str]] = None, read: bool = True,
              semester: Optional[str] = "all", now: Optional[datetime] = None) -> int:
    """읽음 표시. ids 를 비우면 그 학기 화면에 보이는 것 전부(semester 는 list_items 와 같다)."""
    ts = datetime.now().isoformat(timespec="seconds")
    if ids is None and semester != "all":
        book = Book(con, now)
        sid = semesters.resolve(semester, book.current)
        ids = [r["id"] for r, s in _live(con, book) if not r["read_at"] and semesters.in_view(s, sid, book.current)]
    if ids is None:
        n = con.execute("UPDATE feed SET read_at = ? WHERE read_at IS NULL", (ts,)).rowcount
    else:
        n = 0
        for i in ids:
            n += con.execute("UPDATE feed SET read_at = ? WHERE id = ?", (ts if read else None, i)).rowcount
    if n:
        store.set_meta(con, "feed_updated_at", datetime.now().isoformat(timespec="milliseconds"))
    return n


def summary(con: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    """배지 숫자 — 지금 학기 화면에 보이는 것만 (예전 학기의 안 읽은 글이 배지에 계속 남지 않게)."""
    book = Book(con, now)
    rows = [r for r, s in _live(con, book) if semesters.in_view(s, book.current, book.current)]
    unread = [r for r in rows if not r["read_at"]]
    return {"total": len(rows), "unread": len(unread), "unreadNotices": sum(1 for r in unread if r["kind"] == "notice"),
            "updatedAt": store.get_meta(con, "feed_updated_at")}


def settings(con: sqlite3.Connection) -> dict:
    s = store.get_json(con, "feed_settings", {}) or {}
    return {k: bool(s.get(k, v)) for k, v in DEFAULT_SETTINGS.items()}


def save_settings(con: sqlite3.Connection, **kw) -> dict:
    cur = settings(con)
    cur.update({k: bool(v) for k, v in kw.items() if k in DEFAULT_SETTINGS and v is not None})
    store.set_json(con, "feed_settings", cur)
    return cur


# ---------------------------------------------------------------- 알림

def deliver(con: sqlite3.Connection, push, now: Optional[datetime] = None) -> int:
    """새 글·자료 → 알림 센터 (kind=eclass). 공지는 한 건씩, 자료실 글·강의자료는 하루치 묶음. 보낸 것은 notified=1.
    push(nid, kind, ref_id, title, body, href, fire_at, missed, upsert) — notify.Push 와 같은 모양."""
    if push is None:
        return 0
    now = now or datetime.now()
    st = settings(con)
    pending = con.execute("SELECT * FROM feed WHERE notified = 0 AND baseline = 0 AND removed_at IS NULL ORDER BY first_seen").fetchall()
    if not pending:
        return 0
    added = 0
    days: dict[str, list[sqlite3.Row]] = {}
    for r in pending:
        if r["kind"] == "notice":
            if st["notices"] and not r["read_at"]:
                excerpt = " ".join(_body(r["path"]).split())[:80]
                if push(f"ec-post:{r['id']}", "eclass", r["id"], f"공지 · {_short(r['course'])} · {r['title']}",
                        excerpt or r["board"], f"/eclass/posts?post={r['id']}", datetime.fromisoformat(r["first_seen"]), False, False):
                    added += 1
        elif st["materials"] and not r["read_at"]:
            days.setdefault(r["first_seen"][:10], []).append(r)
    for day, rows in sorted(days.items()):
        all_rows = con.execute("SELECT * FROM feed WHERE kind != 'notice' AND baseline = 0 AND substr(first_seen, 1, 10) = ? "
                               "ORDER BY first_seen", (day,)).fetchall()
        names = [f"[{_short(x['course'])}] {x['title']}" for x in all_rows]
        body = ", ".join(names[:3]) + (f" 외 {len(names) - 3}건" if len(names) > 3 else "")
        if push(f"ec-new:{day}", "eclass", None, f"새 글·자료 {len(names)}건", body, "/eclass/posts?filter=unread",
                now if day == now.date().isoformat() else datetime.fromisoformat(f"{day}T23:59:00"), False, True):
            added += 1
    con.executemany("UPDATE feed SET notified = 1 WHERE id = ?", [(r["id"],) for r in pending])
    return added
