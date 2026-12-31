"""대시보드(univ_us_local)에 붙이는 F16 팀플 API — FastAPI APIRouter. (Frontend-Route 18절)

    GET    /api/team?live=1                    {consented, card, rooms, now, checkedAt, error, limits} — live 면 서버와 한 번 맞춘 뒤
    POST   /api/team/rooms                     {name, dates, from, to, length, me, agree} 방 만들기 (처음에는 agree 가 있어야 한다)
    POST   /api/team/join                      {code, me, agree} 초대 코드로 들어가기
    GET    /api/team/rooms/{id}                {room, heat, best, now, error} 방 하나 — 달라진 것이 있는지 서버에 묻는다
    PUT    /api/team/rooms/{id}/slots          {slots} 내 되는 시간 내기 (null 이면 거두기)
    POST   /api/team/rooms/{id}/autofill       {slots, seen} 내 캘린더에서 비어 있는 칸 — 서버에 보내지 않는다
    PUT    /api/team/rooms/{id}/me             {name, dept, sid} 이 방의 내 이름표
    DELETE /api/team/rooms/{id}/me             방에서 나가기
    PUT    /api/team/rooms/{id}/confirmed      {date, start, length, place, note} 시간 확정 · 바꾸기 (방장)
    DELETE /api/team/rooms/{id}/confirmed      확정 취소 (방장)
    PATCH  /api/team/rooms/{id}                {name, length} 방 이름 · 만날 길이 (방장)
    POST   /api/team/rooms/{id}/code           초대 코드 새로 만들기 (방장)
    DELETE /api/team/rooms/{id}/members/{mid}  내보내기 (방장)
    DELETE /api/team/rooms/{id}                방 닫기 (방장)
    DELETE /api/team                           서버에서 내 것 모두 지우기

방을 바꾸는 요청의 답은 방 하나를 볼 때와 같은 모양이다. 나가기 · 닫기 · 모두 지우기의 답은 GET /api/team 과 같다.
실패하면 다른 기능처럼 {detail: 화면에 그대로 보일 문장}.
"""
from __future__ import annotations

from typing import Annotated, Any, Callable, Optional

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from . import config as C
from . import service
from .server import Failed
from .service import Hooks

DAY = r"^\d{4}-\d{2}-\d{2}$"
Id = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,64}$")]     # 방 · 참여자의 번호 — 서버 주소에 그대로 들어간다
MINUTES = dict(ge=0, le=24 * 60, multiple_of=C.STEP)


class CardIn(BaseModel):
    name: str = Field(min_length=1, max_length=C.NAME_MAX * 2)        # 빈칸을 다듬기 전의 길이 — 다듬은 뒤는 service 가 본다
    dept: str = Field("", max_length=C.DEPT_MAX * 2)
    sid: str = Field("", max_length=C.SID_MAX * 2)


class RoomIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: str = Field(min_length=1, max_length=C.ROOM_NAME_MAX * 2)
    dates: list[str] = Field(min_length=1, max_length=C.MAX_DATES)
    start: int = Field(alias="from", **MINUTES)
    end: int = Field(alias="to", **MINUTES)
    length: int = Field(ge=C.STEP, le=C.MAX_LENGTH, multiple_of=C.STEP)
    me: CardIn
    agree: bool = False


class JoinIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    me: CardIn
    agree: bool = False


class SlotsIn(BaseModel):
    slots: Optional[dict[str, str]]


class ConfirmIn(BaseModel):
    date: str = Field(pattern=DAY)
    start: int = Field(**MINUTES)
    length: Optional[int] = Field(None, ge=C.STEP, le=C.MAX_LENGTH, multiple_of=C.STEP)
    place: str = Field("", max_length=C.PLACE_MAX * 2)
    note: str = Field("", max_length=C.NOTE_MAX * 2)


