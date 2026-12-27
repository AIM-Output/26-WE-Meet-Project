"""e클래스 과목의 학기 (전역 결정 G8 · F6-R60~R65). 표준 라이브러리만 — 학기 계산은 C1 calendar_core.terms.

왜 필요한가 (2026-12-23 실측): e클래스 '나의 강의실'은 종강 며칠 뒤 목록이 **통째로** 새 학기로 바뀐다('2026년 겨울학기'). 예전 코드는
목록에서 빠진 과목을 '중도 취소'로 보고 그 과목의 과제를 전부 사라짐(removed)으로 돌려 지난 학기가 화면에서 없어졌다. 그래서

  - 과목마다 **어느 학기의 과목인지** 적어 둔다(eclass.db 의 courses 표). 지난 학기 과목은 지우지 않는다 — 이름·색·활동도 남는다.
  - 목록의 학기가 바뀐 것과 같은 학기 안에서 과목이 빠진 것(수강 취소)을 가른다. 앞의 것은 기록을 그대로 두고, 뒤의 것만 사라짐이다.
  - 방금 끝난 학기는 TERM_GRACE_DAYS 동안 계속 모은다(watch) — 늦은 제출·채점·성적 이의신청 공지가 그때 올라온다.

e클래스 목록의 학기는 ① 화면 머리글(collect 가 deadlines.json 의 semester 에 적는다) ② 목록에 있는 과목이 전에 어느 학기였는지
③ 둘 다 모르면 그 수집이 돈 날짜의 학기로 정한다.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Optional

from . import config as C
from . import store

from calendar_core import terms  # noqa: E402 — config 가 C1 폴더를 sys.path 에 넣는다

VERSION = "1"                                   # 올리면 예전 원장에서 과목 학기를 다시 짚어 낸다 (backfill)
MOD_RE = re.compile(r"/mod/([a-z0-9_]+)/view\.php\?id=(\d+)")
COURSE_URL = C.BASE_URL + "/course/view.php?id={cid}"
# 학기 말 어느 수집에서 목록이 새 학기로 넘어갔는지 — 종강 며칠 전에 바뀌는 경우까지 본다 (restore)
FLIP_EARLY_DAYS = 7


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def parse_dt(s: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(s or "").strip().replace(" ", "T"))
    except ValueError:
        return None


# ---------------------------------------------------------------- 과목 장부

class Book:
    """과목 id → 학기·색·이름. 지난 학기 과목까지 — 화면이 지난 학기 과제·자료에도 같은 색·이름을 쓴다."""

    def __init__(self, con: sqlite3.Connection, now: Optional[datetime] = None):
        self.now = now or datetime.now()
        self.current = terms.of(self.now)       # 학사일정이 말하는 지금 학기 — 화면의 기본 학기
        self.rows: dict[str, sqlite3.Row] = {r["id"]: r for r in con.execute("SELECT * FROM courses")}
        self._color = {r["name"]: r["color"] for r in self.rows.values()} | {i: r["color"] for i, r in self.rows.items()}

    def color(self, course_id: str, name: str = "") -> Optional[str]:
        return self._color.get(course_id) or self._color.get(name)

    def semester(self, course_id: str, *dates: Any) -> str:
        """과목의 학기. 과목을 모르면(과목 없는 캘린더 일정 등) 그 항목의 날짜로."""
        r = self.rows.get(course_id or "")
        if r:
            return r["semester"]
        d = next((x for x in map(parse_dt, dates) if x), None)
        return terms.of(d) if d else self.current

    def is_later(self, sid: str) -> bool:
        """지금 학기보다 뒤 — e클래스가 종강 전에 새 학기로 먼저 넘어간 경우. 이번 화면에 같이 보인다."""
        return terms.sort_key(sid) > terms.sort_key(self.current)

    def carries(self, sid: str, when: Optional[datetime], open_item: bool) -> bool:
        """지난 학기 것인데도 지금 학기 화면에 함께 보일 것인가 — 놓치면 안 되는 것은 학기가 바뀌었다고 숨기지 않는다.
        when = 마감(과제) 또는 올라온 시각(글·자료). open_item = 제출이 확인되지 않았는가(글이면 늘 참)."""
        if sid == self.current:
            return False
        if self.is_later(sid):
            return True
        return bool(open_item and when and when >= self.now - timedelta(days=C.CARRY_DAYS))


def in_view(row: dict, sid: Optional[str], current: str) -> bool:
    """학기 sid 화면에 보이는가 — 그 학기 것 + (지금 학기 화면이면) 이어지는 지난 학기 것. sid=None 은 전부."""
    return sid is None or row["semester"] == sid or (sid == current and row["carry"])


def resolve(sid: Optional[str], current: str) -> Optional[str]:
    """API 의 semester 값 → 학기 id. 비우면 지금 학기, 'all' 은 전부(None)."""
    if sid == "all":
        return None
    return sid if terms.valid(sid) else current


def options(book: Book, rows: Iterable[dict]) -> list[dict]:
    """학기 선택 목록 — 자료나 과목이 있는 학기 + 지금 학기. count 는 그 학기 화면에 보일 건수(지금 학기는 이어지는 것 포함)."""
    rows = list(rows)
    ids = {r["semester"] for r in rows} | {r["semester"] for r in book.rows.values()}
    ids = {i for i in ids if not book.is_later(i)}
    return terms.options(ids, book.current, {i: sum(1 for r in rows if in_view(r, i, book.current)) for i in ids | {book.current}})


def courses(con: sqlite3.Connection, now: Optional[datetime] = None) -> list[dict]:
    """모아 온 모든 과목 — 최근 학기부터, 학기 안에서는 e클래스 목록 순서."""
    book = Book(con, now)
    listed = _listed(con)
    rows = sorted(book.rows.values(), key=lambda r: (*(-x for x in terms.sort_key(r["semester"])), r["seq"]))
    return [{"id": r["id"], "name": r["name"], "url": r["url"], "color": r["color"], "semester": r["semester"],
             "current": r["id"] in listed, "dropped": bool(r["dropped_at"]), "activities": json.loads(r["activities"] or "[]")}
            for r in rows]


def _listed(con: sqlite3.Connection) -> set[str]:
    return set(store.get_json(con, "eclass_courses", []) or [])


def eclass_state(con: sqlite3.Connection) -> dict:
    """마지막으로 본 e클래스 목록 — {semester, label, courses, checkedAt}. 한 번도 못 봤으면 semester=None."""
    s = store.get_json(con, "eclass_semester", {}) or {}
    return {"semester": s.get("id"), "label": s.get("label") or "", "courses": len(_listed(con)), "checkedAt": s.get("at")}


# ---------------------------------------------------------------- 수집 결과 → 과목 장부

def list_semester(con: sqlite3.Connection, listed: list[dict], header: Any, when: datetime) -> str:
    """e클래스 '나의 강의실'이 보여 준 학기 id. header = {'id', 'label'} (collect 가 화면 머리글에서 읽은 것, 없을 수 있다)."""
    sid = (header or {}).get("id") if isinstance(header, dict) else None
    if terms.valid(sid):
        return sid
    ids = {str(c.get("id")) for c in listed}
    known = Counter(r["semester"] for r in con.execute("SELECT id, semester FROM courses") if r["id"] in ids)
    if known:
        return known.most_common(1)[0][0]
    # 머리글이 없는데 전에 보던 과목이 하나도 안 남고 새 과목만 있다 = 학기가 넘어갔다 (종강 전에 먼저 바뀐 경우까지)
    today, before = terms.of(when), eclass_state(con)["semester"]
    if ids and before and _listed(con) and terms.sort_key(before) >= terms.sort_key(today):
        return terms.shift(before, 1)
    return today


def sync(con: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    """courses.json(이번 목록)·courses_past.json(함께 본 지난 학기 과목) → courses 표.
    {current: e클래스 목록의 학기, listed: 목록의 과목 id, visited: 이번에 과목 화면을 본 id, semesterOf: {과목 id: 학기}}"""
    now = now or datetime.now()
    ts = now.isoformat(timespec="seconds")
    dl = _read(C.DEADLINES_FILE, {})
    dl = dl if isinstance(dl, dict) else {}
    listed = [c for c in _read(C.COURSES_FILE, []) or [] if isinstance(c, dict) and c.get("id")]
    past = [c for c in _read(C.PAST_COURSES_FILE, []) or [] if isinstance(c, dict) and c.get("id")]
    when = parse_dt(dl.get("updated_at")) or now
    current = list_semester(con, listed, dl.get("semester"), when)
    have = {r["id"]: r for r in con.execute("SELECT * FROM courses")}
    for i, c in enumerate(listed):
        cid = str(c["id"])
        vals = {"semester": current, "name": c.get("name") or "", "url": c.get("url") or COURSE_URL.format(cid=cid),
                "color": C.COURSE_PALETTE[i % len(C.COURSE_PALETTE)], "seq": i,
                "activities": json.dumps(c.get("activities") or [], ensure_ascii=False), "last_seen": ts, "dropped_at": None}
        _upsert(con, cid, vals, have, ts)
    for c in past:                              # 학기·색·순서는 그 학기 때 것 그대로
        cid = str(c["id"])
        if cid in have:
            _upsert(con, cid, {"name": c.get("name") or have[cid]["name"],
                               "activities": json.dumps(c.get("activities") or [], ensure_ascii=False), "last_seen": ts}, have, ts)
    ids = [str(c["id"]) for c in listed]
    # 같은 학기인데 목록에서 빠졌다 = 수강 취소. 학기가 넘어간 것이면 그 과목들의 학기가 current 와 다르다
    for cid, r in have.items():
        if r["semester"] == current and cid not in ids and not r["dropped_at"]:
            con.execute("UPDATE courses SET dropped_at = ? WHERE id = ?", (ts, cid))
    if listed or C.COURSES_FILE.exists():
        header = dl.get("semester") if isinstance(dl.get("semester"), dict) else {}
        store.set_json(con, "eclass_semester", {"id": current, "label": header.get("label") or "", "at": when.isoformat(timespec="seconds")})
        store.set_json(con, "eclass_courses", ids)
    return {"current": current, "listed": set(ids), "visited": set(ids) | {str(c["id"]) for c in past},
            "semesterOf": {r["id"]: r["semester"] for r in con.execute("SELECT id, semester FROM courses")}}


def _upsert(con: sqlite3.Connection, cid: str, vals: dict, have: dict, ts: str) -> None:
    if cid in have:
        con.execute(f"UPDATE courses SET {', '.join(f'{k} = ?' for k in vals)} WHERE id = ?", (*vals.values(), cid))
    else:
        cols = {"id": cid, **vals, "first_seen": ts}
        con.execute(f"INSERT INTO courses ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", tuple(cols.values()))


def watch(con: sqlite3.Connection, listed: list[dict], header: Any = None, now: Optional[datetime] = None) -> list[dict]:
    """이번 수집에서 함께 볼 지난 학기 과목 — 목록에서 빠졌고, 끝난 지 TERM_GRACE_DAYS 안인 학기의 것. 같은 학기인데 빠진 것은
    수강 취소라 보지 않는다."""
    now = now or datetime.now()
    ensure(con, now)
    ids = {str(c.get("id")) for c in listed}
    current = list_semester(con, listed, header, now)
    out = []
    for r in con.execute("SELECT * FROM courses WHERE dropped_at IS NULL ORDER BY seq"):
        p = terms.period(r["semester"])
        if r["id"] in ids or r["semester"] == current or not p or now.date().isoformat() < p["start"]:
            continue
        end = datetime.fromisoformat(p["end"])
        if now.date() <= (end + timedelta(days=C.TERM_GRACE_DAYS)).date():
            out.append({"id": r["id"], "name": r["name"], "url": r["url"], "semester": r["semester"]})
    return out


# ---------------------------------------------------------------- 예전 원장에서 옮겨 오기 (한 번)

def ensure(con: sqlite3.Connection, now: Optional[datetime] = None) -> Optional[dict]:
    """과목 장부가 없던 때의 원장이면 한 번 채운다 — 지난 과목의 학기를 짚고(backfill), 학기가 넘어갈 때 사라짐으로 잘못 돌린 과제를
    되돌린다(restore). 이미 했으면 None."""
    if store.get_meta(con, "terms_version") == VERSION:
        return None
    with store.writing(con):
        if store.get_meta(con, "terms_version") == VERSION:
            return None                          # 기다리는 사이 다른 요청이 채웠다
        now = now or datetime.now()
        n = backfill(con, now)
        state = sync(con, now)
        restored = restore(con, state, now)
        store.set_meta(con, "terms_version", VERSION)
        if n or restored:
            store.touch(con)
        return {"courses": n, "restored": restored}


def backfill(con: sqlite3.Connection, now: datetime) -> int:
    """원장·새 글·받아 둔 파일 기록에 남은 과목 → courses 표. 학기는 그 과목의 날짜들(마감·올라온 날·처음 본 날)이 가장 많이 속한 학기.
    색은 e클래스 목록 순서로 정했으므로(예전 courses.json) 처음 받은 시각 순서로 그 순서를 되살린다 — F3 출결에 저장된 색과 같아진다."""
    seen: dict[str, dict] = {}
    listed = {str(c.get("id")) for c in _read(C.COURSES_FILE, []) or [] if isinstance(c, dict)}

    def add(cid: Any, name: str, dates: tuple, order: str, url: str = "", act: str = "") -> None:
        cid = str(cid or "")
        if not cid:
            return
        c = seen.setdefault(cid, {"name": "", "terms": Counter(), "order": "", "acts": {}})
        c["name"] = c["name"] or name or ""
        for d in filter(None, map(parse_dt, dates)):
            sid = terms.of(d)
            c["terms"][sid] += 1
            if terms.ended_within(terms.shift(sid, -1), d, C.TERM_GRACE_DAYS):     # 막 끝난 학기의 마감·글일 수도 있다
                c["terms"][terms.shift(sid, -1)] += 1
        if order and (not c["order"] or order < c["order"]):
            c["order"] = order
        m = MOD_RE.search(url or "")
        if m:
            c["acts"].setdefault(m.group(2), {"mod": m.group(1), "cmid": m.group(2), "name": act, "title": act,
                                              "section": None, "url": url})

    man = _read(C.MANIFEST_FILE, {}) or {}
    for key, ts in (("files", "downloaded_at"), ("posts", "fetched_at")):
        for e in (man.get(key) or {}).values():
            if isinstance(e, dict):
                add(e.get("course_id"), e.get("course", ""), (), str(e.get(ts) or ""))
    for r in con.execute("SELECT course_id, course, due, first_seen, url, name FROM items ORDER BY rowid"):
        add(r["course_id"], r["course"], (r["due"], r["first_seen"]), "9" + r["first_seen"], r["url"], r["name"])
    for r in con.execute("SELECT course_id, course, posted_at, fetched_at, first_seen, url, board FROM feed ORDER BY rowid"):
        add(r["course_id"], r["course"], (r["posted_at"] or r["fetched_at"],), "9" + r["first_seen"], r["url"], r["board"])

    def pick(cid: str) -> str:
        """가장 많이 나온 학기. 같으면 지금 목록에 있는 과목은 늦은 학기, 목록에서 빠진 과목은 이른 학기."""
        got = seen[cid]["terms"]
        if not got:
            return terms.of(now)
        top = max(got.values())
        same = sorted((s for s, n in got.items() if n == top), key=terms.sort_key)
        return same[-1] if cid in listed else same[0]

    have = {r["id"] for r in con.execute("SELECT id FROM courses")}
    ts = now.isoformat(timespec="seconds")
    by_term: dict[str, list[str]] = {}
    for cid in sorted((c for c in seen if c not in have), key=lambda c: (seen[c]["order"], c)):
        by_term.setdefault(pick(cid), []).append(cid)
    for sid, cids in by_term.items():
        for i, cid in enumerate(cids):
            _upsert(con, cid, {"semester": sid, "name": seen[cid]["name"], "url": COURSE_URL.format(cid=cid),
                               "color": C.COURSE_PALETTE[i % len(C.COURSE_PALETTE)], "seq": i,
                               "activities": json.dumps(list(seen[cid]["acts"].values()), ensure_ascii=False), "last_seen": ts}, {}, ts)
    return sum(map(len, by_term.values()))


def restore(con: sqlite3.Connection, state: dict, now: datetime) -> int:
    """학기가 넘어갈 때 '사라짐'으로 잘못 돌린 과제 되돌리기. 아래가 모두 맞는 묶음만 —
    과목이 지금 목록에 없고 학기도 다르다 · 그 학기에서 마지막으로 사라진 묶음이고 그 뒤에 살아 있는 과제가 없다(학기 중 삭제·수강 취소와 가른다)
    · 사라진 날이 종강 무렵 이후다. 알림은 보내지 않는다."""
    ts = now.isoformat(timespec="seconds")
    groups: dict[str, list[sqlite3.Row]] = {}
    for r in con.execute("SELECT * FROM items WHERE course_id != ''"):
        sid = state["semesterOf"].get(r["course_id"])
        if sid and sid != state["current"] and r["course_id"] not in state["listed"]:
            groups.setdefault(sid, []).append(r)
    n = 0
    for sid, rows in groups.items():
        if any(not r["removed_at"] for r in rows):
            continue
        last = max(r["removed_at"] for r in rows)
        end = parse_dt((terms.period(sid) or {}).get("end"))
        when = parse_dt(last)
        if not when or not end or when < end - timedelta(days=FLIP_EARLY_DAYS):
            continue
        for r in rows:
            if r["removed_at"] == last:
                con.execute("UPDATE items SET removed_at = NULL WHERE id = ?", (r["id"],))
                store.add_change(con, r["id"], "restored", None, {"due": r["due"]}, notified=True, at=ts)
                n += 1
        for cid in {r["course_id"] for r in rows}:      # 학기 중에 통째로 빠졌던 과목 = 수강 취소
            gone = max(r["removed_at"] for r in rows if r["course_id"] == cid)
            if gone != last:
                con.execute("UPDATE courses SET dropped_at = ? WHERE id = ?", (gone, cid))
    return n
