"""대시보드(univ_us_local)에 붙이는 F9 API — FastAPI APIRouter. (Frontend-Route 14-6)

    GET    /api/chat/status                       {available, llmConfigured, model?, local?, engine, external} (/api/status 의 chat 칸과 같다)
    GET    /api/chat/model                        내장 모델 상태 {state, progress?, error?, message?, model} — 내려받는 동안 화면이 자주 부른다
    POST   /api/chat/model/download               모델 파일 · llama-server 내려받기 시작 (이미 받는 중이면 그대로) → 상태
    POST   /api/chat/model/cancel                 내려받기 멈춤 (받은 만큼은 남겨 다음에 이어 받는다) → 상태
    GET    /api/chat/messages?before=&limit=100   {messages: ChatMsg[]} 오래된 → 최신 (만료된 미리보기는 state=expired)
    DELETE /api/chat/messages                     204 — 메시지 · 대기 동작 전부 삭제
    POST   /api/chat                              {text, engine?, confirmPii?} → {reply, messages(이번 턴에 새로 생긴 것), warn?}
                                                  engine 이 없으면 local(이 PC 안에서). external 은 동의 + 연결이 있어야 한다.
                                                  warn — 외부 AI 로 보내기 전 개인정보 확인: 아무것도 저장 · 전송하지 않았다. confirmPii 로 다시 보낸다
    POST   /api/chat/actions/{id}/confirm         {title?, start?, end?, allDay?, category?} → {messages: [preview(confirmed), system]}
    POST   /api/chat/actions/{id}/cancel          → {messages: [preview(canceled)]}

  외부 AI (2026-12-26 — F9 D6 · R45~R49. 순서는 동의 → 연결 저장 → 엔진 고르기)
    GET    /api/chat/external                     연결 보기 {providers, provider, baseUrl, model, configured, hasKey, keyHint, local, consented …} — 키는 끝 4글자만
    PUT    /api/chat/external/consent             {agree: true} → 연결 보기 (철회는 아래 DELETE)
    PUT    /api/chat/external                     {provider, baseUrl, model, apiKey?} → 연결 보기 (동의 전 409 · 값이 틀리면 422, 아무것도 바꾸지 않는다)
    DELETE /api/chat/external                     키 · 연결 · 동의를 지우고 엔진을 이 PC 로 → 연결 보기
    POST   /api/chat/external/models              {baseUrl?, apiKey?} → {models: [이름]} — 저장된 키는 저장된 주소로만 보낸다
    POST   /api/chat/external/test                저장된 연결 시험 → {ok, tools, error} (시험 문장 하나만 보낸다)
    PUT    /api/chat/engine                       {engine: local|external} → status 와 같은 모양

**쓰기 도구는 /api/chat 에서 실행되지 않는다.** 미리보기만 만들고, 실제 변경은 confirm 에서만 일어난다(F9-R40) — 어느 엔진이든 같다.
핸들러는 동기 def 다 — LLM 호출(urllib)이 막히는 동안 이벤트 루프를 붙잡지 않게 스레드풀에서 돈다.

의존성: fastapi + 표준 라이브러리. 캘린더 · 다른 기능 값 · C1 쓰기는 백엔드가 Deps 로 넘겨준다.
"""
from __future__ import annotations

from typing import Any, Callable, Optional, Union

from fastapi import APIRouter, Body, HTTPException, Query, Response

from . import config as C
from . import external, external_llm, external_turn, llm, local_llm, service, store
from .tools import Deps

__all__ = ["Deps", "build_router", "configure", "model_status", "on_launch", "status_summary"]

_deps = Deps()


def configure(deps: Union[Deps, dict, None]) -> Deps:
    """백엔드가 넘겨준 의존을 기억한다 (dict 도 받는다 — Deps 의 칸 이름)."""
    global _deps
    if deps is None:
        _deps = Deps()
    elif isinstance(deps, Deps):
        _deps = deps
    else:
        _deps = Deps(**deps)
    return _deps


def on_launch() -> None:
    """앱을 켤 때 한 번 (백엔드 main.lifespan) — 지난번에 앱이 강제로 끝나며 남은 llama-server 를 끈다(맥)."""
    local_llm.kill_stale()


def model_status() -> dict:
    """내장 모델 상태 — 바깥 서버를 쓰거나 꺼 둔 설정이면 {"state": "off"}."""
    if C.llm_mode() != "local":
        return {"state": "off"}
    return local_llm.status()


def status_summary() -> dict:
    """/api/status 의 chat 칸 — 화면이 입력창을 잠글지 정한다(F9-S09).
    내장 모델을 쓰는 설정이면 local 칸(없음 · 내려받는 중 · 준비됨 …)이 붙는다 — 화면이 '모델 내려받기' 를 보여 준다."""
    out: dict[str, Any] = {"available": True, "llmConfigured": C.llm_configured()}
    if C.llm_mode() == "local":
        out["local"] = local_llm.status()
        if out["local"]["model"].get("name"):
            out["model"] = out["local"]["model"]["name"]
    elif C.LLM_MODEL:
        out["model"] = C.LLM_MODEL
    # llmConfigured · model · local 은 '이 PC 안에서' 엔진의 상태다. 외부 AI 는 따로 — 동의했고 연결이 있으면 ready.
    try:
        out["engine"], out["external"] = external.engine(), external.summary()
    except Exception:                                    # noqa: BLE001 — 설정 파일 · 금고를 못 읽어도 대화의 나머지는 살린다
        out["engine"] = "local"
        out["external"] = {"consented": False, "configured": False, "ready": False, "model": "", "provider": "", "local": False}
    return out


