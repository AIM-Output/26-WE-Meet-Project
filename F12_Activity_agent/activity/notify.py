"""알림 — 대시보드 알림 센터(F1 notifications 표, kind=opportunity)로 넣는다. 백엔드가 /api/status(1분마다)에서 deliver 를 부른다.

  - 새 공지(첫 수집 = 기준선 이후) 중 **'내 관심사'만 즉시** (F12-R30) · 관련 있음·관심 밖·끝난 공지는 알리지 않는다
  - 즉시 알림은 **하루 5건까지**, 넘으면 그날 묶음 한 줄 '관심 기회 N건이 더 있습니다'를 고쳐 쓴다 (F12-R31)
  - 마감 D-3 — 담아 둔 것만 (09:00 이후 첫 배달, 그날 앱을 켜지 않았으면 마감 전에 켰을 때 — F12-R32. 초안 대기·제출 예정의
    D-1 은 2026-11-19 초안 폐기로 없앴다)
  - 같은 공지로 두 번 알리지 않는다 — user_state.alerted_at · deadline_alerts (F12-R33)
  - **관심사가 비어 있으면 알리지 않는다** (F12-R14) — 그동안 들어온 글도 '본 것'으로 표시해 관심사를 고른 순간 알림이 쏟아지지 않게
  - 다른 게시판은 되는데 잇달아 못 읽는 게시판이 생기면 한 번 (요구사항정의서 F13 8절, service.broken_sources)
알림을 누르면 그 공지 상세(/opportunities?item=…)로 간다.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Callable, Optional
from urllib.parse import quote

from . import config as C
from . import interests as I
from . import service, store
from scholarship.notify import broken_line, d_day, due_step, sent       # 마감 알림을 보낼 때와 고장 안내 문장은 F11 과 같은 규칙

Push = Callable[..., None]    # (nid, ref_id, title, body, href, upsert=False)


def _href(nid: str) -> str:
    return f"/opportunities?item={quote(nid, safe='')}"


def _deadline(i: dict, step: int, left: int) -> tuple[str, str, str]:
    """마감 알림 한 줄 (id, 제목, 본문) — 배달과 미리 보기가 같은 줄을 만든다. step = 몇째 알림(D-3), left = 실제로 남은 날."""
    what, how = ("행사", "신청이 필요한지 원문에서 확인하세요") if i["isEvent"] else ("신청 마감", "신청은 본인이 직접 합니다")
    return (f"opp:dl:{i['id']}:{i['deadline'][:10]}:d{step}", f"{what} {d_day(left)} · {i['title'][:50]}",
            f"{i['progressLabel']} — {how}")


def _begun(i: dict) -> bool:
    """이미 시작한 행사 — 첫날이 지나면 deadline 이 끝나는 날로 바뀐다. 이틀 넘는 행사가 시작한 뒤에 '행사 D-3' 이 한 번 더 가지 않게."""
    return bool(i["isEvent"] and (i["period"] or {}).get("day") != i["deadline"])


def planned(con: sqlite3.Connection, profile: Optional[dict], start: datetime, end: datetime) -> list[dict]:
    """start 뒤 end 까지 울릴 마감 알림 — 휴대폰에 미리 맡겨 두면 PC 가 꺼져 있어도 제때 울린다 (C5)."""
    if not any(s["progress"] == "saved" for s in store.states(con).values()):
        return []                                        # 등급은 공지 전부를 훑어 매긴다 — 담아 둔 것이 없으면 할 일이 없다
    h, m = (int(x) for x in C.ALERT_TIME.split(":"))
    out = []
    for i in service.evaluate(con, profile, start.date()):
        if i["progress"] != "saved" or i["daysLeft"] is None or _begun(i):
            continue
        for days in C.SAVED_DEADLINE_DAYS:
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
    fresh = [i for i in items if (i["firstSeen"] or "") > baseline and not (states.get(i["id"]) and states[i["id"]]["alerted_at"])]
    on = I.is_set(I.from_profile(profile))
    hits = [i for i in fresh if on and i["grade"] == "match" and i["status"] == "open"]
    stamp = store.now_iso()
    for i in fresh:
        store.put_state(con, i["id"], alerted_at=stamp)
    day = now.date().isoformat()
    count = store.loads(store.get_meta(con, "alert_day"), {}) or {}
    if count.get("date") != day:
        count = {"date": day, "count": 0, "bundled": 0}
    for i in hits:
        if count["count"] < C.DAILY_ALERT_MAX:
            dd = f" · D-{i['daysLeft']}" if i["daysLeft"] is not None and i["daysLeft"] >= 0 else ""
            why = ", ".join(i["chips"][:3])
            push(f"opp:new:{i['id']}", i["id"], f"[{i['categoryLabel'] or '대외활동'}] {i['title'][:60]}",
                 f"{i['org'] or ''}{dd}{f' · {why}' if why else ''}".strip(" ·"), _href(i["id"]))
            count["count"] += 1
        else:
            count["bundled"] += 1
        n += 1
    if count.get("bundled"):
        push(f"opp:bundle:{day}", "bundle", f"관심 기회 {count['bundled']}건이 더 있습니다",
             f"오늘 내 관심사에 맞는 새 공지가 {C.DAILY_ALERT_MAX}건을 넘었습니다 — 목록에서 모아 보세요", "/opportunities",
             upsert=True)
    store.set_meta(con, "alert_day", json.dumps(count))
    h, m = (int(x) for x in C.ALERT_TIME.split(":"))
    if (now.hour, now.minute) >= (h, m):
        for i in items:
            st = states.get(i["id"])
            step = due_step(i, st, C.SAVED_DEADLINE_DAYS, now) if i["progress"] == "saved" and not _begun(i) else None
            if step is None:
                continue
            nid, title, body = _deadline(i, step, i["daysLeft"])
            push(nid, i["id"], title, body, _href(i["id"]))
            store.put_state(con, i["id"], deadline_alerts=json.dumps(sent(st) + [f"{i['deadline'][:10]}:d{step}"]))
            n += 1
    broken = store.newly_broken(con, service.broken_sources(con, profile))
    if broken:
        title, body = broken_line(broken, "대외활동")
        push(f"opp:src:{stamp}", "source", title, body, "/opportunities?tab=sources")
        n += 1
    return n
