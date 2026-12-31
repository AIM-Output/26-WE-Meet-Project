"""되는 시간 — 칸 계산 (순수 함수).

방은 후보 날짜마다 하루의 시간대(from~to, 분)를 30분 칸으로 나눈다. 한 사람의 되는 시간은 날짜마다 칸 수만큼의 '0' · '1' 글자다.
방의 날짜와 분은 한국 시각이다. 이 PC 의 시각이 한국과 달라도(교환학생) 내 캘린더와 견줄 때는 맞게 옮긴다.

    clean        화면이 보낸 되는 시간이 방에 맞는지
    from_events  내 캘린더에서 비어 있는 칸 — '내 일정으로 채우기'. 일정의 제목은 쓰지 않는다
    heat         칸마다 되는 사람 수
    best         추천 시간
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional

from . import config as C

KST = timezone(timedelta(hours=9))
WEEKDAYS = "월화수목금토일"


def cells(room: dict) -> int:
    return (room["to"] - room["from"]) // C.STEP


def at(day: str, minute: int) -> datetime:
    """방의 날짜와 분 → 시각 (시간대가 붙은 것)."""
    return datetime.fromisoformat(day).replace(tzinfo=KST) + timedelta(minutes=minute)


def local(day: str, minute: int) -> datetime:
    """방의 날짜와 분 → 이 PC 의 시각 (캘린더가 쓰는 모양 — 시간대 표시가 없다)."""
    return at(day, minute).astimezone().replace(tzinfo=None)


def clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def label(day: str, start: int, length: int) -> str:
    """'1월 5일(화) 14:00–15:00'"""
    d = date.fromisoformat(day)
    return f"{d.month}월 {d.day}일({WEEKDAYS[d.weekday()]}) {clock(start)}–{clock(start + length)}"


def clean(room: dict, slots: object) -> dict[str, str]:
    """화면이 보낸 되는 시간 — 방의 날짜와 칸 수에 맞아야 한다. 빠진 날짜는 안 되는 것으로 채운다. 안 맞으면 ValueError."""
    n = cells(room)
    if not isinstance(slots, dict):
        raise ValueError("slots")
    for day, marks in slots.items():
        if day not in room["dates"] or not isinstance(marks, str) or len(marks) != n or set(marks) - {"0", "1"}:
            raise ValueError(day)
    return {day: slots.get(day, "0" * n) for day in room["dates"]}


# ---------------------------------------------------------------- 내 일정으로 채우기

def _when(value: object) -> Optional[datetime]:
    """캘린더의 시각 → 이 PC 의 시각. 날짜만 있으면(하루 종일) None."""
    if not isinstance(value, str) or len(value) <= 10:
        return None
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        return None
    return when.astimezone().replace(tzinfo=None) if when.tzinfo else when


def _taken(events: Iterable[dict], room: dict) -> tuple[list[tuple[datetime, datetime, str]], int]:
    """시간을 차지하는 일정의 (시작, 끝, 종류)와, 하루 종일이라 칸으로 옮기지 못한 일정의 수 — 공강 계산(F8)과 같은 기준이다.
    수업(휴강 빼고) · 시험 · 시각이 있는 내 일정(끝낸 할 일 빼고). 과제 마감은 한 시점이라, 학사 일정은 내 시간이 아니라 세지 않는다."""
    spans: list[tuple[datetime, datetime, str]] = []
    whole = 0
    for ev in events:
        p = ev.get("extendedProps") or {}
        kind = p.get("kind")
        if kind not in ("class", "exam", "user") or (kind == "class" and p.get("state") == "canceled"):
            continue
        if kind == "user" and p.get("isTodo") and (p.get("done") or ev.get("allDay")):
            continue                                      # 끝낸 할 일 · 날짜만 있는 할 일은 시간을 차지하지 않는다
        start = None if ev.get("allDay") else _when(ev.get("start"))
        if start is None:
            day, until = str(ev.get("start") or "")[:10], str(ev.get("end") or "")[:10]
            if kind != "class" and day and any(day <= d and (d < until if until > day else d == day) for d in room["dates"]):
                whole += 1                                # 끝 날짜는 그날을 넣지 않는다 (C1 store)
            continue
        end = _when(ev.get("end")) or start + timedelta(hours=1)     # 끝이 없으면 한 시간 (F7 · F8 과 같다)
        if end > start:
            spans.append((start, end, kind))
    return spans, whole


def from_events(room: dict, events: Iterable[dict], now: datetime) -> tuple[dict[str, str], dict[str, int]]:
    """내 캘린더에서 비어 있는 칸을 '1' 로 — (되는 시간, {classes, exams, events, allDay}). now 는 이 PC 의 시각이고, 지난 칸은 '0'.
    세는 것은 방의 칸과 실제로 겹친 일정뿐이다. 밖으로 나가는 것은 0과 1뿐이고, 일정의 제목은 읽지 않는다."""
    spans, whole = _taken(events, room)
    step = timedelta(minutes=C.STEP)
    hit: set[int] = set()
    out: dict[str, str] = {}
    for day in room["dates"]:
        marks = []
        for i in range(cells(room)):
            a = local(day, room["from"] + i * C.STEP)
            over = [n for n, (s, e, _) in enumerate(spans) if s < a + step and e > a]
            hit.update(over)
            marks.append("1" if a >= now and not over else "0")
        out[day] = "".join(marks)
    kinds = [spans[n][2] for n in hit]
    return out, {"classes": kinds.count("class"), "exams": kinds.count("exam"), "events": kinds.count("user"), "allDay": whole}


# ---------------------------------------------------------------- 겹치는 시간

def answered(room: dict) -> list[dict]:
    return [m for m in room["members"] if m.get("slots")]


def heat(room: dict) -> dict[str, list[int]]:
    """칸마다 되는 사람 수 — 낸 사람만 센다."""
    given = [m["slots"] for m in answered(room)]
    return {day: [sum(1 for s in given if s.get(day, "")[i:i + 1] == "1") for i in range(cells(room))] for day in room["dates"]}


def best(room: dict, now: datetime, top: int = C.TOP) -> list[dict]:
    """추천 시간 — 만날 길이만큼 이어서 되는 사람이 많은 순, 같으면 이른 순. now 는 시간대가 붙은 시각.

    [{date, from, to, count, of, missing}] — from~to 안의 어디서 시작해도 같은 사람들이 된다(to 는 가장 늦게 끝나는 때).
    count 는 되는 사람, of 는 낸 사람, missing 은 낸 사람 가운데 안 되는 사람의 id. 아직 내지 않은 사람은 세지 않는다.
    낸 사람이 둘 이상이면 둘 이상 되는 시간만 낸다. 이미 시작한 시간은 뺀다."""
    given = answered(room)
    need = max(1, room["length"] // C.STEP)
    least = 2 if len(given) >= 2 else 1
    runs: list[dict] = []
    for day in room["dates"]:
        run: Optional[dict] = None
        for i in range(cells(room) - need + 1):
            start = room["from"] + i * C.STEP
            who = frozenset(m["id"] for m in given if m["slots"].get(day, "")[i:i + need] == "1" * need)
            if len(who) < least or at(day, start) <= now:
                run = None
            elif run and run["who"] == who:
                run["to"] = start + room["length"]
            else:
                run = {"date": day, "from": start, "to": start + room["length"], "who": who}
                runs.append(run)
    runs.sort(key=lambda r: (-len(r["who"]), r["date"], r["from"]))
    return [{"date": r["date"], "from": r["from"], "to": r["to"], "count": len(r["who"]), "of": len(given),
             "missing": [m["id"] for m in given if m["id"] not in r["who"]]} for r in runs[:top]]
