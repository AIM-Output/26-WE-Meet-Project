"""알림 — 대시보드 알림 센터(F1 notifications 표)로 넣는다. 백엔드가 /api/status(1분마다)에서 deliver 를 부른다.

  - 새 공지(첫 수집 = 기준선 이후)가 해당·확인 필요면 즉시 (F11-R70) · 비해당·마감·대상 아님은 알리지 않는다
    한 번에 BUNDLE_OVER 건보다 많으면 한 줄로 묶는다 ('새 장학 공지 7건 — 해당 2 · 확인 필요 5')
  - 신청 마감 D-3 · D-1 (09:00 이후 첫 배달, 그날 앱을 켜지 않았으면 마감 전에 켰을 때) — 사용자가 '신청 예정'(approved)으로
    표시한 건만 (F11-R71, 2026-11-19 초안 폐기로 개정)
  - 같은 공지로 두 번 알리지 않는다 — user_state.alerted_at · deadline_alerts (F11-R72)
  - 상시 장학 목록(catalog)은 알리지 않는다 — 공지가 아니라 늘 있는 안내다
  - 다른 게시판은 되는데 잇달아 못 읽는 게시판이 생기면 한 번 (service.broken_sources)
알림을 누르면 그 공지 상세(/scholarships?item=…)로 간다 (F11-R73).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Callable, Optional
from urllib.parse import quote

from . import config as C
from . import service, store
from .textutil import to_date

Push = Callable[[str, str, str, str, Optional[str]], None]    # (nid, ref_id, title, body, href)


def _href(nid: str) -> str:
    return f"/scholarships?item={quote(nid, safe='')}"


def d_day(left: int) -> str:
    return f"D-{left}" if left else "오늘"


def _deadline(i: dict, step: int, left: int) -> tuple[str, str, str]:
    """마감 알림 한 줄 (id, 제목, 본문) — 배달과 미리 보기가 같은 줄을 만든다. step = 몇째 알림(D-3·D-1), left = 실제로 남은 날."""
    return (f"sch:dl:{i['id']}:{i['deadline'][:10]}:d{step}", f"장학 마감 {d_day(left)} · {i['title'][:50]}",
            f"{i['progressLabel']} — 신청은 본인이 직접 합니다")


def due_step(i: dict, st: Optional[sqlite3.Row], steps: tuple[int, ...], now: datetime) -> Optional[int]:
    """지금 보낼 마감 알림 — D-3·D-1 가운데 하나, 없으면 None. 그날 앱을 켜지 않아 못 보낸 것은 마감 전에 켜면 그때 보낸다
    (예전에는 딱 그날 09시 뒤에 앱이 떠 있어야만 울렸다 — 2026-12-31). F12 도 이 규칙을 쓴다."""
    left, end = i["daysLeft"], i["deadline"]
    step = min((d for d in steps if left is not None and 0 <= left <= d), default=None)
    if step is None or f"{end[:10]}:d{step}" in sent(st) or ("T" in end and datetime.fromisoformat(end) < now):
        return None
    marked = to_date(st["progress_at"]) if st else None
    if left < step and marked and marked > to_date(end) - timedelta(days=step):
        return None                                      # 그날이 지난 뒤에 표시했다 — 마감이 며칠 남았는지 보고 표시한 것이다
    return step


def sent(st: Optional[sqlite3.Row]) -> list[str]:
    return json.loads(st["deadline_alerts"]) if st and st["deadline_alerts"] else []


def broken_line(broken: list[dict], what: str) -> tuple[str, str]:
    """며칠째 못 읽는 게시판 알림 (제목, 본문)."""
    since = to_date(min(b["since"] or "9999" for b in broken))
    names = ", ".join(b["name"] for b in broken[:3]) + (f" 외 {len(broken) - 3}곳" if len(broken) > 3 else "")
    return (f"{what} 게시판 {len(broken)}곳을 읽지 못하고 있습니다",
            f"{names}{f' · {since.month}월 {since.day}일부터' if since else ''} — 그 사이 올라온 글은 홈페이지에서 확인해 주세요")


def planned(con: sqlite3.Connection, profile: Optional[dict], start: datetime, end: datetime) -> list[dict]:
    """start 뒤 end 까지 울릴 마감 알림 — 휴대폰에 미리 맡겨 두면 PC 가 꺼져 있어도 제때 울린다 (C5)."""
    if not any(s["progress"] == "approved" for s in store.states(con).values()):
        return []                                        # 판정은 공지 전부를 훑는다 — 표시한 것이 없으면 할 일이 없다
    h, m = (int(x) for x in C.ALERT_TIME.split(":"))
    out = []
    for i in service.evaluate(con, profile, start.date()):
        if i["progress"] != "approved" or i["daysLeft"] is None:
            continue
        for days in C.DEADLINE_DAYS:
            at = start.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=i["daysLeft"] - days)
            if start < at <= end:
                nid, title, body = _deadline(i, days, days)
                out.append({"id": nid, "title": title, "body": body, "at": at, "until": None})
    return out


def deliver(con: sqlite3.Connection, profile: Optional[dict], push: Push, now: Optional[datetime] = None) -> int:
    now = now or datetime.now()
    baseline = store.get_meta(con, "baseline_at")
    if not baseline:
        return 0
    n = 0
    items = service.evaluate(con, profile, now.date())
    states = store.states(con)
    fresh = [i for i in items if i["kind"] == "notice" and (i["firstSeen"] or "") > baseline
             and not (states.get(i["id"]) and states[i["id"]]["alerted_at"])]
    hits = [i for i in fresh if i["verdict"] in ("eligible", "needs_review")]
    stamp = store.now_iso()
    for i in fresh:
        store.put_state(con, i["id"], alerted_at=stamp)
    if len(hits) > C.BUNDLE_OVER:
        e = sum(1 for i in hits if i["verdict"] == "eligible")
        push(f"sch:new:{stamp}", "bundle", f"새 장학 공지 {len(hits)}건", f"해당 {e} · 확인 필요 {len(hits) - e}", "/scholarships")
        n += 1
    else:
        for i in hits:
            dd = f" · D-{i['daysLeft']}" if i["daysLeft"] is not None and i["daysLeft"] >= 0 else ""
            why = f" · {i['hint']}" if i.get("hint") else ""
            push(f"sch:new:{i['id']}", i["id"], f"[{i['label']}] {i['title'][:60]}", f"{i['org'] or ''}{dd}{why}".strip(" ·"),
                 _href(i["id"]))
            n += 1
    h, m = (int(x) for x in C.ALERT_TIME.split(":"))
    if (now.hour, now.minute) >= (h, m):
        for i in items:
            st = states.get(i["id"])
            step = due_step(i, st, C.DEADLINE_DAYS, now) if i["progress"] == "approved" else None
            if step is None:
                continue
            nid, title, body = _deadline(i, step, i["daysLeft"])
            push(nid, i["id"], title, body, _href(i["id"]))
            store.put_state(con, i["id"], deadline_alerts=json.dumps(sent(st) + [f"{i['deadline'][:10]}:d{step}"]))
            n += 1
    broken = store.newly_broken(con, service.broken_sources(con, profile))
    if broken:
        title, body = broken_line(broken, "장학")
        push(f"sch:src:{stamp}", "source", title, body, "/scholarships?tab=sources")
        n += 1
    return n
