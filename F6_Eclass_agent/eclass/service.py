"""과제 원장 읽기·쓰기 — 캘린더 이벤트(C1 deadline) · 과제 목록(탭) · 상세 · 내가 체크함 · 소요시간. 표준 라이브러리만.

화면 규칙 (F6 4절 라·마, 7절)
  - 캘린더에는 마감이 있고 사라지지 않은 것만 (마감 없는 과제는 목록에만, 8절)
  - 제출 완료 = e클래스 값. 내가 체크함 = 사용자 값. 둘 다면 제출 완료만 보인다(승격, F6-R32)
  - 탭: 진행 중(미완료 · 마감 전 또는 마감 없음) / 완료(제출 완료 · 내가 체크함) / 지난 마감(미완료 · 마감 지남)
  - 학기 (F6-R60~R64): 기본은 학사일정이 말하는 지금 학기(C1 terms). 지난 학기 것은 학기를 골라서 본다 — 단 아직 마감 전이거나
    마감이 2주 안인 미제출은 지금 학기 화면에도 함께 보인다(carry)
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from . import config as C
from . import reconcile, runs, semesters, store
from .semesters import Book, terms

COURSE_RE = re.compile(r"^(?P<short>.*?)\s*\[(?P<section>\d+)\]\s*\((?P<code>[A-Za-z0-9]+)\)\s*$")
NEW_HOURS = 24                  # 처음 본 지 이 시간 안이면 '새 과제'


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def split_course(name: str) -> dict:
    m = COURSE_RE.match(name or "")
    if not m:
        return {"short": name or "", "section": "", "code": ""}
    return {"short": m.group("short").strip(), "section": m.group("section"), "code": m.group("code")}


def iso(s: Optional[str]) -> Optional[str]:
    """'2026-09-16 16:00' → '2026-09-16T16:00:00' (로컬 시각, tz 없음)."""
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
    return None


def parse_due(s: Optional[str]) -> Optional[datetime]:
    v = iso(s)
    return datetime.fromisoformat(v) if v else None


# ---------------------------------------------------------------- 과목

def _course(cid: str, name: str, url: str, color: str, activities: int, semester: str, current: bool) -> dict:
    parts = split_course(name)
    return {"id": cid, "name": name, "short": parts["short"], "code": parts["code"], "section": parts["section"], "url": url,
            "color": color, "activityCount": activities, "semester": semester, "semesterLabel": terms.label(semester),
            "current": current}


def courses(con: Optional[sqlite3.Connection] = None) -> list[dict]:
    """courses.json → 지금 e클래스 '나의 강의실'에 있는 과목 (색은 목록 순서대로 — 캘린더·출결(F3)이 같은 색을 쓴다).
    semester 는 그 목록의 학기 — 학사일정의 지금 학기보다 늦거나 빠를 수 있다(e클래스는 종강 며칠 뒤에 바뀐다)."""
    if con is None:
        with store.connect() as c:
            return courses(c)
    semesters.ensure(con)
    sid = semesters.eclass_state(con)["semester"]
    book = {r["id"]: r["semester"] for r in con.execute("SELECT id, semester FROM courses")}
    out = []
    for i, c in enumerate(_read(C.COURSES_FILE, []) or []):
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id", i))
        out.append(_course(cid, c.get("name", ""), c.get("url", ""), C.COURSE_PALETTE[i % len(C.COURSE_PALETTE)],
                           len(c.get("activities", []) or []), book.get(cid) or sid or terms.of(None), True))
    return out


def all_courses(con: Optional[sqlite3.Connection] = None) -> list[dict]:
    """모아 온 모든 과목 — 지난 학기 것까지(최근 학기부터). 강의자료(F4)·시험(F5)·출결(F3)이 지난 학기에도 이름·색을 쓴다."""
    if con is None:
        with store.connect() as c:
            return all_courses(c)
    semesters.ensure(con)
    return [{**_course(c["id"], c["name"], c["url"], c["color"], len(c["activities"]), c["semester"], c["current"]),
             "dropped": c["dropped"]} for c in semesters.courses(con)]


# ---------------------------------------------------------------- 보기

def _attachments(raw: str) -> list[dict]:
    try:
        paths = json.loads(raw or "[]")
    except ValueError:
        paths = []
    return [{"name": Path(str(p).replace("\\", "/")).name, "path": str(p)} for p in paths if p]


def view(r: sqlite3.Row, book: Optional[Book], now: datetime) -> dict:
    """원장 한 줄 → 화면용 과제 (목록·상세·캘린더 extendedProps 공용). book = 과목 장부(학기·색), 없으면 날짜로 짐작한다."""
    parts = split_course(r["course"])
    due = parse_due(r["due"])
    submitted = bool(r["submitted"])
    user_done = bool(r["user_done"]) and not submitted
    done = submitted or user_done
    first = datetime.fromisoformat(r["first_seen"]) if r["first_seen"] else None
    att = _attachments(r["attachments"])
    semester = book.semester(r["course_id"], r["due"], r["first_seen"]) if book else terms.of(due or first)
    return {
        "id": r["id"], "cmid": r["cmid"] or "", "title": r["name"], "type": r["type"], "source": r["source"],
        "course": r["course"], "courseId": r["course_id"], "courseShort": parts["short"], "courseCode": parts["code"],
        "courseColor": (book.color(r["course_id"], r["course"]) if book else None) or "#64748b",
        "semester": semester, "semesterName": terms.short(semester),
        # 지난 학기 것이지만 지금 학기 화면에도 보인다 — 제출이 확인되지 않은 것(내가 체크한 것도: 체크하자마자 사라지면 되돌릴 수 없다)
        "carry": book.carries(semester, due, not submitted) if book else False,
        "due": iso(r["due"]), "start": iso(r["start"]), "url": r["url"],
        "status": r["status"], "submitted": submitted, "graded": r["graded"], "description": r["description"],
        "attachments": att, "attachmentCount": len(att),
        "userDone": user_done, "userDoneAt": r["user_done_at"] if user_done else None,
        "promoted": bool(r["promoted_at"]) and submitted, "promotedAt": r["promoted_at"],
        "changed": {"at": r["changed_at"], "before": iso(r["prev_due"])} if r["changed_at"] and r["prev_due"] else None,
        "estimateHours": r["estimate_hours"],
        "firstSeen": r["first_seen"],
        "isNew": bool(first and not r["baseline"] and now - first < timedelta(hours=NEW_HOURS)),
        "removed": bool(r["removed_at"]), "removedAt": r["removed_at"],
        "done": done, "overdue": bool(due and due < now and not done),
        "legacyId": reconcile.legacy_id(r["url"], r["course"], r["name"], r["due"]) if r["due"] else None,
    }


def _rows(con: sqlite3.Connection, include_removed: bool = False) -> list[sqlite3.Row]:
    sql = "SELECT * FROM items" + ("" if include_removed else " WHERE removed_at IS NULL") + " ORDER BY due = '', due, name"
    return con.execute(sql).fetchall()


DEADLINE_BLOCK = timedelta(minutes=30)


def to_event(a: dict) -> dict:
    """과제 → FullCalendar 이벤트 (/api/events 의 kind='deadline'). 마감이 없으면 None 을 돌려주지 않게 호출 쪽에서 거른다.
    시작~마감 기간이 있으면 그 기간, 아니면 **마감 시각에서 끝나는 30분 칸**으로 그린다. 끝을 비워 두면 FullCalendar 가
    기본 1시간을 붙여 23:59 마감이 다음 날 00:59 까지 → 월 보기에서 다음 날 칸까지 막대가 걸쳤다(2026-10-08 팀 점검).
    00:00 마감은 전날 밤(24:00)으로 본다 — '10월 4일 자정까지'(= 10/5 00:00)를 10/4 23:30 ~ 10/5 00:00 으로(끝은 배타적이라
    10/5 칸에는 안 걸친다). 그 밖의 새벽 마감은 그날 0시보다 앞당기지 않는다(전날 칸에 걸치지 않게).
    화면의 시각 표시는 마감 시각('24:00' 포함, CalendarView). 실제 마감은 extendedProps.due 그대로."""
    due, begin = parse_due(a["due"]), parse_due(a["start"])
    if due and begin and begin < due:
        start, end = a["start"], a["due"]
    elif due:
        b = due - DEADLINE_BLOCK
        if (due.hour, due.minute) != (0, 0):
            b = max(b, due.replace(hour=0, minute=0, second=0, microsecond=0))
        start, end = b.strftime("%Y-%m-%dT%H:%M:%S"), a["due"]
    else:
        start, end = a["start"] or a["due"], None
    return {
        "id": a["id"], "title": a["title"], "start": start, "end": end,
        "allDay": False, "editable": False,
        "extendedProps": {"kind": "deadline", **{k: v for k, v in a.items() if k not in ("id", "title", "start")}},
    }


def calendar_events(con: sqlite3.Connection, now: Optional[datetime] = None) -> list[dict]:
    """마감이 있는 과제 전부 — 지난 학기 것도 캘린더에는 그대로 남는다(지난 달을 넘겨 보면 보인다)."""
    now = now or datetime.now()
    book = Book(con, now)
    return [to_event(view(r, book, now)) for r in _rows(con) if r["due"]]


def tab_of(a: dict) -> str:
    if a["done"]:
        return "done"
    return "past" if a["overdue"] else "open"


def list_assignments(con: sqlite3.Connection, tab: Optional[str] = None, course: Optional[str] = None,
                     include_removed: bool = False, now: Optional[datetime] = None, semester: Optional[str] = None) -> dict:
    """GET /api/assignments — 학기·탭·과목으로 거른 목록과 탭별 건수. 순서: 진행 중·지난 마감은 마감 순, 완료는 최근 순.
    semester 를 비우면 지금 학기(+ 이어지는 지난 학기 것), 'all' 이면 모은 것 전부."""
    now = now or datetime.now()
    book = Book(con, now)
    every = [view(r, book, now) for r in _rows(con, include_removed)]
    sid = semesters.resolve(semester, book.current)
    items = [a for a in every if semesters.in_view(a, sid, book.current)]
    if course:
        items = [a for a in items if course in (a["courseId"], a["courseShort"], a["course"])]
    counts = {"open": 0, "done": 0, "past": 0}
    for a in items:
        if not a["removed"]:
            counts[tab_of(a)] += 1
    if tab in ("open", "done", "past"):
        items = [a for a in items if tab_of(a) == tab and not a["removed"]]
        if tab != "open":
            items.sort(key=lambda a: a["due"] or "", reverse=True)
    return {"items": items, "counts": counts, "updatedAt": store.get_meta(con, "updated_at"), "semester": sid,
            "semesters": semesters.options(book, [a for a in every if not a["removed"]])}


def detail(con: sqlite3.Connection, iid: str, now: Optional[datetime] = None) -> dict:
    r = con.execute("SELECT * FROM items WHERE id = ?", (iid,)).fetchone()
    if not r:
        raise NotFound("과제가 없습니다")
    now = now or datetime.now()
    a = view(r, Book(con, now), now)
    hist = []
    for h in con.execute("SELECT * FROM changes WHERE item_id = ? ORDER BY seq DESC LIMIT 20", (iid,)):
        hist.append({"kind": h["kind"], "at": h["at"], "before": json.loads(h["before"]) if h["before"] else None,
                     "after": json.loads(h["after"]) if h["after"] else None})
    return {**a, "history": hist}


# ---------------------------------------------------------------- 쓰기 (사용자 값)

def patch(con: sqlite3.Connection, iid: str, user_done: Optional[bool] = None, estimate_hours: Any = ...,
          now: Optional[datetime] = None) -> dict:
    """PATCH /api/assignments/{id} — {userDone} 내가 체크함(F6-R30·R33) · {estimatedHours} 소요시간(F7, None 이면 기본값으로)."""
    now = now or datetime.now()
    r = con.execute("SELECT * FROM items WHERE id = ?", (iid,)).fetchone()
    if not r:
        raise NotFound("과제가 없습니다")
    sets: dict[str, Any] = {}
    if user_done is not None:
        sets["user_done"] = int(bool(user_done))
        sets["user_done_at"] = now.isoformat(timespec="seconds") if user_done else None
        store.add_change(con, iid, "user_done" if user_done else "user_undone", notified=True)
    if estimate_hours is not ...:
        if estimate_hours is not None:
            try:
                estimate_hours = float(estimate_hours)
            except (TypeError, ValueError):
                raise Invalid("소요시간은 숫자여야 합니다")
            if not 0.25 <= estimate_hours <= 200:
                raise Invalid("소요시간은 0.25 ~ 200 시간 사이여야 합니다")
        sets["estimate_hours"] = estimate_hours
    if sets:
        con.execute(f"UPDATE items SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?", (*sets.values(), iid))
        store.touch(con)
    r = con.execute("SELECT * FROM items WHERE id = ?", (iid,)).fetchone()
    return view(r, Book(con, now), now)


def migrate_legacy(con: sqlite3.Connection, user_done: dict[str, bool], estimates: dict[str, float],
                   now: Optional[datetime] = None) -> dict:
    """브라우저에만 있던 '내가 체크함'·소요시간(예전 id 또는 새 id 기준)을 원장으로 옮긴다. 이미 서버에 값이 있으면 서버가 이긴다."""
    now = now or datetime.now()
    by_key: dict[str, sqlite3.Row] = {}
    for r in _rows(con, include_removed=True):
        by_key[r["id"]] = r
        if r["due"]:
            by_key[reconcile.legacy_id(r["url"], r["course"], r["name"], r["due"])] = r
    moved = {"userDone": 0, "estimates": 0, "unmatched": 0}
    for key, v in (user_done or {}).items():
        r = by_key.get(key)
        if r is None:
            moved["unmatched"] += 1
        elif v and not r["user_done"]:
            con.execute("UPDATE items SET user_done = 1, user_done_at = ? WHERE id = ?", (now.isoformat(timespec="seconds"), r["id"]))
            moved["userDone"] += 1
    for key, h in (estimates or {}).items():
        r = by_key.get(key)
        if r is None:
            moved["unmatched"] += 1
            continue
        try:
            h = float(h)
        except (TypeError, ValueError):
            continue
        if r["estimate_hours"] is None and 0.25 <= h <= 200:
            con.execute("UPDATE items SET estimate_hours = ? WHERE id = ?", (h, r["id"]))
            moved["estimates"] += 1
    if moved["userDone"] or moved["estimates"]:
        store.touch(con)
    return moved


# ---------------------------------------------------------------- 요약

def summary(con: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    """/api/status 의 F6 칸 — 기능 타일 숫자와 updatedAt. 숫자는 지금 학기 화면에 보이는 것만 센다(지난 학기 것이 배지에 쌓이지 않게)."""
    now = now or datetime.now()
    soon_until = now + timedelta(days=3)
    book = Book(con, now)
    every = [view(r, book, now) for r in _rows(con)]
    open_n = soon = overdue = new = total = 0
    for a in every:
        if not semesters.in_view(a, book.current, book.current):
            continue
        total += 1
        if a["done"]:
            continue
        due = parse_due(a["due"])
        if a["overdue"]:
            overdue += 1
            continue
        open_n += 1
        if due and due <= soon_until:
            soon += 1
        if a["isNew"]:
            new += 1
    state = semesters.eclass_state(con)
    return {"updatedAt": store.get_meta(con, "updated_at"), "reconciledAt": store.get_meta(con, "reconciled_at"),
            "counts": {"total": total, "open": open_n, "soon": soon, "overdue": overdue, "new": new},
            "semester": book.current, "semesters": semesters.options(book, every),
            "list": {**state, "semesterLabel": terms.label(state["semester"])}}     # e클래스 '나의 강의실'이 지금 보여 주는 학기·과목 수


def ensure_reconciled(con: sqlite3.Connection) -> Optional[dict]:
    """수집 JSON 이 원장보다 새로우면 반영한다 (runner 가 반영하지 못한 경우의 안전망). 반영했으면 결과.
    앱을 올린 뒤 처음이면 과목의 학기를 짚어 두고, 학기가 바뀔 때 사라짐으로 돌렸던 과제를 되돌린다(semesters.ensure).
    수집기는 마감을 먼저 적고 파일을 계속 받는다(2026-12-31) — 도는 중이면 끝난 뒤 수집기가 반영하게 둔다(여기서 먼저 하면 '새 과제 N건'이
    0건이 된다). 처음 들여올 때는 기다리지 않는다 — 파일을 다 받기 전에도 마감이 보이게."""
    semesters.ensure(con)
    if reconcile.stale(con) and not (store.get_meta(con, "baselined") and runs.live_lock()):
        return reconcile.apply(con, full=False)
    return None