class RenameIn(BaseModel):
    name: Optional[str] = Field(None, max_length=C.ROOM_NAME_MAX * 2)
    length: Optional[int] = Field(None, ge=C.STEP, le=C.MAX_LENGTH, multiple_of=C.STEP)


def status_summary() -> dict:
    """/api/status 의 team 칸 — 1분마다 불린다. 겸사겸사 들어 있는 방에 달라진 것이 있는지 뒤에서 확인한다."""
    service.tick()
    return {"available": True, **service.summary()}


def _answer(work: Callable[[], Any]) -> Any:
    try:
        return work()
    except Failed as e:
        raise HTTPException(e.status if e.status in (400, 403, 404, 409, 429) else 503, e.message)


def build_router(hooks: Optional[Hooks] = None) -> APIRouter:
    """hooks = 캘린더 · 알림 · 프로필에 닿는 길 (univ_us_local/backend/app/team.py 가 채운다)."""
    if hooks is not None:
        service.hooks = hooks
    r = APIRouter(prefix="/api/team", tags=["F16 팀플"])

    @r.get("")
    def get_team(live: bool = False) -> dict:
        return service.view(live)

    @r.post("/rooms")
    def post_room(body: RoomIn) -> dict:
        if any(not _is_day(day) for day in body.dates) or body.end <= body.start or body.length > body.end - body.start:
            raise HTTPException(400, "날짜와 시간대를 다시 확인해 주세요")
        room = {"name": body.name, "dates": body.dates, "from": body.start, "to": body.end, "length": body.length}
        return _answer(lambda: service.create(room, body.me.model_dump(), body.agree))

    @r.post("/join")
    def post_join(body: JoinIn) -> dict:
        return _answer(lambda: service.join(body.code, body.me.model_dump(), body.agree))

    @r.get("/rooms/{room_id}")
    def get_room(room_id: Id, live: bool = True) -> dict:
        return _answer(lambda: service.room(room_id, live))

    @r.put("/rooms/{room_id}/slots")
    def put_slots(room_id: Id, body: SlotsIn) -> dict:
        return _answer(lambda: service.set_slots(room_id, body.slots))

    @r.post("/rooms/{room_id}/autofill")
    def post_autofill(room_id: Id) -> dict:
        return _answer(lambda: service.autofill(room_id))

    @r.put("/rooms/{room_id}/me")
    def put_me(room_id: Id, body: CardIn) -> dict:
        return _answer(lambda: service.set_card(room_id, body.model_dump()))

    @r.delete("/rooms/{room_id}/me")
    def delete_me(room_id: Id) -> dict:
        return _answer(lambda: service.leave(room_id))

    @r.put("/rooms/{room_id}/confirmed")
    def put_confirmed(room_id: Id, body: ConfirmIn) -> dict:
        return _answer(lambda: service.confirm(room_id, body.date, body.start, body.length, body.place, body.note))

    @r.delete("/rooms/{room_id}/confirmed")
    def delete_confirmed(room_id: Id) -> dict:
        return _answer(lambda: service.unconfirm(room_id))

    @r.patch("/rooms/{room_id}")
    def patch_room(room_id: Id, body: RenameIn) -> dict:
        return _answer(lambda: service.rename(room_id, body.name, body.length))

    @r.post("/rooms/{room_id}/code")
    def post_code(room_id: Id) -> dict:
        return _answer(lambda: service.new_code(room_id))

    @r.delete("/rooms/{room_id}/members/{member_id}")
    def delete_member(room_id: Id, member_id: Id) -> dict:
        return _answer(lambda: service.kick(room_id, member_id))

    @r.delete("/rooms/{room_id}")
    def delete_room(room_id: Id) -> dict:
        return _answer(lambda: service.close(room_id))

    @r.delete("")
    def delete_all() -> dict:
        return _answer(service.forget)

    return r


def _is_day(value: str) -> bool:
    from datetime import date
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


__all__ = ["build_router", "status_summary", "service", "Hooks"]
