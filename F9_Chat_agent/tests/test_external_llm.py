"""외부 AI 호출 계층 — 요청 모양 · 도구 호출 · 실패 (이 PC 안의 가짜 서버로만 시험한다. 바깥으로 나가지 않는다).

주소에 따라 요청 모양이 셋이다: api.openai.com 은 Responses, 학교 게이트웨이는 max_completion_tokens, 그 밖은 temperature · max_tokens.
"""
import json

import pytest

from chat import config as C
from chat import external_llm as L
from chat import llm
from chat.external import Slot

TOOLS = [{"type": "function", "function": {"name": "list_events", "description": "일정", "parameters": {
    "type": "object", "properties": {"from": {"type": "string"}}}}}]
ASK = [{"role": "user", "content": "내일 일정 뭐 있어?"}]
UNREADABLE = "응답을 읽지 못했습니다 — 주소가 맞는지 확인하고 다시 보내 주세요"


def _slot(fake, model="test-model"):
    return Slot(fake.url, "test-key", model)


def _msg(content=None, tool_calls=None, **more):
    return {"choices": [{"message": {"role": "assistant", "content": content, "tool_calls": tool_calls or []}, **more}]}


def _text(text, phase="final_answer"):
    return {"type": "message", "id": "msg_test", "role": "assistant", "status": "completed", "phase": phase,
            "content": [{"type": "output_text", "text": text, "annotations": []}]}


def _call(name="ping", call_id="call_test", arguments="{}"):
    return {"type": "function_call", "id": "fc_" + call_id, "call_id": call_id, "name": name, "arguments": arguments,
            "status": "completed"}


@pytest.fixture
def via(fake_llm, monkeypatch):
    """바깥 주소(이름으로 요청 모양이 갈린다)로 가는 요청을 가짜 서버로 돌린다 — via(주소) 로 Slot 을 받는다."""
    request = L._request

    def make(base):
        def local_only(url, key, body, timeout):
            assert url.startswith(base + "/") and key == "test-key"
            return request(fake_llm.url + url[len(base):], key, body, timeout)
        monkeypatch.setattr(L, "_request", local_only)
        return Slot(base, "test-key", "test-model")
    return make


# ---------------------------------------------------------------- chat/completions (그 밖의 OpenAI 호환 주소)

def test_not_ready_slot_does_not_call(fake_llm):
    with pytest.raises(L.ExternalError) as e:
        L.chat(ASK, slot=Slot(fake_llm.url, "", "m"))
    assert str(e.value) == C.MSG["ext_not_configured"] and fake_llm.requests == []
    assert issubclass(L.ExternalError, llm.LLMError)                # api._errors 가 502 로 바꾼다


def test_chat_request_and_text(fake_llm):
    fake_llm.reply = _msg("내일은 일정이 없습니다.")
    msg = L.chat(ASK, slot=_slot(fake_llm))
    assert msg == {"role": "assistant", "content": "내일은 일정이 없습니다."}      # 빈 tool_calls 는 뺀다
    req = fake_llm.requests[0]
    assert req["path"] == "/v1/chat/completions" and req["auth"] == "Bearer test-key"
    assert req["body"] == {"model": "test-model", "messages": ASK, "temperature": 0.2, "max_tokens": C.EXTERNAL_MAX_TOKENS}


def test_chat_tool_call_keeps_provider_extras(fake_llm):
    call = {"id": "c1", "type": "function", "function": {"name": "list_events", "arguments": '{"from": "2026-11-03"}'},
            "extra_content": {"google": {"thought_signature": "opaque"}}}
    fake_llm.reply = _msg(None, [call])
    msg = L.chat(ASK, TOOLS, slot=_slot(fake_llm))
    assert msg == {"role": "assistant", "content": "", "tool_calls": [call]}        # 붙어 온 값은 그대로 — 빠지면 다음 요청이 거절된다
    assert fake_llm.requests[0]["body"]["tools"] == TOOLS


