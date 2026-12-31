"""수업 회차 만들기 — 순수 함수 (F3-R10~R17). 회차는 **저장하지 않고 매번 계산**한다.

    회차 = 과목이 수업하는 **날 하나** (2026-09-29 수정 ① — 전남대는 출석을 하루 단위로 부른다.
           월 5·6교시든 수 5교시든 그날 한 번이고, 같은 날 두 번 나뉜 수업도 1회다)
         = 시간표(요일·교시, 판마다 적용 시작일) × 학기 범위(개강~종강)
         + 학교 지정 보강일(휴업일에 걸린 회차를 그날 다시 한다) + 내가 추가한 보강
    자동 휴강 (2026-09-29 수정 ③) — 학사일정 휴업·휴강일(모든 과목) · e클래스 과목 공지의 휴강(그 과목)
         → 회차를 '휴강'으로 두고 이유(cancel)를 단다. 사용자가 되돌리면(수업함) 그 기록이 이긴다.
    종강 (2026-11-27 추가) — 학사일정보다 일찍 끝나는 과목: 마지막 수업 날(e클래스 종강 공지 · 내가 지정한 날, service.early_end)
         **뒤의** 정규 회차와 학교 지정 보강 회차를 모두 휴강으로 둔다(autoCancel.kind = 'end'). 마지막 수업 날 자체는 그대로.
         내가 추가한 보강은 건드리지 않는다 — 내가 일부러 넣은 수업이다.
    학교 지정 보강일 (2026-12-31) — 그날은 보강하는 수업만 한다. 그래서 요일마다 15회로 맞아떨어진다.
         · 같은 요일: 9/24(목) 수업을 12/10(목)에 보강하면 그날의 목요일 수업이 곧 보강이다 → 보강 회차 하나로 합친다(_join).
         · 다른 요일: 10/5(월) 수업을 12/9(수)에 보강하면 그날의 수요일 정규 수업은 하지 않는다(사용자 결정, F3-Q7) → 자동 휴강.
           쉰 날에 수업이 없던 과목도 같다(수요일만 듣는 과목은 12/9 에 수업이 없다). '자체 보강일'은 교수가 정하는 날이라 건드리지 않는다.
    자동 휴강의 우선순위: 학사일정 휴업 > 다른 요일 보강일 > 공지 휴강 > 종강.
    위에 '내 기록'(출결·휴강·메모)을 회차 id 로 덧씌운다.

원천(시간표·학사일정·공지)과 사용자 값(기록)을 나누는 F1 의 items/events 와 같은 생각이다 — 시간표를 다시 가져와도
기록은 회차 id(`cl:<과목>:<날짜>`, 보강은 `:mk`)로 따라간다. 교시가 바뀌어도 날짜가 같으면 같은 회차다.
맞는 회차가 사라진 기록은 '떠 있는 기록'(orphans)으로 따로 돌려준다(지우지 않는다).

회차 id 는 C1 캘린더의 `class` 일정 id 와 같다 (F3-R14 — 두 벌로 만들지 않는다).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Optional

from . import config as C

PeriodMap = dict[str, dict[int, tuple[str, str]]]


def default_period_map() -> PeriodMap:
    return {"mwf": dict(C.MODULE_MWF), "tt": dict(C.MODULE_TT)}


def period_span(wd: int, periods: list[int], pmap: PeriodMap) -> tuple[str, str]:
    """(시작 'HH:MM', 끝 'HH:MM') — 캘린더에 그릴 시각. 요일마다 학교 시간표 모듈(월수금 50분·화목 75분)."""
    table = pmap[C.WEEKDAY_MODULE[wd]]
    # 화·목 표에 없는 교시(11교시 이상)는 월수금 표로 — 시각을 지어내지 않고 가장 가까운 공식 표를 쓴다
    spans = [table.get(p) or pmap["mwf"][p] for p in periods]
    return min(s for s, _ in spans), max(e for _, e in spans)


def session_id(course_id: str, day: str, makeup: bool = False) -> str:
    return f"cl:{course_id}:{day}{':mk' if makeup else ''}"


def _version_for(versions: list[dict], day: str) -> Optional[dict]:
    """그날 적용되는 시간표 판 — validFrom 이 그날 이전(또는 '학기 처음부터' = '')인 것 중 가장 늦은 것."""
    cur = None
    for v in versions:                       # validFrom 오름차순
        if (v.get("validFrom") or "") <= day:
            cur = v
    return cur


def _told_off(notices: dict[str, dict], rule: Optional[dict], day: str) -> Optional[dict]:
    """그 과목이 그날 수업이 없다고 한 근거 — 휴강 공지 > 종강 규칙 {lastDay, source: eclass|user, reason, url, posted} 의 마지막 수업 날 뒤."""
    if n := notices.get(day):
        return {"source": "eclass", "reason": n.get("reason"), "url": n.get("url"), "posted": n.get("posted")}
    if not rule or day <= rule["lastDay"]:
        return None
    return {"source": rule["source"], "kind": "end", "reason": rule.get("reason"), "url": rule.get("url"),
            "posted": rule.get("posted"), "lastDay": rule["lastDay"]}


def _moved_days(school_makeups: list[dict]) -> dict[str, str]:
    """다른 요일의 수업을 보강하는 날 → 까닭 {'2026-12-09': '10월 5일(월) 수업을 보강하는 날'}.
    같은 요일의 보강이 하나라도 있으면 그날의 정규 수업이 곧 보강이므로 뺀다."""
    days: dict[str, list[date]] = {}
    for mk in school_makeups:
        days.setdefault(mk["date"], []).append(date.fromisoformat(mk["original"]))
    return {d: f"{o[0].month}월 {o[0].day}일({C.WEEKDAYS[o[0].weekday()]}) 수업을 보강하는 날"
            for d, o in days.items() if date.fromisoformat(d).weekday() not in {x.weekday() for x in o}}


def build(course_id: str, versions: list[dict], start: date, end: date, *, holidays: dict[str, str],
          school_makeups: list[dict], user_makeups: list[dict], marks: dict[str, dict],
          notice_cancels: Optional[dict[str, dict]] = None, pmap: Optional[PeriodMap] = None,
          end_rule: Optional[dict] = None) -> tuple[list[dict], list[dict]]:
    """과목 하나의 회차 목록과 떠 있는 기록. versions = [{validFrom, meetings: [{weekday, periods, room}]}] (오름차순).
    holidays = {날짜: 이름} (학사일정), notice_cancels = {날짜: {reason, url, posted}} (그 과목 e클래스 공지),
    end_rule = {lastDay, source, reason, url, posted} (종강 — 그 뒤 회차는 휴강)."""
    pmap = pmap or default_period_map()
    notice_cancels = notice_cancels or {}
    versions = sorted(versions, key=lambda v: v.get("validFrom") or "")
    moved = _moved_days(school_makeups)
    out: list[dict] = []
    if versions and start <= end:
        d = start
        while d <= end:
            key = d.isoformat()
            v = _version_for(versions, key)
            todays = [m for m in (v or {}).get("meetings") or [] if m["weekday"] == d.weekday()]
            if todays:
                periods = sorted({p for m in todays for p in m["periods"]})
                s, e = period_span(d.weekday(), periods, pmap)
                rooms = ", ".join(dict.fromkeys(m.get("room") for m in todays if m.get("room")))
                if why := holidays.get(key) or moved.get(key):
                    auto = {"source": "academic", "reason": why, "url": None}
                else:
                    auto = _told_off(notice_cancels, end_rule, key)
                out.append(_session(course_id, key, d.weekday(), periods, s, e, rooms, kind="regular",
                                    origin="timetable", auto=auto))
            d += timedelta(days=1)

    # 휴업일 회차를 기록(되돌리기)까지 반영한 뒤에 학교 보강일을 붙인다 — '휴업일이었지만 수업함'이면 보강 없음
    _apply(out, marks)
    by_date = {x["date"]: x for x in out}
    extra: list[dict] = []
    twins: dict[str, dict] = {}                    # 보강 회차 id → 같은 요일이라 한 수업인 그날의 정규 회차
    for mk in school_makeups:
        md = date.fromisoformat(mk["date"])
        x = by_date.get(mk["original"])
        if not start <= md <= end or x is None or x["state"] != "canceled" or (x["autoCancel"] or {}).get("source") != "academic":
            continue
        s, e = period_span(md.weekday(), x["periods"], pmap)
        # 빠진 날과 같은 요일이면 그날의 정규 수업과 같은 수업 하나다 — 자동 휴강(그날 휴강 공지 · 종강)도 같이 걸린다.
        # 다른 요일이면 그날의 수업은 이 보강뿐이라, 그날 휴강한다는 공지와 종강이 이 회차에 걸린다
        twin = by_date.get(mk["date"]) if md.weekday() == x["weekday"] else None
        auto = twin["autoCancel"] if twin else _told_off(notice_cancels, end_rule, mk["date"])
        extra.append(_session(course_id, mk["date"], md.weekday(), x["periods"], s, e, x["room"],
                              kind="makeup", origin="school", makeup_for=x["date"], makeup_name=mk["name"], auto=auto))
        if twin:
            twins[extra[-1]["id"]] = twin
    taken = {x["id"] for x in extra}
    for um in user_makeups:
        if um["id"] in taken:
            continue
        md = date.fromisoformat(um["date"])
        s, e = period_span(md.weekday(), um["periods"], pmap)
        sess = _session(course_id, um["date"], md.weekday(), um["periods"], s, e, "", kind="makeup", origin="user")
        sess["id"] = um["id"]
        sess["memo"] = um.get("memo") or ""
        extra.append(sess)
    _apply(extra, marks)
    ids = {x["id"] for x in (*out, *extra)}
    for x in extra:
        r = by_date.get(x["date"]) if x["origin"] == "school" and x["date"] in moved else None
        if r and r["state"] == "canceled":
            _take_over(x, r, marks.get(r["id"]) or {})
        r = twins.get(x["id"])
        # 둘 중 하나만 휴강이면(예전에 내가 하나를 휴강으로 눌러 둔 것) 이미 한 번으로 세므로 그대로 둔다.
        # 둘 다 자동 휴강이면 어차피 세지 않는다 — 근거가 보이게 따로 둔다
        if r and x["state"] == r["state"] and not (x["state"] == "canceled" and x["autoCancel"]):
            out.remove(r)
            _join(x, r)
    out.extend(extra)
    out.sort(key=lambda x: (x["date"], x["kind"] == "makeup", x["start"]))

    orphans = [{"id": k, **{f: m.get(f) for f in ("date", "attendance", "state", "memo")}}
               for k, m in marks.items() if k not in ids and (m.get("attendance") or m.get("memo"))]
    return out, orphans


_WEIGHT = {None: 0, "present": 1, "excused": 2, "late": 3, "absent": 4}


def _take_over(x: dict, r: dict, mark: dict) -> None:
    """다른 요일 학교 보강일 — 그날 한 수업은 보강 회차 x 하나다. 예전 판은 그날의 정규 회차 r 도 따로 세어, 내가 r 에 적어 둔 결석이 있을 수 있다.
    보강 회차가 비었거나 '기본값 출석'뿐이면 그 기록을 옮겨 보인다. twin = 같이 고칠 자리 — 보강 회차에서 지운 뒤 예전 기록이 되살아나지 않게."""
    if x["state"] != "scheduled" or not mark.get("attendance") or mark.get("filled_by"):
        return
    x["twin"] = r["id"]
    if x["filledBy"] or not x["attendance"]:
        x.update(attendance=mark["attendance"], recorded=mark["attendance"], filledBy=None, memo=x["memo"] or r["memo"])


def _join(x: dict, r: dict) -> None:
    """같은 요일 학교 보강 회차 x 에 그날의 정규 회차 r 를 합친다 (2026-12-31 — 수업 한 번을 두 번으로 세어 총 횟수와 한도가 커졌다).
    시각·강의실은 그날의 시간표(r)를 따른다. 예전에 두 회차에 따로 적은 기록은 버리지 않는다: 내가 적은 것이 '기본값 출석'보다
    먼저고, 둘 다 내가 적었으면 더 나쁜 쪽을 쓴다. twin = 합친 정규 회차 id — 고칠 때 두 자리에 같이 적는다(service._put_mark)."""
    x.update({k: r[k] for k in ("periods", "start", "end", "room")}, twin=r["id"])
    best = max(x, r, key=lambda s: (s["attendance"] is not None, not s["filledBy"], _WEIGHT.get(s["attendance"], 0)))
    x["attendance"], x["filledBy"] = best["attendance"], best["filledBy"]
    x["recorded"] = x["attendance"] or x.get("recorded") or r.get("recorded")
    x["memo"] = " · ".join(dict.fromkeys(m for m in (x["memo"], r["memo"]) if m))


def _session(course_id: str, day: str, wd: int, periods: list[int], start: str, end: str, room: str, *,
             kind: str, origin: str, auto: Optional[dict] = None, makeup_for: Optional[str] = None,
             makeup_name: Optional[str] = None) -> dict[str, Any]:
    state = "canceled" if auto else "scheduled"
    return {
        "id": session_id(course_id, day, makeup=kind == "makeup"),
        "courseId": course_id, "date": day, "weekday": wd, "periods": list(periods),
        "start": start, "end": end, "room": room,
        "kind": kind,                 # regular 정규 / makeup 보강
        "origin": origin,             # timetable 시간표 / school 학교 지정 보강일 / user 내가 추가
        "state": state,               # scheduled 예정 / canceled 휴강
        "baseState": state,           # 원천이 말하는 상태 (자동 휴강이면 canceled)
        # 자동 휴강 근거 {source: academic|eclass|user, reason, url, kind?, lastDay?} — 되돌려도 남는다.
        # kind='end' 는 종강 뒤(source eclass = 종강 공지, user = 내가 지정한 종강일)
        "autoCancel": auto,
        "cancelSource": auto["source"] if auto else None,   # 휴강이면 누가: academic · eclass · user
        "makeupFor": makeup_for, "makeupName": makeup_name,
        "attendance": None,           # present · absent · late · excused · None(미입력)
        "filledBy": None,             # 'default' = 기본값 출석으로 앱이 적은 것 (_apply)
        "memo": "",
    }


def _apply(sessions: list[dict], marks: dict[str, dict]) -> None:
    for x in sessions:
        m = marks.get(x["id"])
        if not m:
            continue
        if m.get("state") == "canceled":
            x["state"], x["cancelSource"] = "canceled", x["cancelSource"] or "user"
        elif m.get("state") == "scheduled":
            x["state"], x["cancelSource"] = "scheduled", None      # 자동 휴강이었지만 수업함 — 되돌리기
        x["attendance"] = m.get("attendance") if x["state"] == "scheduled" else None
        x["recorded"] = m.get("attendance")   # 휴강으로 바꿔도 기록은 남긴다 (되돌리면 다시 보인다)
        # 'default' = 앱을 켤 때 기본값으로 적은 출석 (2026-11-27 '기본값을 출석으로') — 내가 칩을 누르면 지워진다
        x["filledBy"] = m.get("filled_by") if x["attendance"] else None
        if m.get("memo"):
            x["memo"] = m["memo"]
