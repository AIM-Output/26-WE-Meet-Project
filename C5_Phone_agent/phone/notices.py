"""PC 의 알림 → 휴대폰에 맡길 목록 (순수 함수). 무엇을 어떤 글로 올리고 언제 울리는지는 전부 여기 있다.

    center    알림 센터의 줄 (F1 notifications 표 — 어느 기능이 넣은 것이든)
    planned   앞으로 울릴 것 {id, kind, title, body, at, until} — id 는 그때 알림 센터에 들어올 줄과 같다

고른 종류(picks.py)의 알림만 넣는다. 알림은 두 가지다.
  - 시각이 정해진 것(과제 · 학사 · 장학 · 대외활동의 마감 알림, 브리핑)은 그 시각에 울린다. 미리 맡겨 두므로 PC 가 꺼져 있어도 온다.
  - 새 소식(새 과제 · 새 글 · 새 장학 · 마감 변경 …)은 PC 가 알게 된 때에 울린다. 밤이면 아침 8시에.
울리지 않고 목록에만 넣는 것: 그 종류를 고르기 전 것 · 휴대폰을 연결하기 전 것 · PC 에서 이미 읽은 것 · 놓친 브리핑.
서버는 같은 id 가 같은 시각이면 다시 울리지 않는다 — 그래서 울릴 시각은 언제 계산해도 같은 값이 나와야 한다.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from . import config as C
from .picks import PICK_OF

_VERDICT = re.compile(r"^\[(해당|확인 필요)\] ")
_DDAY = re.compile(r"\bD-\d+")
_LAST_OK = re.compile(r"마지막 성공 [\d :-]+$")
# 학교의 마감 · 일정에서 나온 시각 — PC 의 시간대가 달라도(교환학생 · 잘못 맞춘 PC) 한국 시각이다. 나머지는 PC 가 겪은 시각이다 (2026-12-31)
_SCHOOL_TIME = ("rem:", "dl:", "sch:dl:", "opp:dl:")
_KST = timezone(timedelta(hours=9))


def _utc(at: datetime, zone: Optional[timezone]) -> str:
    return (at.replace(tzinfo=zone) if zone else at).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _awake(at: datetime) -> datetime:
    if C.QUIET_TO <= at.hour < C.QUIET_FROM:
        return at
    morning = at.replace(hour=C.QUIET_TO, minute=0, second=0, microsecond=0)
    return morning + timedelta(days=1) if at.hour >= C.QUIET_FROM else morning


def _times(row: dict) -> tuple[datetime, Optional[datetime]]:
    """(목록에 보일 시각, 울릴 시각)."""
    nid, due, came = row["id"], datetime.fromisoformat(row["fire_at"]), datetime.fromisoformat(row["delivered_at"])
    if nid.startswith("briefing:"):
        return came, None if row["missed"] else min(came, due + C.BRIEFING_DELAY)
    if nid.startswith(("rem:", "dl:")):
        return due, due
    if nid.startswith(("sch:dl:", "opp:dl:")):            # 그날 9시 뒤 PC 가 처음 볼 때 들어온다 — 휴대폰에는 9시에 맡겨 두었다
        at = came.replace(hour=C.OPPORTUNITY_HOUR, minute=0, second=0)
        return at, at
    return came, _awake(came)


def _words(row: dict) -> tuple[str, str]:
    """PC 에만 두는 말을 뗀다 — 서버에 올리지 않는다.
      - 새 장학의 '[해당]' · '제외 사유 확인': 소득구간 · 장애 · 보훈 같은 내 정보로 판정한 결과다
      - 수집 실패의 오류 원문: PC 폴더 경로(윈도우 계정 이름)가 섞일 수 있고, 휴대폰에서는 할 수 있는 일도 없다"""
    title, body = row["title"], row["body"] or ""
    if row["id"].startswith("dl-sys:streak:"):
        ok = _LAST_OK.search(body)
        return title, "PC에서 수집 원천을 확인해 주세요" + (f" · {ok[0]}" if ok else "")
    if not (row["id"].startswith("sch:new:") and _VERDICT.match(title)):
        return title, body
    days = _DDAY.search(body)
    return f"새 장학 · {_VERDICT.sub('', title)}", f"{f'{days[0]} · ' if days else ''}조건에 맞는지는 PC에서 볼 수 있습니다"


def _item(nid: str, kind: str, title: str, body: str, at: datetime, ring: Optional[datetime], until: Optional[datetime]) -> dict:
    zone = _KST if nid.startswith(_SCHOOL_TIME) else None
    return {"id": nid, "pick": PICK_OF[kind], "kind": kind, "title": _cut(title, C.TITLE_MAX) or "알림", "body": _cut(body, C.BODY_MAX),
            "at": _utc(at, zone), "ring": _utc(ring, zone) if ring else None,
            "until": _utc(min(ring + C.FRESH, until or datetime.max), zone) if ring else None}


def build(center: list[dict], planned: list[dict], since: dict[str, datetime]) -> list[dict]:
    """since = {고른 종류: 고르고 연결까지 된 때}. 시각은 시간대 없이 받아 UTC 로 바꿔 낸다 — 마감에서 나온 것은 한국 시각, 나머지는 이 PC 의 시각."""
    def picked(rows: list[dict]) -> list[dict]:
        return [r for r in rows if PICK_OF.get(r["kind"]) in since]

    out: dict[str, dict] = {}
    for p in sorted(picked(planned), key=lambda p: (p["at"], p["id"]))[: C.MAX_ITEMS // 2]:
        ring = p["at"] + C.BRIEFING_DELAY if p["kind"] == "briefing" else p["at"]
        out[p["id"]] = _item(p["id"], p["kind"], p["title"], p["body"], ring, ring if ring >= since[PICK_OF[p["kind"]]] else None,
                             p["until"])
    for row in sorted(picked(center), key=lambda r: (r["delivered_at"], r["id"]), reverse=True)[: C.MAX_ITEMS // 2]:
        at, ring = _times(row)                            # 이미 들어온 것이 미리 만든 것을 대신한다
        if ring and (ring < since[PICK_OF[row["kind"]]] or row["read_at"]):
            ring = None
        out[row["id"]] = _item(row["id"], row["kind"], *_words(row), at, ring, None)
    return sorted((i for i in out.values() if len(i["id"]) <= C.ID_MAX), key=lambda i: (i["at"], i["id"]))
