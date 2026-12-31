"""휴대폰에서 볼 것 — 고를 수 있는 종류와, 종류마다 서버에 올리는 자료 (순수 함수).

고르지 않은 종류는 자료도 알림도 올리지 않는다. 고른 종류도 여기서 하나씩 옮겨 적은 칸만 올라간다 — 기능이 나중에 새 칸을 내놓아도
저절로 딸려 가지 않는다. 일부러 뺀 것은 함수마다 적어 둔다.

같은 자료면 언제 만들어도 같은 값이 나와야 한다(바뀐 것만 올린다). 그래서 D-3 · 지남처럼 보는 때에 따라 달라지는 것은 휴대폰이 계산한다.
날짜는 '2026-12-31', 시각은 이 PC 의 시각으로 '2026-12-31T09:00'. 값이 없는 칸은 적지 않는다.
휴대폰 화면(server/public/m/views.js)이 이 모양을 그대로 읽는다.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Optional

from . import config as C

# 종류 → 딸린 알림(알림 센터의 kind). 화면에 이 순서로 보인다
PICKS: dict[str, tuple[str, ...]] = {
    "schedule": ("academic", "team"),                     # team = 팀플 방의 알림(F16) — 정해진 시간은 내 일정이 되어 자료에도 들어 있다
    "assignments": ("deadline", "change", "system"),
    "exams": ("exam",),
    "attendance": ("attendance",),
    "posts": ("eclass",),
    "scholarships": ("scholarship",),
    "opportunities": ("opportunity",),
    "graduation": (),
    "briefing": ("briefing",),                            # 알림뿐이다 — 올리는 자료가 없다
}
PICK_OF = {kind: pick for pick, kinds in PICKS.items() for kind in kinds}


def _row(**cells: Any) -> dict:
    """빈 칸은 뺀다 — 휴대폰은 없는 칸을 '아님 · 모름'으로 읽는다. 0 은 값이다."""
    out = {}
    for name, v in cells.items():
        if isinstance(v, str):
            v = " ".join(v.split())
            v = v if len(v) <= C.TEXT_MAX else v[: C.TEXT_MAX - 1] + "…"
        if v is not None and v is not False and v != "":
            out[name] = v
    return out


def _at(value: Optional[str]) -> Optional[str]:
    """시각은 분까지, 날짜만 있으면 날짜 그대로."""
    if not value or len(value) <= 10:
        return value
    at = datetime.fromisoformat(value)
    return (at.astimezone().replace(tzinfo=None) if at.tzinfo else at).isoformat(timespec="minutes")


def _url(value: Optional[str]) -> Optional[str]:
    return value if value and len(value) <= C.URL_MAX and value.startswith(("https://", "http://")) else None


def fit(data: dict) -> dict:
    """서버가 받는 크기로 줄인다 — 넘치면 가장 긴 목록의 맨 뒤(먼 날짜 · 오래된 글)부터 뺀다."""
    while len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > C.MAX_DATA:
        longest = max((v for v in data.values() if isinstance(v, list)), key=len)
        del longest[-max(1, len(longest) // 10):]
    return data


# ---------------------------------------------------------------- 종류마다

def schedule(events: list[dict]) -> dict:
    """합친 캘린더에서 수업 · 내 일정과 할 일 · 내 캘린더의 학사일정만.
    과제 마감과 시험은 그것도 골랐을 때 휴대폰이 합쳐 보여 준다. 공강에 넣은 과제 블록은 과제 이름이 제목이라 뺀다.
    출석했는지와 수업 메모도 뺀다(출결을 골라야 할 것이다)."""
    out = []
    for e in events:
        p = e["extendedProps"]
        if p["kind"] == "class":
            more = {"kind": "class", "place": p["room"], "off": p["state"] == "canceled", "extra": p["sessionKind"] == "makeup"}
        elif p["kind"] == "user":
            more = {"kind": "todo" if p["isTodo"] else "mine", "memo": p["memo"], "done": p["done"]}
        elif p["kind"] == "academic":
            more = {"kind": "academic"}
        else:
            continue
        end = _at(e.get("end"))
        if end and e["allDay"]:                           # 종일 일정의 end 는 끝난 다음 날이다 → 마지막 날로
            end = (date.fromisoformat(end[:10]) - timedelta(days=1)).isoformat()
        start = _at(e["start"])
        out.append(_row(title=e["title"], start=start, end=end if end and end > start else None, color=p["color"], **more))
    return {"events": sorted(out, key=lambda e: (e["start"], e["title"]))}


def assignments(items: list[dict], checked: Optional[str], today: date) -> dict:
    """제목 · 과목 · 마감 · 냈는지 · 링크. 과제 본문과 첨부 파일 · 예상 시간은 뺀다. checked = e클래스에서 마지막으로 가져온 때."""
    since = (today - C.KEEP).isoformat()
    rows = [a for a in items if (a["due"] >= since if a["due"] else not a["done"])]
    rows.sort(key=lambda a: (a["done"], a["due"] or "9", a["title"]))
    return _eclass(checked, [
        _row(title=a["title"], course=a["courseShort"], color=a["courseColor"], type=a["type"], due=_at(a["due"]),
             submitted=a["submitted"], done=a["done"], url=_url(a["url"])) for a in rows])


def posts(items: list[dict], checked: Optional[str]) -> dict:
    """e클래스 공지 · 자료의 제목과 첫머리 · 링크. 본문 전체와 파일, 읽었는지는 뺀다."""
    return _eclass(checked, [
        _row(title=i["title"], course=i["courseShort"], color=i["courseColor"], type=i["kindLabel"], at=_at(i["postedAt"]),
             text=i["excerpt"], files=len(i["attachments"]) or None, url=_url(i["url"])) for i in items])


def _eclass(checked: Optional[str], items: list[dict]) -> dict:
    """setup = PC 에서 e클래스를 아직 연결하지 않았다 — '과제가 없다'로 읽히지 않게."""
    return _row(checked=_at(checked), setup=not checked and not items, items=items)


def exams(items: list[dict], days: list[dict]) -> dict:
    """다가오는 시험과 앞으로 며칠의 공부 분량. 자료 이름과 시험을 찾은 공지는 뺀다."""
    def percent(x: dict) -> Optional[int]:
        study = x.get("study") or {}
        if study.get("total"):
            return study["percent"]
        return x["plan"]["progress"]["percent"] if x.get("plan") else None

    return {
        "items": [_row(title=x["title"], course=x["course"], color=x["color"], date=x["date"], time=x["time"], end=x["endTime"],
                       place=x["place"], scope=x["scope"]["note"], percent=percent(x), ready=x["ready"],
                       # 날짜를 그대로 믿으면 안 되는 것 — 앱이 임의로 잡았거나, 공지에서 찾았는데 아직 확인하지 않았다
                       guess=x["isAuto"], check=x["needsReview"] and not x["isAuto"], classTime=x["timeFromClass"]) for x in items],
        "days": [{"date": d["date"], "blocks": [
            _row(course=b["course"], color=b["color"], time=b["time"], end=b["endTime"], pages=b["pages"] or None,
                 minutes=b["minutes"], review=b["kind"] == "review", done=b["done"]) for b in d["blocks"]]} for d in days if d["blocks"]],
    }


def attendance(courses: list[dict]) -> dict:
    """과목마다 결석 · 지각 · 공결 횟수와 몇 번 더 빠질 수 있는지. 어느 날 빠졌는지와 적어 둔 메모는 뺀다."""
    out = []
    for c in courses:
        if c["excluded"]:
            continue
        s = c["summary"]
        counted = {} if s["level"] is None else {
            "absent": s["effectiveAbsent"], "allowed": s["allowed"], "left": s["spareSessions"],
            "over": round(-s["remaining"], 2) if s["level"] == "over" else None,
            "late": s["lateCounted"], "excused": s["excusedCount"], "present": s["presentCount"]}
        out.append(_row(title=c["short"], color=c["color"], when=c["timetable"]["text"], level=s["level"], **counted))
    return {"items": out}


def scholarships(items: list[dict], today: date) -> dict:
    """지금 신청할 수 있는 공지와, 내가 진행 상태를 적어 둔 것.
    '해당 · 확인 필요' 같은 판정은 뺀다 — 소득구간 · 장애 · 보훈 같은 내 정보로 따진 결과다. 앱의 순서도 판정 순이라 마감 순으로 다시 세운다."""
    rows = [i for i in items if _marked(i, today) or (
        i["kind"] == "notice" and i["verdict"] not in ("expired", "not_applicable") and not _past(i, today))]
    rows.sort(key=lambda i: (i["deadline"] or "9", i["title"]))
    return {"items": [
        _row(title=i["title"], org=i["org"], deadline=_at(i["deadline"]), posted=(i["postedAt"] or "")[:10], progress=i["progressLabel"],
             url=_url(i["url"])) for i in rows]}


def opportunities(items: list[dict], today: date) -> dict:
    """모집 중인 것 가운데 내 관심사에 맞거나 관련 있는 것(관심사를 적지 않았으면 전부)과, 담아 둔 것. 앱의 순서 그대로다."""
    live = [i for i in items if i["status"] == "open"]
    near = [i for i in live if i["grade"] in ("match", "related")]
    shown = {i["id"] for i in near or live}
    rows = [i for i in items if i["id"] in shown or _marked(i, today)][: C.MAX_ROWS]
    return {"items": [
        _row(title=i["title"], org=i["org"], type=i["categoryLabel"], deadline=_at(i["deadline"]), place=i["place"],
             match=i["grade"] == "match", progress=i["progressLabel"], url=_url(i["url"])) for i in rows]}


def _past(i: dict, today: date) -> bool:
    return bool(i["deadline"]) and i["deadline"][:10] < today.isoformat()


def _marked(i: dict, today: date) -> bool:
    """내가 신청 · 지원 상태를 적어 둔 것 — 오래전에 끝난 것은 뺀다."""
    return bool(i["progress"]) and (i["deadline"] or i["postedAt"] or i["firstSeen"] or "9")[:10] >= (today - C.MARKED).isoformat()


def graduation(status: dict) -> dict:
    """총학점 · 영역마다 들은 학점과 필요한 학점 · 인증. 과목 이름 · 성적 · 평점 · 학과와 판정한 까닭은 뺀다."""
    if not status["data"]["count"]:
        return {"setup": True}                            # PC 에서 이수 내역을 아직 가져오지 않았다
    total = status["total"]
    return _row(
        verdict=status["verdict"], required=total["required"], earned=total["earned"], left=total["remaining"],
        areas=[_row(title=a["label"], required=a["required"], earned=a["earned"], ok=a["ok"]) for a in status["areas"]],
        checks=[_row(title=c["label"], required=c["required"], earned=c["earned"], state=c["state"]) for c in status["checks"]],
        certs=[_row(title=c["label"], state=c["state"]) for c in status["certifications"] if c["required"]])