def test_internal_marks_are_not_sent_on_chat_completions(fake_llm):
    fake_llm.reply = _msg("네")
    history = [*ASK, {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}], "_responses_output": [{"x": 1}]},
               {"role": "tool", "tool_call_id": "c1", "content": "{}"}]
    L.chat(history, slot=_slot(fake_llm))
    sent = fake_llm.requests[0]["body"]["messages"]
    assert sent[1] == {"role": "assistant", "content": "", "tool_calls": [{"id": "c1"}]} and sent[2] == history[2]


def test_content_parts_are_joined(fake_llm):
    fake_llm.reply = _msg([{"type": "text", "text": "내일은 "}, {"type": "text", "text": "비어 있어요."}])
    assert L.chat(ASK, slot=_slot(fake_llm))["content"] == "내일은 비어 있어요."


def test_cut_off_with_nothing_is_an_error_but_cut_off_text_is_kept(fake_llm):
    fake_llm.reply = _msg(None, finish_reason="length")              # 생각만 하다 끊긴 모델
    with pytest.raises(L.ExternalError) as e:
        L.chat(ASK, slot=_slot(fake_llm))
    assert "끊겼습니다" in str(e.value)
    fake_llm.reply = _msg("내일은 일정이 세 개", finish_reason="length")
    assert L.chat(ASK, slot=_slot(fake_llm))["content"] == "내일은 일정이 세 개"


def test_retries_once_when_the_model_rejects_max_tokens(fake_llm):
    rejected = (400, {"error": {"message": "Unsupported parameter: 'max_tokens' is not supported with this model. "
                                           "Use 'max_completion_tokens' instead."}})
    fake_llm.replies = [rejected, _msg("네")]
    assert L.chat(ASK, TOOLS, slot=_slot(fake_llm))["content"] == "네"
    first, second = (r["body"] for r in fake_llm.requests)
    assert "max_tokens" in first and "temperature" in first
    assert second == {"model": "test-model", "messages": ASK, "tools": TOOLS,
                      "max_completion_tokens": C.EXTERNAL_MAX_OUTPUT_TOKENS}
    fake_llm.requests.clear()
    fake_llm.replies = [rejected, rejected]                          # 다시 보내도 같으면 거기서 끝 (돌지 않는다)
    with pytest.raises(L.ExternalError):
        L.chat(ASK, slot=_slot(fake_llm))
    assert len(fake_llm.requests) == 2


def test_other_400s_are_not_retried(fake_llm):
    fake_llm.reply = (400, {"error": {"message": "Invalid schema for function 'list_events'"}})
    with pytest.raises(L.ExternalError) as e:
        L.chat(ASK, TOOLS, slot=_slot(fake_llm))
    assert str(e.value) == "서버 오류 (400) — Invalid schema for function 'list_events'" and len(fake_llm.requests) == 1


@pytest.mark.parametrize("reply, text", [
    (401, "키가 맞지 않습니다 (401)"),
    (403, "이 키로는 쓸 수 없습니다 (403)"),
    (404, "주소나 모델 이름이 맞지 않습니다 (404)"),
    (429, "사용 한도를 넘었습니다 (429) — 잠시 뒤 다시 해 보세요"),
    (500, "서버 오류 (500)"),
    ((503, [{"error": {"message": "over\n  loaded"}}]), "서버 오류 (503) — over loaded"),
    ((500, {"error": "plain text reason"}), "서버 오류 (500) — plain text reason"),
    ({"unexpected": True}, UNREADABLE),                              # 파이썬 오류 이름(KeyError …)은 보이지 않는다
    ({"choices": []}, UNREADABLE),
    ({"choices": [{"message": None}]}, UNREADABLE),
])
def test_failures_become_one_error_without_the_key(fake_llm, reply, text):
    fake_llm.reply = reply
    with pytest.raises(L.ExternalError) as e:
        L.chat(ASK, slot=_slot(fake_llm))
    assert str(e.value) == text and "test-key" not in str(e.value)
    assert e.value.status == (reply if isinstance(reply, int) else reply[0] if isinstance(reply, tuple) else None)


