"""C5 휴대폰 — ../C5_Phone_agent 의 API(phone.api)를 이 서버에 붙인다.

연결·고르기·올리기와 '무엇을 추려 올리나(picks.py) · 언제 울리나(notices.py)'는 전부 C5_Phone_agent 에 있다. 여기서는
  - 라우터(/api/phone*)를 include 하고,
  - 사용자가 고른 종류의 재료만 모아 넘겨준다 — 알림 센터의 줄(F1 notifications 표, 어느 기능이 넣은 것이든)과
    앞으로 울릴 것(F1 학사 · F6 과제 · F11 장학 · F12 대외활동의 마감 알림 · C4 며칠 앞의 브리핑), 기능마다의 자료,
  - /api/status 의 맨 끝에서 겸사겸사 맞춘다 — 그 앞에서 다른 기능이 배달한 알림까지 같이 올라가게.
  - 앱을 켜지 않은 동안의 예약 수집(desktop.py run_module)이 끝나면 한 번 맞춘다(after_collect).

C5 폴더가 없거나 불러오지 못해도 나머지 화면은 그대로 동작해야 한다 → available=False 로 알린다.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from typing import Callable, Optional

from . import config as C
from . import academic, activity, attendance, briefing, eclass_data, exams, graduation, scholarship
from .student_profile import get_profile

_error: Optional[str] = None


def _load():
    global _error
    if not (C.C5_AGENT_DIR / "phone" / "api.py").exists():
        _error = C.load_failed("휴대폰", C.C5_AGENT_DIR)
        return None
    if str(C.C5_AGENT_DIR) not in sys.path:
        sys.path.insert(0, str(C.C5_AGENT_DIR))
    try:
        from phone import api as c5_api         # type: ignore[import-not-found]
        return c5_api
    except Exception as e:                      # noqa: BLE001 — 어떤 이유로든 C5 가 못 뜨면 나머지는 살린다
        _error = C.load_failed("휴대폰", C.C5_AGENT_DIR, e)
        return None


c5 = _load() if academic.f1 else None           # 알림 센터가 F1 에 있다 — 없으면 보낼 알림도 없다

EventsLoader = Callable[[str, str], list[dict]]
_events: EventsLoader = lambda start, end: []            # 합친 캘린더 · 공부 캘린더에 섞을 공강 블록 — router(...) 가 채운다
_gaps: EventsLoader = lambda start, end: []


def _planned(start: datetime, end: datetime, briefing_end: datetime) -> dict[str, Callable[[], list[dict]]]:
    """알림의 종류 → 앞으로 울릴 것을 주는 함수. 붙어 있는 기능만."""
    out: dict[str, Callable[[], list[dict]]] = {"academic": lambda: academic.f1.planned_notices(get_profile(), start, end)}
    if eclass_data.f6:
        out["deadline"] = lambda: eclass_data.f6.planned_notices(start, end)
    if scholarship.f11:
        out["scholarship"] = lambda: scholarship.f11.planned_notices(scholarship.get_profile, start, end)
    if activity.f12:
        out["opportunity"] = lambda: activity.f12.planned_notices(activity.get_profile, start, end)
    if briefing.c4:
        out["briefing"] = lambda: briefing.c4.preview(briefing.sources(), start, briefing_end)
    return out


def _data(now: datetime) -> dict[str, Callable[[], dict]]:
    """고를 수 있는 종류 → 올릴 자료를 만드는 함수. 붙어 있는 기능만. 무엇을 추리는지는 picks.py 에 있다."""
    from phone import config as P, picks        # type: ignore[import-not-found]
    today = now.date()

    def read(feature, ask):
        with feature.store.connect() as con:
            return ask(feature.service, con)

    def checked() -> Optional[str]:             # e클래스에서 마지막으로 가져온 때
        return eclass_data.f6.R.failure_streak(eclass_data.f6.R.list_runs())["lastOkAt"]

    def posts() -> dict:
        with eclass_data.f6.store.connect() as con:
            return picks.posts(eclass_data.f6.feed.list_items(con, limit=P.MAX_POSTS, semester=None, now=now)["items"], checked())

    def exam() -> dict:
        end = (today + timedelta(days=P.STUDY_DAYS - 1)).isoformat()
        with exams.f5.store.connect() as con:
            coming = exams.f5.service.overview(con, eclass_data.load_all_courses)["exams"]
            days = exams.f5.service.study_calendar(con, today.isoformat(), end, eclass_data.load_all_courses, extra=_gaps)["days"]
        return picks.exams(coming, days)

    def courses(service, con) -> list[dict]:    # 지금 학기 + 막 끝난 학기 (학기 규칙 G8)
        return [c for sid in service.active_semesters(con, today) for c in service.build_semester(con, sid, now)[1]]

    out: dict[str, Callable[[], dict]] = {
        "schedule": lambda: picks.schedule(_events(today.isoformat(), (today + P.AHEAD).isoformat()))}
    if eclass_data.f6:
        out["assignments"] = lambda: picks.assignments(eclass_data.load_assignments(), checked(), today)
        out["posts"] = posts
    if exams.f5:
        out["exams"] = exam
    if attendance.f3:
        out["attendance"] = lambda: picks.attendance(read(attendance.f3, courses))
    if scholarship.f11:
        out["scholarships"] = lambda: picks.scholarships(
            read(scholarship.f11, lambda s, con: s.evaluate(con, scholarship.get_profile(), today)), today)
    if activity.f12:
        out["opportunities"] = lambda: picks.opportunities(
            read(activity.f12, lambda s, con: s.evaluate(con, activity.get_profile(), today)), today)
    if graduation.f2:
        out["graduation"] = lambda: picks.graduation(read(graduation.f2, lambda s, con: s.status(con, get_profile())))
    return out


def _build(now: datetime, since: dict[str, datetime]) -> tuple[list[dict], list[str], dict[str, dict]]:
    """(알림 목록, 이번에 못 읽은 알림의 종류, {종류: 자료}) — since 의 열쇠가 사용자가 고른 종류다.
    고르지 않은 종류는 자료를 만들지 않고, 그 알림은 notices.build 가 걸러 낸다.
    못 읽은 것은 빼고 준다. 서버는 전에 받은 것을 그대로 둔다."""
    from phone import config as P, notices, picks   # type: ignore[import-not-found]
    planned, keep, data = [], [], {}
    for kind, load in _planned(now - P.GRACE, now + P.AHEAD, now + P.BRIEFING_AHEAD).items():
        if picks.PICK_OF[kind] not in since:
            continue
        try:
            planned += [{**n, "kind": kind} for n in load()]
        except Exception:                       # noqa: BLE001 — 기능 하나가 깨져도 나머지는 간다
            C.log_exc(f"phone.{kind}")
            keep.append(kind)
    for pick, make in _data(now).items():
        if pick not in since:
            continue
        try:
            data[pick] = make()
        except Exception:                       # noqa: BLE001
            C.log_exc(f"phone.{pick}")
    return notices.build(academic.f1.notices_since(get_profile(), now - P.KEEP), planned, since), keep, data


def router(load_events: EventsLoader, gap_blocks: EventsLoader):
    """load_events = 합친 캘린더, gap_blocks = 공강 공부 블록 (main.py 가 다른 화면과 같은 것을 넘긴다)."""
    global _events, _gaps
    _events, _gaps = load_events, gap_blocks
    return c5.build_router(_build) if c5 else None


def status() -> dict:
    if not c5:
        return {"available": False, "error": _error}
    try:
        return c5.status_summary(_build)
    except Exception as e:                      # noqa: BLE001
        C.log_exc("phone.status")
        return {"available": False, "error": f"{type(e).__name__}: {e}"}


def after_collect() -> None:
    """앱을 켜지 않은 동안의 예약 수집이 끝났다 — 새로 생긴 과제 · 글과 그 알림을 휴대폰에 보낸다."""
    from . import main  # noqa: F401 — 합친 캘린더를 엮는다 (router 를 부른다)
    if c5:
        eclass_data.deliver()
        exams.sync()                            # 새 공지의 시험 · 바뀐 시험 날짜를 알림으로 — 아래 _build 는 알림 센터에 이미 있는 것만 보낸다 (2026-12-31)
        c5.service.sync(_build)
