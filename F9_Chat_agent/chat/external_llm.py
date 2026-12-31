"""외부 AI 호출 — OpenAI Responses / OpenAI 호환 chat/completions (urllib, 스트리밍 없음). 요구사항 F9 D6.

연결 정보(주소 · 키 · 모델)는 external.slot() — 사용자가 화면에서 저장한 것뿐이다(.env 는 보지 않는다).

    chat(messages, tools, slot=)   한 번에 받기 → assistant 메시지 {role, content, tool_calls?}
    models(base_url, key)          그 주소의 모델 이름 목록 (연결 화면의 '모델 목록 불러오기')
    probe(slot)                    연결 시험 — 대화가 되는지 · 도구 호출을 하는지

주소에 따라 요청 모양이 셋이다
    api.openai.com                       /responses        max_output_tokens · store=false · 추론 상태는 한 턴 안에서만 되돌려 보낸다
    학교 게이트웨이(hello.timelyai.io …)   /chat/completions max_completion_tokens (temperature 를 받지 않는 모델이 있다)
    그 밖의 OpenAI 호환 주소               /chat/completions temperature · max_tokens
                                         — 서버가 이 두 값을 거절하면(400) max_completion_tokens 모양으로 한 번만 다시 보낸다

실패는 모두 ExternalError 하나로 올린다 — str(e) 가 사용자에게 보일 문장이고 **키는 넣지 않는다**. 내장 모델로 대신 넘어가지 않는다.
여기서는 아무것도 저장 · 로그하지 않는다. 다른 주소로 넘기는 응답(3xx)은 따라가지 않는다 — 키가 다른 곳으로 가지 않게.

Fiveguys 판(campus/CA2_Assistant_agent/assistant/llm.py)에서 옮겼다 — 스트리밍 · 임베딩은 가져오지 않았다.
"""
from __future__ import annotations

import http.client
import json
import ssl
import urllib.error
import urllib.request
from typing import Any, Optional
from urllib.parse import urlsplit

from . import config as C
from . import loopback
from .external import Slot
from .llm import LLMError

Message = dict[str, Any]


class ExternalError(LLMError):
    """외부 AI 쪽 실패 (502). status · detail 은 서버가 거절했을 때의 HTTP 상태와 서버가 적어 준 이유."""

    def __init__(self, message: str, status: Optional[int] = None, detail: str = ""):
        super().__init__(message)
        self.status = status
        self.detail = detail


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):     # noqa: ANN001, D102
        return None                                      # 3xx 를 따라가지 않는다 → HTTPError 로 올라온다


def _ssl_context() -> ssl.SSLContext:
    """OS 신뢰 저장소(Windows 인증서 저장소 · 맥 키체인)를 쓴다 — local_llm 과 같은 처리. truststore 가 없으면 기본값."""
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:                                    # noqa: BLE001
        return ssl.create_default_context()


def _open(req: urllib.request.Request, timeout: float):
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=_ssl_context()),
                                         *loopback.handlers(req.full_url))
    return opener.open(req, timeout=timeout)


# ---------------------------------------------------------------- 실패 이유

_ERRORS = (OSError, http.client.HTTPException, KeyError, IndexError, TypeError, ValueError, AttributeError)


def _detail(e: urllib.error.HTTPError) -> str:
    """서버가 본문에 적어 준 이유(있으면) — 무엇이 틀렸는지 알 수 있게 앞부분만. 키는 응답 본문에 없다."""
    try:
        data = json.loads(e.read().decode("utf-8", "replace"))
        err = (data[0] if isinstance(data, list) else data).get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        return " ".join(str(msg).split())[:200] if msg else ""
    except Exception:                                    # noqa: BLE001
        return ""


def _http_text(code: int, detail: str) -> str:
    if 300 <= code < 400:
        return f"주소가 다른 곳으로 넘깁니다 ({code}) — 주소를 다시 확인해 주세요"
    fixed = {401: "키가 맞지 않습니다 (401)", 403: "이 키로는 쓸 수 없습니다 (403)", 404: "주소나 모델 이름이 맞지 않습니다 (404)",
             429: "사용 한도를 넘었습니다 (429) — 잠시 뒤 다시 해 보세요"}
    return fixed.get(code) or f"서버 오류 ({code})" + (f" — {detail}" if detail else "")


def _failure(e: Exception) -> ExternalError:
    """예외 → 사용자에게 보여 줄 실패 (키는 넣지 않는다)."""
    if isinstance(e, ExternalError):
        return e
    if isinstance(e, urllib.error.HTTPError):
        detail = _detail(e)
        return ExternalError(_http_text(e.code, detail), e.code, detail)
    if isinstance(e, OSError):                           # URLError · 타임아웃 · 연결 끊김 · 인증서 오류
        return ExternalError("서버에 연결하지 못했습니다 — 주소와 네트워크를 확인해 주세요")
    return ExternalError("응답을 읽지 못했습니다 — 주소가 맞는지 확인하고 다시 보내 주세요")