def test_unreachable_server(fake_llm):
    fake_llm.server.shutdown()
    fake_llm.server.server_close()
    with pytest.raises(L.ExternalError) as e:
        L.chat(ASK, slot=_slot(fake_llm))
    assert str(e.value) == "서버에 연결하지 못했습니다 — 주소와 네트워크를 확인해 주세요"
    fake_llm.server = type("Closed", (), {"shutdown": lambda self: None, "server_close": lambda self: None})()


def test_a_system_proxy_is_not_used_for_a_server_on_this_pc(fake_llm, monkeypatch):
    for k in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(k, "http://127.0.0.1:1")                  # 손으로 켠 프록시 — 여기에는 아무도 없다
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    fake_llm.reply = _msg("네")
    assert L.chat(ASK, slot=_slot(fake_llm))["content"] == "네"


def test_redirects_are_not_followed_so_the_key_stays_put(fake_llm):
    from conftest import FakeLLM
    other = FakeLLM()                                               # 키를 받으면 안 되는 '다른 곳'
    try:
        other.reply = _msg("가로챈 답")
        fake_llm.reply = ("redirect", other.url + "/chat/completions")
        with pytest.raises(L.ExternalError) as e:
            L.chat(ASK, slot=_slot(fake_llm))
        assert str(e.value) == "주소가 다른 곳으로 넘깁니다 (302) — 주소를 다시 확인해 주세요"
        assert other.requests == [] and len(fake_llm.requests) == 1
        with pytest.raises(L.ExternalError):
            L.models(fake_llm.url, "test-key")
        assert other.requests == []
    finally:
        other.server.shutdown()
        other.server.server_close()


# ---------------------------------------------------------------- 모델 목록

def test_models_sorted_without_prefix(fake_llm):
    fake_llm.reply = {"data": [{"id": "models/gemini-b"}, {"id": "alpha"}, {"id": "models/gemini-a"}]}
    assert L.models(fake_llm.url, "test-key") == ["alpha", "gemini-a", "gemini-b"]
    assert fake_llm.requests[0] == {"path": "/v1/models", "auth": "Bearer test-key", "body": None}
    fake_llm.reply = {"models": []}
    with pytest.raises(L.ExternalError):
        L.models(fake_llm.url, "test-key")


# ---------------------------------------------------------------- 연결 시험

def test_probe_with_tools(fake_llm):
    fake_llm.reply = _msg(None, [{"id": "c1", "type": "function", "function": {"name": "ping", "arguments": "{}"}}])
    assert L.probe(_slot(fake_llm)) == {"ok": True, "tools": True, "error": None}
    body = fake_llm.requests[0]["body"]
    assert body["tools"][0]["function"]["name"] == "ping" and body["max_tokens"] == C.EXTERNAL_MAX_TOKENS
    assert json.dumps(body, ensure_ascii=False).count("연결 시험") == 2          # 시험 문장과 도구 설명뿐


def test_probe_model_that_answers_in_text(fake_llm):
    fake_llm.reply = _msg("ping!")
    assert L.probe(_slot(fake_llm)) == {"ok": True, "tools": False, "error": None} and len(fake_llm.requests) == 1


def test_probe_falls_back_when_tools_are_refused(fake_llm):
    fake_llm.replies = [(400, {"error": {"message": "tools are not supported"}}), _msg("안녕하세요")]
    assert L.probe(_slot(fake_llm)) == {"ok": True, "tools": False, "error": None}
    assert "tools" in fake_llm.requests[0]["body"] and "tools" not in fake_llm.requests[1]["body"]


def test_probe_stops_at_once_on_a_bad_key(fake_llm):
    fake_llm.reply = 401
    assert L.probe(_slot(fake_llm)) == {"ok": False, "tools": False, "error": "키가 맞지 않습니다 (401)"}
    assert len(fake_llm.requests) == 1                               # 도구를 빼고 다시 묻지 않는다


def test_probe_reports_the_last_failure(fake_llm):
    fake_llm.reply = 500
    assert L.probe(_slot(fake_llm)) == {"ok": False, "tools": False, "error": "서버 오류 (500)"}
    assert len(fake_llm.requests) == 2


