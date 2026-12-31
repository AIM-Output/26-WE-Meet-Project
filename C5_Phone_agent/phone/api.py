"""대시보드(univ_us_local)에 붙이는 C5 휴대폰 API — FastAPI APIRouter. (Frontend-Route 21절)

    GET    /api/phone?live=1        {consented, picks, phones, code, sentAt, error} — live 면 서버에 물어 코드를 넣고 기다리는 휴대폰까지
    PUT    /api/phone/picks         {picks, agree} 휴대폰에서 볼 것 바꾸기 (처음에는 agree 가 있어야 한다). 끈 것은 서버에서 바로 지운다
    POST   /api/phone/code          {code, expiresIn, url} 연결 코드 만들기 — 고르고 동의한 뒤에만
    DELETE /api/phone/code          코드 거두기 · 기다리는 휴대폰 거절
    POST   /api/phone/allow         {check} 기다리는 휴대폰 허용 — check 는 화면에 보인 확인 숫자
    POST   /api/phone/test          {sent, failed} 시험 알림
    DELETE /api/phone/{id}          그 휴대폰 끊기
    DELETE /api/phone               모두 끊고 서버에서 지우기

실패하면 다른 기능처럼 {detail: 화면에 그대로 보일 문장}.
"""
from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import service
from .picks import PICKS
from .server import Failed


class PicksIn(BaseModel):
    picks: list[Literal[tuple(PICKS)]]                    # type: ignore[valid-type]
    agree: bool = False


class AllowIn(BaseModel):
    check: str = Field(min_length=1, max_length=10)


def status_summary(build: service.Build) -> dict:
    """/api/status 의 phone 칸 — 1분마다 불린다. 겸사겸사 고른 자료와 알림을 맞춘다."""
    service.tick(build)
    return {"available": True, "phones": len(service.view()["phones"])}


def _answer(work: Callable[[], Any]) -> Any:
    try:
        return work()
    except Failed as e:
        raise HTTPException(e.status if e.status in (409, 429) else 503, e.message)


def build_router(build: service.Build) -> APIRouter:
    r = APIRouter(prefix="/api/phone", tags=["C5 휴대폰"])

    @r.get("")
    def get_phone(live: bool = False) -> dict:
        return _answer(lambda: service.view(live))

    @r.put("/picks")
    def put_picks(body: PicksIn) -> dict:
        out = _answer(lambda: service.set_picks(body.picks, body.agree))
        service.tick(build)                               # 새로 고른 것을 1분을 기다리지 않고 바로 올린다
        return out

    @r.post("/code")
    def post_code() -> dict:
        return _answer(service.new_code)

    @r.delete("/code")
    def delete_code() -> dict:
        _answer(service.cancel_code)
        return {"ok": True}

    @r.post("/allow")
    def post_allow(body: AllowIn) -> dict:
        out = _answer(lambda: service.allow(body.check))
        service.tick(build)                               # 1분을 기다리지 않고 바로 올린다
        return out

    @r.post("/test")
    def post_test() -> dict:
        return _answer(service.test)

    @r.delete("/{phone_id}")
    def delete_one(phone_id: str) -> dict:
        return _answer(lambda: service.disconnect(phone_id))

    @r.delete("")
    def delete_all() -> dict:
        return _answer(service.forget)

    return r


__all__ = ["build_router", "status_summary", "service"]