def _errors(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except (service.Invalid, external.Invalid) as e:
        raise HTTPException(422, str(e))
    except service.NotFound as e:
        raise HTTPException(404, str(e))
    except (service.Conflict, external.NotAllowed) as e:
        raise HTTPException(409, str(e))
    except service.Unavailable as e:
        raise HTTPException(503, str(e))
    except llm.NotConfigured as e:
        raise HTTPException(503, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))


def _text_field(body: dict, key: str) -> Optional[str]:
    v = body.get(key)
    if v is not None and not isinstance(v, str):
        raise HTTPException(422, f"{key} 는 문자열입니다")
    return v


def build_router(deps: Union[Deps, dict, None] = None) -> APIRouter:
    if deps is not None:
        configure(deps)
    r = APIRouter(tags=["F9 대화"])

    @r.get("/api/chat/status")
    def get_status() -> dict:
        return status_summary()

    @r.get("/api/chat/model")
    def get_model() -> dict:
        return model_status()

    @r.post("/api/chat/model/download")
    def post_model_download() -> dict:
        if C.llm_mode() != "local":
            raise HTTPException(409, "내장 모델을 쓰지 않는 설정입니다")
        try:
            return local_llm.start_download()
        except local_llm.LocalError as e:
            raise HTTPException(409, str(e))

    @r.post("/api/chat/model/cancel")
    def post_model_cancel() -> dict:
        if C.llm_mode() != "local":
            return {"state": "off"}
        return local_llm.cancel_download()

    @r.get("/api/chat/messages")
    def get_messages(before: Optional[str] = None,
                     limit: int = Query(C.HISTORY_LIMIT, ge=1, le=C.HISTORY_MAX)) -> dict:
        with store.connect() as con:
            return service.messages(con, _deps, before, limit)

    @r.delete("/api/chat/messages", status_code=204)
    def delete_messages() -> Response:
        with store.connect() as con:
            service.clear(con)
        return Response(status_code=204)

    @r.post("/api/chat")
    def post_chat(body: Any = Body(default=None)) -> dict:
        body = body if isinstance(body, dict) else {}
        text = _text_field(body, "text")
        engine = body.get("engine") or "local"           # 화면이 메시지마다 적어 보낸다 — 없으면 밖으로 나가지 않는 쪽
        if engine not in C.ENGINES:
            raise HTTPException(422, C.MSG["bad_engine"])
        confirm_pii = body.get("confirmPii") is True

        def run():
            with store.connect() as con:
                if engine == "external":
                    return external_turn.turn(con, _deps, text, confirm_pii)
                return service.turn(con, _deps, text)
        return _errors(run)

    # ── 외부 AI (동의 → 연결 저장 → 엔진 고르기) ──

    @r.get("/api/chat/external")
    def get_external() -> dict:
        return external.view()

    @r.put("/api/chat/external/consent")
    def put_external_consent(body: Any = Body(default=None)) -> dict:
        if not (isinstance(body, dict) and body.get("agree") is True):
            raise HTTPException(422, "agree 는 true 입니다 — 철회는 DELETE /api/chat/external")
        return external.agree(service.now_of(_deps))

    @r.put("/api/chat/external")
    def put_external(body: Any = Body(default=None)) -> dict:
        body = body if isinstance(body, dict) else {}
        provider, base_url = _text_field(body, "provider"), _text_field(body, "baseUrl")
        model, api_key = _text_field(body, "model"), _text_field(body, "apiKey")
        return _errors(lambda: external.save(provider or "custom", base_url or "", model or "", api_key))

    @r.delete("/api/chat/external")
    def delete_external() -> dict:
        return external.clear()

    @r.post("/api/chat/external/models")
    def post_external_models(body: Any = Body(default=None)) -> dict:
        body = body if isinstance(body, dict) else {}
        base_url, api_key = _text_field(body, "baseUrl"), _text_field(body, "apiKey")

        def run():
            base, key = external.models_target(base_url, api_key)
            return {"models": external_llm.models(base, key)}
        return _errors(run)

    @r.post("/api/chat/external/test")
    def post_external_test() -> dict:
        if not external.consented():
            raise HTTPException(409, C.MSG["ext_no_consent"])
        slot = external.slot()
        if not slot.ready:
            return {"ok": False, "tools": False, "error": "먼저 주소 · 모델 · 키를 저장해 주세요"}
        return external_llm.probe(slot)

    @r.put("/api/chat/engine")
    def put_engine(body: Any = Body(default=None)) -> dict:
        value = body.get("engine") if isinstance(body, dict) else None

        def run():
            external.set_engine(value if isinstance(value, str) else "")
            return status_summary()
        return _errors(run)

    @r.post("/api/chat/actions/{action_id}/confirm")
    def post_confirm(action_id: str, body: Any = Body(default=None)) -> dict:
        def run():
            with store.connect() as con:
                return service.confirm(con, _deps, action_id, body if isinstance(body, dict) else {})
        return _errors(run)

    @r.post("/api/chat/actions/{action_id}/cancel")
    def post_cancel(action_id: str) -> dict:
        def run():
            with store.connect() as con:
                return service.cancel(con, _deps, action_id)
        return _errors(run)

    return r