# ---------------------------------------------------------------- OpenAI Responses (api.openai.com)

def test_only_the_real_openai_host_uses_responses():
    assert L._uses_responses(Slot("https://api.openai.com/v1", "k", "m"))
    for base in ("https://generativelanguage.googleapis.com/v1beta/openai", "http://localhost:11434/v1",
                 "https://gateway.example.test/v1", "https://api.openai.com.example.test/v1", "https://openrouter.ai/api/v1"):
        slot = Slot(base, "k", "m")
        assert not L._uses_responses(slot) and not L._uses_openai_chat(slot)
        body = L._prepare(slot, ASK, None, 0.2, 100)
        assert body["max_tokens"] == 100 and body["temperature"] == 0.2 and "input" not in body
        assert L._prepare(slot, ASK, None, 0.2, None)["max_tokens"] == C.EXTERNAL_MAX_TOKENS


@pytest.mark.parametrize("model", ["gpt-6.1-terra", "gpt-4.1-mini", "o3-mini", "future-model-test"])
def test_responses_request_has_no_model_specific_options(via, fake_llm, model):
    slot = via("https://api.openai.com/v1")._replace(model=model)
    fake_llm.reply = {"status": "completed", "output": [_call()]}
    assert L.probe(slot) == {"ok": True, "tools": True, "error": None}
    req = fake_llm.requests[0]
    assert req["path"] == "/v1/responses" and req["auth"] == "Bearer test-key"
    body = req["body"]
    assert body["model"] == model and body["max_output_tokens"] == C.EXTERNAL_MAX_OUTPUT_TOKENS
    assert body["store"] is False and body["include"] == ["reasoning.encrypted_content"]      # OpenAI 쪽에 대화를 남기지 않는다
    assert not ({"max_tokens", "max_completion_tokens", "temperature", "reasoning", "messages", "stream"} & body.keys())
    assert body["tools"][0]["name"] == "ping" and body["tools"][0]["strict"] is False and "function" not in body["tools"][0]


def test_responses_tool_round_trip_sends_state_back_unchanged(via, fake_llm):
    slot = via("https://api.openai.com/v1")
    output = [{"type": "reasoning", "id": "rs_test", "summary": [], "encrypted_content": "opaque-test-state"},
              _text("확인하겠습니다.", "commentary"),
              _call("list_events", "call_first", '{"from":"2026-11-03"}'),
              _call("list_events", "call_second", '{"from":"2026-11-04"}')]
    fake_llm.replies = [{"status": "completed", "output": output},
                        {"status": "completed", "output": [_text("내일은 일정이 없습니다.")]}]
    first = L.chat([{"role": "system", "content": "규칙"}, *ASK], TOOLS, slot=slot)
    assert first["content"] == "확인하겠습니다." and [c["id"] for c in first["tool_calls"]] == ["call_first", "call_second"]
    assert first["tool_calls"][0]["function"] == {"name": "list_events", "arguments": '{"from":"2026-11-03"}'}
    msgs = [{"role": "system", "content": "규칙"}, *ASK, first,
            {"role": "tool", "tool_call_id": "call_first", "content": '{"count": 0}'},
            {"role": "tool", "tool_call_id": "call_second", "content": '{"count": 1}'}]
    second = L.chat(msgs, TOOLS, slot=slot)
    assert second["content"] == "내일은 일정이 없습니다." and "tool_calls" not in second
    sent = fake_llm.requests[1]["body"]["input"]
    assert sent[:2] == [{"role": "system", "content": "규칙"}, {"role": "user", "content": "내일 일정 뭐 있어?"}]
    assert sent[2:6] == output                                       # 추론 상태 · 호출 id 를 그대로 되돌려 보낸다
    assert sent[6:] == [{"type": "function_call_output", "call_id": "call_first", "output": '{"count": 0}'},
                        {"type": "function_call_output", "call_id": "call_second", "output": '{"count": 1}'}]