def _request(url: str, key: str, body: Optional[dict], timeout: float) -> Any:
    """POST(body 가 있으면) 또는 GET → JSON. 실패는 ExternalError."""
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET", headers=headers)
        with _open(req, timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except _ERRORS as e:
        raise _failure(e) from e


# ---------------------------------------------------------------- 요청 모양

def _uses_responses(slot: Slot) -> bool:
    return urlsplit(slot.base_url).hostname == "api.openai.com"


def _uses_openai_chat(slot: Slot) -> bool:
    """학교의 OpenAI 직접 게이트웨이 — Chat Completions 로 추론 모델까지 내준다(max_completion_tokens)."""
    url = urlsplit(slot.base_url)
    return (url.scheme == "https" and url.hostname == "hello.timelyai.io"
            and url.path.rstrip("/") == "/api/v2/chat/direct/openai")


def _wire(msg: Message) -> Message:
    """chat/completions 로 보낼 때 — 이 모듈만 쓰는 표시(_responses_output)는 뗀다."""
    return {k: v for k, v in msg.items() if not k.startswith("_")}


def _prepare(slot: Slot, messages: list[Message], tools: Optional[list[dict]], temperature: float,
             max_tokens: Optional[int]) -> dict:
    if not slot.ready:
        raise ExternalError(C.MSG["ext_not_configured"])
    if _uses_responses(slot):
        return _responses_body(slot, messages, tools, C.EXTERNAL_MAX_OUTPUT_TOKENS if max_tokens is None else max_tokens)
    body: dict[str, Any] = {"model": slot.model, "messages": [_wire(m) for m in messages]}
    if _uses_openai_chat(slot):
        body["max_completion_tokens"] = C.EXTERNAL_MAX_OUTPUT_TOKENS if max_tokens is None else max_tokens
    else:
        body.update(temperature=temperature, max_tokens=C.EXTERNAL_MAX_TOKENS if max_tokens is None else max_tokens)
    if tools:
        body["tools"] = tools
    return body


def _as_completion_tokens(body: dict, max_tokens: Optional[int]) -> dict:
    """temperature · max_tokens 를 받지 않는 모델용 — max_completion_tokens 하나만 남긴다."""
    out = {k: v for k, v in body.items() if k not in ("temperature", "max_tokens")}
    out["max_completion_tokens"] = C.EXTERNAL_MAX_OUTPUT_TOKENS if max_tokens is None else max_tokens
    return out


def _params_rejected(e: ExternalError) -> bool:
    d = (e.detail or "").lower()
    return e.status == 400 and ("max_tokens" in d or "temperature" in d)


def _text_of(content: Any) -> str:
    """content 가 조각 목록으로 오는 제공자도 있다 — 글자만 잇는다."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    return ""


def _clean(msg: Message) -> Message:
    """다음 요청의 messages 에 그대로 다시 넣을 수 있는 모양으로 — 빈 tool_calls 는 뺀다(일부 제공자가 빈 목록을 거부한다).
    도구 호출에 붙어 온 다른 값(예: Gemini 의 extra_content.google.thought_signature)은 그대로 둔다 — 빠지면 다음 요청을 거절한다."""
    out: Message = {"role": "assistant", "content": _text_of(msg.get("content"))}
    if msg.get("tool_calls"):
        out["tool_calls"] = msg["tool_calls"]
    return out


def _completed_chat(message: Message, reason: Optional[str], strict: bool) -> Message:
    """strict(학교 게이트웨이)면 끝난 이유까지 본다. 그 밖의 제공자는 이유 표기가 제각각이라 '잘려서 빈 답'만 실패로 본다."""
    empty = not (message.get("content") or message.get("tool_calls"))
    if reason == "length" and (strict or empty):
        raise ExternalError("AI 응답이 길어 중간에 끊겼습니다 — 질문을 나눠서 다시 보내 주세요")
    if strict and (reason not in ("stop", "tool_calls") or empty):
        raise ExternalError("AI 답변이나 도구 호출이 완료되지 않았습니다 — 다시 보내 주세요")
    return message


def _responses_body(slot: Slot, messages: list[Message], tools: Optional[list[dict]], max_tokens: int) -> dict:
    items: list[dict] = []
    for msg in messages:
        if msg.get("_responses_output"):
            # 한 턴의 도구 왕복 안에서 추론 상태(암호화된 것) · 호출 id 를 그대로 되돌려 보낸다. 메모리에만 두고 저장 · 화면에 내지 않는다.
            items.extend(msg["_responses_output"])
        elif msg.get("role") == "tool":
            items.append({"type": "function_call_output", "call_id": msg["tool_call_id"], "output": msg.get("content") or ""})
        else:
            if msg.get("content") or not msg.get("tool_calls"):
                items.append({"role": msg["role"], "content": msg.get("content") or ""})
            for call in msg.get("tool_calls") or []:
                fn = call["function"]
                items.append({"type": "function_call", "call_id": call["id"], "name": fn["name"],
                              "arguments": fn["arguments"]})
    # 샘플링 · 추론 세기는 모델 기본값을 쓴다 — temperature 나 reasoning 을 보내려면 모델 이름별 규칙이 필요해진다.
    body: dict[str, Any] = {"model": slot.model, "input": items, "max_output_tokens": max_tokens,
                            "store": False, "include": ["reasoning.encrypted_content"]}
    if tools:
        body["tools"] = [{"type": "function", **t["function"], "strict": t["function"].get("strict", False)} for t in tools]
    return body


def _response_message(response: dict) -> Message:
    if response.get("status") == "failed" or response.get("error"):
        err = response.get("error") or {}
        raise ExternalError(f"AI 응답 오류 — {str(err.get('message') or '응답을 만들지 못했습니다')[:200]}")
    if response.get("status") == "incomplete":
        if (response.get("incomplete_details") or {}).get("reason") == "max_output_tokens":
            raise ExternalError("AI 응답이 길어 중간에 끊겼습니다 — 질문을 나눠서 다시 보내 주세요")
        raise ExternalError("AI 응답이 완료되지 않았습니다 — 다시 보내 주세요")
    if response.get("status") != "completed":
        raise ExternalError("AI 응답이 완료되지 않았습니다 — 다시 보내 주세요")
    output = response["output"]
    text: list[str] = []
    calls: list[dict] = []
    for item in output:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    text.append(part["text"])
                elif part.get("type") == "refusal":
                    text.append(part["refusal"])
        elif item.get("type") == "function_call":
            if item.get("status") not in (None, "completed"):
                raise ExternalError("AI 도구 호출이 완료되지 않았습니다 — 다시 보내 주세요")
            calls.append({"id": item["call_id"], "type": "function", "function": {
                "name": item["name"], "arguments": item["arguments"]}})
    if not text and not calls:
        raise ExternalError("AI 가 답변이나 도구 호출을 돌려주지 않았습니다")
    msg: Message = {"role": "assistant", "content": "".join(text), "_responses_output": output}
    if calls:
        msg["tool_calls"] = calls
    return msg


# ---------------------------------------------------------------- 부르기

def chat(messages: list[Message], tools: Optional[list[dict]] = None, *, slot: Slot, temperature: float = 0.2,
         max_tokens: Optional[int] = None) -> Message:
    body = _prepare(slot, messages, tools, temperature, max_tokens)
    responses, strict = _uses_responses(slot), _uses_openai_chat(slot)
    url = f"{slot.base_url}/{'responses' if responses else 'chat/completions'}"
    try:
        data = _request(url, slot.api_key, body, C.EXTERNAL_TIMEOUT)
    except ExternalError as e:
        if responses or strict or not _params_rejected(e):
            raise
        data = _request(url, slot.api_key, _as_completion_tokens(body, max_tokens), C.EXTERNAL_TIMEOUT)
    try:
        if responses:
            return _response_message(data)
        choice = data["choices"][0]
        return _completed_chat(_clean(choice["message"]), choice.get("finish_reason"), strict)
    except _ERRORS as e:
        raise _failure(e) from e


def models(base_url: str, api_key: str) -> list[str]:
    data = _request(f"{base_url}/models", api_key, None, C.EXTERNAL_TIMEOUT)
    try:
        return sorted(str(m["id"]).removeprefix("models/") for m in data["data"])
    except _ERRORS as e:
        raise _failure(e) from e


_PING = [{"type": "function", "function": {"name": "ping", "description": "연결 시험용. 반드시 이 도구를 호출한다.",
                                           "parameters": {"type": "object", "properties": {}}}}]


def probe(slot: Slot) -> dict:
    """연결 시험 {ok, tools, error} — 도구를 붙여 한 번 부르고, 도구를 못 받는 모델이면 도구 없이 한 번 더.
    보내는 것은 시험 문장 하나뿐이다(내 데이터는 싣지 않는다). 토큰 상한은 평소 대화와 같게 둔다 —
    짧게 자르면 생각하는 데 토큰을 쓰는 모델이 답하기 전에 끊겨 '안 된다'로 잘못 나온다."""
    ask = [{"role": "user", "content": "연결 시험입니다. ping 도구를 호출하세요."}]
    try:
        msg = chat(ask, _PING, slot=slot)
        return {"ok": True, "tools": bool(msg.get("tool_calls")), "error": None}
    except ExternalError as e:
        if e.status in (401, 403, 404, 429):             # 키 · 주소 · 한도 문제 — 도구를 빼고 다시 물어도 같다
            return {"ok": False, "tools": False, "error": str(e)}
    except LLMError:
        pass
    try:
        chat(ask, slot=slot)
        return {"ok": True, "tools": False, "error": None}
    except LLMError as e:
        return {"ok": False, "tools": False, "error": str(e)}
