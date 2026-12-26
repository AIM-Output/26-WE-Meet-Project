"""지금 학기 — C1 `calendar_core` 의 학기 규칙(terms)과 '왜 비었는지'(empty)를 화면에 넘겨준다 (전역 결정 G8).

화면의 기본 학기·학기 이름·빈 화면의 이유는 전부 여기서 나온 값 하나를 쓴다. 기능마다 따로 정하면 학기가 바뀌는 날 화면끼리 말이 달라진다.
  - /api/status 의 `term` — 오늘의 학기 + 이번 학기 과목 수 + (과목이 없으면) 그 까닭
  - /api/courses?semester= — 학기별 과목 목록

지난 학기 과목은 지우지 않는다(F6 의 courses 표) — 학기를 고르면 그대로 보인다.
"""
from __future__ import annotations

from typing import Optional

from . import calendar_events, eclass_data, student_profile
from . import config as C

SEMESTER = r"^(all|\d{4}-(1|S|2|W))$"            # 학기 id (C1 calendar_core.terms) · all = 모은 것 전부


def _core():
    """(terms, empty) — C1 을 못 불러왔으면 None."""
    if not calendar_events.c1:
        return None
    from calendar_core import empty, terms      # type: ignore[import-not-found]
    return terms, empty


def _known() -> list[dict]:
    """모아 온 과목 — 수강 취소한 것은 뺀다."""
    return [c for c in eclass_data.load_all_courses() if not c.get("dropped")]


def _now(rows: list[dict], current: str, terms) -> list[dict]:
    """이번 학기 과목 — e클래스가 먼저 다음 학기로 넘어갔으면 그 과목도 같이(곧 들을 과목이다)."""
    return [c for c in rows if c["semester"] == current
            or (c["current"] and terms.sort_key(c["semester"]) > terms.sort_key(current))]


def courses(semester: Optional[str] = None) -> list[dict]:
    """과목 목록 — 비우면 이번 학기, 'all' 은 전부, 학기 id 면 그 학기."""
    core, rows = _core(), _known()
    if core is None or semester == "all":
        return rows
    return [c for c in rows if c["semester"] == semester] if semester else _now(rows, core[0].of(None), core[0])


def today() -> dict:
    """화면의 term 칸과 **같은 값** — C4 브리핑이 '오늘 수업이 없는 까닭'에 쓴다 (C4-R18). 까닭을 브리핑이 따로 만들면 화면과 다른 말을
    하게 된다(연결 전·휴학인데 '계절학기에 듣는 과목이 없습니다'). 실패는 그대로 올린다 — 브리핑이 '못 읽은 재료'로 적는다."""
    return _build(eclass_data.status_block())


def block(eclass: Optional[dict] = None) -> dict:
    """/api/status 의 term 칸.

    {available, …terms.at(오늘), courses, semesters, spans, eclass, watching, reason}
      courses    이번 학기 과목 수
      semesters  과목이 있는 학기 + 지금 학기 [{id, label, name, current, start, end, count(과목 수)}]
      spans      캘린더 '학기' 보기가 한 화면에 놓을 달 [{id, label, from, to, since}] — 2학기 9~12월 (C1-R04)
      eclass     마지막으로 본 e클래스 목록 {semester, label, courses, checkedAt}
      watching   과목은 있는데 화면이 비었을 때 덧붙이는 문장 ('겨울 계절학기 과목 1개를 보고 있습니다. 수업은 …')
      reason     이번 학기 과목이 하나도 없을 때만 — {code, title, short, text, action} (calendar_core.empty). 과목 화면들이 이 말을 그대로 쓴다
    """
    if _core() is None:
        return {"available": False}
    try:
        return _build(eclass)
    except Exception as e:                      # noqa: BLE001 — 학기 계산 문제로 /api/status 전체가 500 이 되지 않게
        C.log_exc("terms.block")
        return {"available": False, "error": f"{type(e).__name__}: {e}"}


def _build(eclass: Optional[dict]) -> dict:
    terms, empty = _core()                      # type: ignore[misc]
    t, rows = terms.at(), _known()
    mine = _now(rows, t["id"], terms)
    counts: dict[str, int] = {}
    for c in rows:
        counts[c["semester"]] = counts.get(c["semester"], 0) + 1
    seen = (eclass or {}).get("list") or {}
    reason = None
    if not mine:
        reason = empty.no_courses(
            t, connected=bool(seen.get("checkedAt")) or bool(rows),
            enrollment=(student_profile.get_profile() or {}).get("enrollment"),
            eclass_semester=seen.get("semester"), checked_at=seen.get("checkedAt"))
    here = [c for c in mine if c["semester"] == t["id"]]
    ahead = None if here or not mine else max((c["semester"] for c in mine), key=terms.sort_key)
    return {"available": True, **t, "courses": len(mine), "semesters": terms.options(counts, t["id"], counts),
            "spans": terms.spans(), "eclass": seen or None, "watching": empty.watching(t, len(here or mine), ahead) if mine else None, "reason": reason}
