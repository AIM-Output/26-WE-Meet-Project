"""F16 팀플 일정 조율 — ../F16_Team_agent 의 API(team.api)를 이 서버에 붙인다.

방 만들기 · 들어가기 · 되는 시간 · 추천 시간 · 확정은 전부 F16_Team_agent 에 있다. 여기서는
  - 라우터(/api/team*)를 include 하고,
  - '내 일정으로 채우기'가 읽을 일정을 넘겨주고 — 수업(F3) · 시험(F5) · 내 일정(C1), 공강 계산(F8)이 읽는 것과 같다,
  - 확정된 시간을 C1 내 일정(분류 '팀플', origin='team:<방>')으로 넣고 · 고치고 · 뺀다,
  - 알림(시간 확정 · 바뀜 · 취소 · 사람들이 시간을 냄 · 방이 닫힘)을 알림 센터(F1 notifications 표, kind='team')에 넣는다,
  - 이름표의 학과 · 학번을 처음 채울 프로필(C2)을 넘겨주고,
  - /api/status 에 타일 숫자를 싣는다 — 겸사겸사 들어 있는 방에 달라진 것이 있는지 뒤에서 확인한다.
F16 쪽 모듈은 표준 라이브러리 + fastapi 만 쓰므로 이 백엔드의 .venv 에 더 설치할 것이 없다.

F16 폴더가 없거나 불러오지 못해도 나머지 화면은 그대로 동작해야 한다 → available=False 로 알린다.
"""
from __future__ import annotations

import sys
from typing import Callable, Optional

from . import calendar_events
from . import config as C
from .student_profile import get_profile

_error: Optional[str] = None
CATEGORY = "team"                               # C1 분류 '팀플'


def _load():
    global _error
    if not (C.F16_AGENT_DIR / "team" / "api.py").exists():
        _error = C.load_failed("팀플", C.F16_AGENT_DIR)
        return None
    if str(C.F16_AGENT_DIR) not in sys.path:
        sys.path.insert(0, str(C.F16_AGENT_DIR))
    try:
        from team import api as f16_api         # type: ignore[import-not-found]
        return f16_api
    except Exception as e:                      # noqa: BLE001 — 어떤 이유로든 F16 이 못 뜨면 나머지는 살린다
        _error = C.load_failed("팀플", C.F16_AGENT_DIR, e)
        return None


f16 = _load()


def _put_event(origin: str, fields: dict) -> None:
    """확정된 시간 → C1 내 일정. 같은 방의 것이 이미 있으면 그것을 고친다(제목 · 때 · 메모만 — 사용자가 바꾼 분류는 그대로 둔다)."""
    if not calendar_events.c1:
        return                                  # 캘린더가 없으면 넣을 곳도 없다
    from calendar_core import store as c1store  # type: ignore[import-not-found]
    old = c1store.find_by_origin(origin)
    if old:
        c1store.update_event(int(old["id"]), fields)
    else:
        c1store.create_event(**fields, all_day=False, category=CATEGORY, is_todo=False, done=False, origin=origin)


def _drop_event(origin: str) -> None:
    """방장이 확정을 취소했다 — 넣어 둔 일정을 뺀다."""
    if not calendar_events.c1:
        return
    from calendar_core import store as c1store  # type: ignore[import-not-found]
    old = c1store.find_by_origin(origin)
    if old:
        c1store.delete_event(int(old["id"]))


def _notify(note: dict) -> None:
    """팀플 알림 → 알림 센터. 알림 표는 F1 이 처음 만들었다(types.ts AppNotification.kind='team')."""
    try:
        from bachelor import notify as f1notify, store as f1store   # type: ignore[import-not-found]
    except Exception:                           # noqa: BLE001 — F1 이 없으면 알림 센터가 없다
        return
    with f1store.connect() as con:
        f1notify.push(con, "team", note["ref"], note["title"], note["body"], note["href"], nid=note["id"],
                      upsert=bool(note.get("upsert")))


def router(busy: Callable[[str, str], list[dict]]):
    """busy = 시간을 차지하는 일정 (main.py 가 공강 계산 F8 과 같은 것을 넘긴다)."""
    if not f16:
        return None
    return f16.build_router(f16.Hooks(busy=busy, profile=get_profile, notify=_notify, put_event=_put_event, drop_event=_drop_event))


def status() -> dict:
    if not f16:
        return {"available": False, "error": _error}
    try:
        return f16.status_summary()
    except Exception as e:                      # noqa: BLE001
        C.log_exc("team.status")
        return {"available": False, "error": f"{type(e).__name__}: {e}"}