def test_responses_history_without_saved_output_is_rebuilt(via, fake_llm):
    slot = via("https://api.openai.com/v1")
    fake_llm.reply = {"status": "completed", "output": [_text("네")]}
    call = {"id": "c9", "type": "function", "function": {"name": "list_events", "arguments": "{}"}}
    L.chat([*ASK, {"role": "assistant", "content": "", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "c9", "content": "{}"}], slot=slot)
    assert fake_llm.requests[0]["body"]["input"] == [
        {"role": "user", "content": "내일 일정 뭐 있어?"},
        {"type": "function_call", "call_id": "c9", "name": "list_events", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c9", "output": "{}"}]
    assert "tools" not in fake_llm.requests[0]["body"]


@pytest.mark.parametrize("reply, word", [
    ({"status": "failed", "error": {"message": "provider failure"}}, "provider failure"),
    ({"status": "completed", "error": {"message": "late failure"}, "output": []}, "late failure"),
    ({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "output": []}, "끊겼습니다"),
    ({"status": "incomplete", "output": []}, "완료되지 않았습니다"),
    ({"status": "in_progress", "output": []}, "완료되지 않았습니다"),
    ({"status": "completed", "output": []}, "돌려주지 않았습니다"),
    ({"status": "completed", "output": [dict(_call(), status="in_progress")]}, "도구 호출이 완료되지"),
    ({"status": "completed"}, "응답을 읽지 못했습니다"),
])
def test_responses_failures_do_not_become_empty_success(via, fake_llm, reply, word):
    slot = via("https://api.openai.com/v1")
    fake_llm.reply = reply
    with pytest.raises(L.ExternalError) as e:
        L.chat(ASK, TOOLS, slot=slot)
    assert word in str(e.value)


def test_responses_refusal_text_is_the_answer(via, fake_llm):
    slot = via("https://api.openai.com/v1")
    fake_llm.reply = {"status": "completed", "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "도와드릴 수 없어요."}]}]}
    assert L.chat(ASK, slot=slot)["content"] == "도와드릴 수 없어요."


# ---------------------------------------------------------------- 학교 게이트웨이 (Chat Completions + max_completion_tokens)

GATEWAY = "https://hello.timelyai.io/api/v2/chat/direct/openai"


def test_school_gateway_request_shape(via, fake_llm):
    slot = via(GATEWAY)
    assert L._uses_openai_chat(slot) and not L._uses_responses(slot)
    assert not L._uses_openai_chat(Slot("http://hello.timelyai.io/api/v2/chat/direct/openai", "k", "m"))
    assert not L._uses_openai_chat(Slot("https://hello.timelyai.io/api/v2/chat/other", "k", "m"))
    fake_llm.reply = _msg("네", finish_reason="stop")
    assert L.chat(ASK, TOOLS, slot=slot)["content"] == "네"
    req = fake_llm.requests[0]
    assert req["path"] == "/v1/chat/completions"
    assert req["body"] == {"model": "test-model", "messages": ASK, "max_completion_tokens": C.EXTERNAL_MAX_OUTPUT_TOKENS,
                           "tools": TOOLS}                           # temperature 를 보내지 않는다


@pytest.mark.parametrize("reply, word", [
    (_msg("반쯤 쓴 답", finish_reason="length"), "끊겼습니다"),
    (_msg(None, finish_reason="stop"), "완료되지 않았습니다"),
    (_msg("필터", finish_reason="content_filter"), "완료되지 않았습니다"),
])
def test_school_gateway_checks_how_the_answer_ended(via, fake_llm, reply, word):
    slot = via(GATEWAY)
    fake_llm.reply = reply
    with pytest.raises(L.ExternalError) as e:
        L.chat(ASK, slot=slot)
    assert word in str(e.value)


def test_school_gateway_does_not_retry_with_other_params(via, fake_llm):
    slot = via(GATEWAY)
    fake_llm.reply = (400, {"error": {"message": "max_tokens is not supported"}})
    with pytest.raises(L.ExternalError):
        L.chat(ASK, slot=slot)
    assert len(fake_llm.requests) == 1
