"""외부 AI 연결 — 동의 · 키 금고 · 연결 저장 · 엔진 고르기 · API (요구사항 F9 D6 · R45~R47).

순서는 동의 → 연결 저장 → 엔진 고르기다. 동의 없이는 키를 저장하지도, 바깥 주소로 묻지도 않는다.
키는 메모리 금고(conftest.vault)에 둔다 — 마지막 테스트 하나만 진짜 OS 금고(DPAPI)를 임시 폴더에서 돌려 본다.
"""
import json
import sys

import pytest

from chat import config as C
from chat import external as X
from conftest import EXT_KEY, EXT_URL, NOW, client


def _file():
    return json.loads((C.DATA_DIR / "external.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 처음 상태

def test_nothing_is_on_by_default():
    v = X.view()
    assert v["consented"] is False and v["configured"] is False and v["hasKey"] is False and v["engine"] == "local"
    assert v["baseUrl"] == "" and v["model"] == "" and v["keyHint"] == "" and v["consentedAt"] is None
    assert [p["key"] for p in v["providers"]] == ["openai", "gemini", "upstage", "groq", "openrouter", "custom"]
    assert X.summary() == {"consented": False, "configured": False, "ready": False, "model": "", "provider": "", "local": False}
    assert X.usable() is False and X.engine() == "local" and X.slot().ready is False
    assert not (C.DATA_DIR / "external.json").exists()          # 보기만 해서는 파일이 생기지 않는다


def test_providers_are_https_and_have_no_model_names():
    for p in X.PROVIDERS:
        assert set(p) == {"key", "label", "baseUrl"}                # 모델 이름은 코드에 두지 않는다
        assert p["baseUrl"] == "" if p["key"] == "custom" else p["baseUrl"].startswith("https://")
        if p["baseUrl"]:
            assert X.check_url(p["baseUrl"]) == p["baseUrl"]


# ---------------------------------------------------------------- 동의 (R45)

def test_consent_comes_first(vault):
    with pytest.raises(X.NotAllowed) as e:
        X.save("custom", EXT_URL, "m", EXT_KEY)
    assert str(e.value) == C.MSG["ext_no_consent"]
    assert vault.value is None and not (C.DATA_DIR / "external.json").exists()      # 키도 설정도 남지 않는다
    with pytest.raises(X.NotAllowed):
        X.models_target(EXT_URL, EXT_KEY)
    with pytest.raises(X.NotAllowed):
        X.set_engine("external")


def test_agree_records_when_and_version():
    v = X.agree(NOW)
    assert v["consented"] is True and v["consentedAt"] == "2026-11-02T10:00:00"
    assert _file()["consent"] == {"at": "2026-11-02T10:00:00", "version": C.EXTERNAL_CONSENT_VERSION}
    X.agree(NOW.replace(hour=15))                                    # 다시 눌러도 처음 동의한 때를 지킨다
    assert X.consented_at() == "2026-11-02T10:00:00"
    assert X.usable() is False                                       # 동의만으로는 쓸 수 없다 — 연결이 있어야 한다


def test_an_older_consent_text_does_not_count(monkeypatch):
    X.agree(NOW)
    monkeypatch.setattr(C, "EXTERNAL_CONSENT_VERSION", C.EXTERNAL_CONSENT_VERSION + 1)
    assert X.consented() is False and X.consented_at() is None      # 동의 문구가 바뀌면 다시 묻는다


# ---------------------------------------------------------------- 연결 저장 (R46)

def test_save_puts_the_key_in_the_vault_only(vault):
    X.agree(NOW)
    v = X.save("openrouter", EXT_URL + "/", "  ext-model ", f"  {EXT_KEY}\n")
    assert vault.value == EXT_KEY
    assert v["configured"] is True and v["hasKey"] is True and v["keyHint"] == "…1234" and v["local"] is False
    assert v["provider"] == "openrouter" and v["baseUrl"] == EXT_URL and v["model"] == "ext-model"
    raw = (C.DATA_DIR / "external.json").read_text(encoding="utf-8")
    assert EXT_KEY not in raw and "apiKey" not in raw               # 설정 파일에는 키가 없다
    assert EXT_KEY not in json.dumps(v) and EXT_KEY not in json.dumps(X.summary())
    assert X.slot() == X.Slot(EXT_URL, EXT_KEY, "ext-model") and X.usable() is True
    # 제공자는 OpenRouter 를 골랐지만 주소는 다른 곳이다 — 이름표는 실제로 가는 곳(호스트)을 따른다
    assert X.summary() == {"consented": True, "configured": True, "ready": True, "model": "ext-model",
                           "provider": "ai.example.test", "local": False}


def test_the_name_shown_is_where_it_really_goes(vault):
    """화면의 '어디로 전송되는지' — 제공자의 주소 그대로일 때만 제공자 이름, 아니면 주소의 호스트."""
    X.agree(NOW)
    assert X.target_name() == ""                                    # 연결 전
    openrouter = next(p for p in X.PROVIDERS if p["key"] == "openrouter")
    X.save("openrouter", openrouter["baseUrl"] + "/", "m", EXT_KEY)
    assert X.target_name() == X.summary()["provider"] == "OpenRouter"
    X.save("openrouter", "https://proxy.example.test/api/v1", "m", EXT_KEY)   # 제공자는 그대로 두고 주소만 고쳐 적었다
    assert X.target_name() == "proxy.example.test"
    X.save("custom", "http://127.0.0.1:11434/v1", "m")
    assert X.target_name() == "127.0.0.1:11434" and X.summary()["local"] is True


def test_a_short_key_shows_no_hint(vault):
    X.agree(NOW)
    assert X.save("custom", EXT_URL, "m", "abc")["keyHint"] == ""   # 짧은 키는 끝 4글자가 곧 키의 대부분이다


def test_model_can_change_without_retyping_the_key(connected, vault):
    v = X.save("custom", EXT_URL, "other-model")
    assert v["model"] == "other-model" and vault.value == EXT_KEY


def test_changing_the_address_needs_its_own_key(connected, vault):
    with pytest.raises(X.Invalid) as e:
        X.save("custom", "https://other.example.test/v1", "m")
    assert "주소를 바꾸면" in str(e.value)
    assert vault.value == EXT_KEY and X.slot().base_url == EXT_URL  # 실패한 저장은 아무것도 바꾸지 않는다
    X.save("custom", "https://other.example.test/v1", "m", "other-key-99999999")
    assert vault.value == "other-key-99999999" and X.slot().base_url == "https://other.example.test/v1"


@pytest.mark.parametrize("url, model, key, word", [
    ("", "m", EXT_KEY, "https://"),
    ("ftp://ai.example.test/v1", "m", EXT_KEY, "https://"),
    ("http://ai.example.test/v1", "m", EXT_KEY, "https 여야"),            # 암호화 없이 키가 나가는 주소
    ("https://user:pw@ai.example.test/v1", "m", EXT_KEY, "계정이나 비밀번호"),
    ("https://ai.example.test/v1?key=abc", "m", EXT_KEY, "? 나 #"),
    ("https://ai.example.test/" + "a" * 600, "m", EXT_KEY, "너무 깁니다"),
    (EXT_URL, "", EXT_KEY, "모델 이름"),
    (EXT_URL, "m" * 201, EXT_KEY, "모델 이름이 너무"),
    (EXT_URL, "m", "abc def", "공백"),
    (EXT_URL, "m", "키값", "쓸 수 없는 글자"),
    (EXT_URL, "m", "k" * 1001, "키가 너무"),
])
def test_bad_values_change_nothing(connected, vault, url, model, key, word):
    before = (C.DATA_DIR / "external.json").read_text(encoding="utf-8")
    with pytest.raises(X.Invalid) as e:
        X.save("custom", url, model, key)
    assert word in str(e.value)
    assert EXT_KEY not in str(e.value) and (not key or len(key) < 4 or key not in str(e.value))
    assert vault.value == EXT_KEY and (C.DATA_DIR / "external.json").read_text(encoding="utf-8") == before


def test_an_outside_address_needs_a_key(vault):
    X.agree(NOW)
    with pytest.raises(X.Invalid) as e:
        X.save("custom", EXT_URL, "m", "")
    assert str(e.value) == "API 키를 넣어 주세요" and X.slot().ready is False and "baseUrl" not in _file()


def test_my_own_pc_needs_no_key_and_drops_the_old_one(connected, vault):
    v = X.save("custom", "http://localhost:11434/v1", "local-model")
    assert vault.value is None                                       # 예전 주소의 키는 지운다 — 다른 곳으로 보내지 않는다
    assert v["configured"] is True and v["hasKey"] is False and v["local"] is True
    assert X.slot() == X.Slot("http://localhost:11434/v1", "local", "local-model")
    assert X.is_local("http://127.0.0.1:8080/v1") and X.is_local("http://[::1]:8080/v1") and not X.is_local(EXT_URL)
    assert not X.is_local("https://localhost.example.test/v1")


def test_no_vault_no_key(vault):
    X.agree(NOW)
    vault.available = False
    with pytest.raises(X.Invalid) as e:
        X.save("custom", EXT_URL, "m", EXT_KEY)
    assert str(e.value) == C.MSG["ext_no_vault"] and vault.value is None and X.slot().ready is False
    assert X.view()["vault"] is False


def test_a_locked_vault_fails_without_leaking_the_key(vault):
    X.agree(NOW)
    vault.fail = True
    with pytest.raises(X.Invalid) as e:
        X.save("custom", EXT_URL, "m", EXT_KEY)
    assert "저장하지 못했습니다" in str(e.value) and EXT_KEY not in str(e.value)
    assert X.slot().ready is False and "baseUrl" not in _file()     # 키를 못 넣었으면 연결도 저장하지 않는다


def test_a_new_key_is_never_paired_with_the_old_address(connected, vault, monkeypatch):
    """키를 넣은 뒤 설정을 쓰지 못하면(디스크가 가득 참) — 새 키가 예전 주소로 가지 않는다."""
    write, left = X._write, [1]

    def full(data):
        if not left:
            raise OSError("no space left on device")
        left.pop()
        write(data)
    monkeypatch.setattr(X, "_write", full)
    with pytest.raises(X.Invalid) as e:
        X.save("custom", "https://other.example.test/v1", "m", "other-key-99999999")
    assert "저장하지 못했습니다" in str(e.value)
    assert not (X.slot().base_url == EXT_URL and vault.value == "other-key-99999999")
    assert X.slot().ready is False and X.consented() is True


def test_a_locked_vault_keeps_the_connection_that_worked(connected, vault):
    vault.fail = True
    with pytest.raises(X.Invalid):
        X.save("custom", "https://other.example.test/v1", "m", "other-key-99999999")
    assert X.slot() == X.Slot(EXT_URL, EXT_KEY, "ext-model")


def test_an_unreadable_key_counts_as_no_key(connected, monkeypatch):
    def boom():
        raise OSError("made by another account")
    monkeypatch.setattr(X, "_key_get", boom)
    assert X.slot().ready is False and X.usable() is False and X.view()["hasKey"] is False and X.engine() == "local"


def test_unknown_provider_becomes_custom(vault):
    X.agree(NOW)
    assert X.save("nope", EXT_URL, "m", EXT_KEY)["provider"] == "custom"
    assert X.summary()["provider"] == "ai.example.test"           # 직접 입력은 주소의 호스트로 부른다


# ---------------------------------------------------------------- 엔진 (R47)

def test_engine_needs_consent_and_connection(vault):
    with pytest.raises(X.Invalid):
        X.set_engine("gpt")
    X.agree(NOW)
    with pytest.raises(X.NotAllowed) as e:
        X.set_engine("external")
    assert str(e.value) == C.MSG["ext_not_configured"]
    X.save("custom", EXT_URL, "m", EXT_KEY)
    assert X.engine() == "local"                                    # 연결했다고 저절로 바뀌지 않는다 — 사용자가 고른다
    assert X.set_engine("external") == "external" and X.view()["engine"] == "external"
    assert X.set_engine("local") == "local" and vault.value == EXT_KEY        # 이 PC 로 돌려도 연결은 남는다


def test_engine_falls_back_to_local_when_the_key_is_gone(connected, vault):
    X.set_engine("external")
    vault.value = None
    assert X.engine() == "local" and X.usable() is False


# ---------------------------------------------------------------- 지우기 = 동의 철회

def test_clear_removes_key_settings_consent_and_engine(connected, vault):
    X.set_engine("external")
    v = X.clear()
    assert vault.value is None and not (C.DATA_DIR / "external.json").exists()
    assert v["consented"] is False and v["configured"] is False and v["engine"] == "local" and v["baseUrl"] == ""
    assert X.clear()["consented"] is False                           # 두 번 눌러도 된다


# ---------------------------------------------------------------- 모델 목록을 물을 곳

def test_the_stored_key_only_goes_to_the_stored_address(connected):
    assert X.models_target(None, None) == (EXT_URL, EXT_KEY)
    assert X.models_target(EXT_URL + "/", "") == (EXT_URL, EXT_KEY)
    with pytest.raises(X.Invalid):
        X.models_target("https://other.example.test/v1", None)       # 다른 주소에는 저장된 키를 쓰지 않는다
    assert X.models_target("https://other.example.test/v1", "new-key-123") == ("https://other.example.test/v1", "new-key-123")
    assert X.models_target("http://localhost:11434/v1", None) == ("http://localhost:11434/v1", "local")
    with pytest.raises(X.Invalid):
        X.models_target("http://other.example.test/v1", "new-key-123")           # http 바깥 주소


# ---------------------------------------------------------------- API

def test_api_flow_never_returns_the_key(world, vault):
    c = client(world.deps())
    assert c.get("/api/chat/external").json()["consented"] is False
    body = {"provider": "custom", "baseUrl": EXT_URL, "model": "ext-model", "apiKey": EXT_KEY}
    r = c.put("/api/chat/external", json=body)
    assert r.status_code == 409 and r.json()["detail"] == C.MSG["ext_no_consent"] and vault.value is None
    assert c.put("/api/chat/external/consent", json={"agree": False}).status_code == 422
    assert c.put("/api/chat/external/consent", json={}).status_code == 422
    r = c.put("/api/chat/external/consent", json={"agree": True})
    assert r.status_code == 200 and r.json()["consented"] is True and r.json()["consentedAt"] == "2026-11-02T10:00:00"
    r = c.put("/api/chat/external", json={**body, "baseUrl": "http://ai.example.test/v1"})
    assert r.status_code == 422 and "https 여야" in r.json()["detail"]
    assert c.put("/api/chat/external", json={**body, "apiKey": 1234}).status_code == 422
    r = c.put("/api/chat/external", json=body)
    assert r.status_code == 200 and r.json()["configured"] is True and r.json()["keyHint"] == "…1234"
    for path in ("/api/chat/external", "/api/chat/status"):
        assert EXT_KEY not in c.get(path).text
    assert EXT_KEY not in r.text
    st = c.get("/api/chat/status").json()
    assert st["engine"] == "local" and st["external"] == {"consented": True, "configured": True, "ready": True,
                                                          "model": "ext-model", "provider": "ai.example.test",
                                                          "local": False}


def test_api_engine_switch(world, connected):
    c = client(world.deps())
    assert c.put("/api/chat/engine", json={"engine": "gpt"}).status_code == 422
    assert c.put("/api/chat/engine", json={}).status_code == 422
    r = c.put("/api/chat/engine", json={"engine": "external"})
    assert r.status_code == 200 and r.json()["engine"] == "external" and r.json()["external"]["ready"] is True
    assert c.get("/api/chat/status").json()["engine"] == "external"
    assert c.put("/api/chat/engine", json={"engine": "local"}).json()["engine"] == "local"


def test_api_engine_switch_refused_before_setup(world):
    c = client(world.deps())
    r = c.put("/api/chat/engine", json={"engine": "external"})
    assert r.status_code == 409 and r.json()["detail"] == C.MSG["ext_no_consent"]
    c.put("/api/chat/external/consent", json={"agree": True})
    r = c.put("/api/chat/engine", json={"engine": "external"})
    assert r.status_code == 409 and r.json()["detail"] == C.MSG["ext_not_configured"]


def test_api_delete_withdraws_everything(world, connected, vault):
    c = client(world.deps())
    c.put("/api/chat/engine", json={"engine": "external"})
    r = c.delete("/api/chat/external")
    assert r.status_code == 200 and r.json()["consented"] is False and r.json()["configured"] is False
    assert vault.value is None and c.get("/api/chat/status").json()["engine"] == "local"


def test_api_models_and_test_use_the_saved_connection(world, fake_llm, vault):
    c = client(world.deps())
    assert c.post("/api/chat/external/models", json={"baseUrl": fake_llm.url}).status_code == 409      # 동의 전에는 묻지 않는다
    assert c.post("/api/chat/external/test").status_code == 409
    assert fake_llm.requests == []
    c.put("/api/chat/external/consent", json={"agree": True})
    assert c.post("/api/chat/external/test").json() == {"ok": False, "tools": False, "error": "먼저 주소 · 모델 · 키를 저장해 주세요"}
    fake_llm.reply = {"data": [{"id": "models/zeta"}, {"id": "alpha"}]}
    r = c.post("/api/chat/external/models", json={"baseUrl": fake_llm.url, "apiKey": "typed-key-1"})
    assert r.status_code == 200 and r.json() == {"models": ["alpha", "zeta"]}
    assert fake_llm.requests[-1] == {"path": "/v1/models", "auth": "Bearer typed-key-1", "body": None}
    assert vault.value is None                                       # 목록을 묻는 것만으로는 키를 저장하지 않는다
    c.put("/api/chat/external", json={"provider": "custom", "baseUrl": fake_llm.url, "model": "alpha", "apiKey": "saved-key-1"})
    assert c.post("/api/chat/external/models", json={}).json() == {"models": ["alpha", "zeta"]}
    assert fake_llm.requests[-1]["auth"] == "Bearer saved-key-1"
    ping = {"id": "c1", "type": "function", "function": {"name": "ping", "arguments": "{}"}}
    fake_llm.reply = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [ping]}}]}
    assert c.post("/api/chat/external/test").json() == {"ok": True, "tools": True, "error": None}
    sent = fake_llm.requests[-1]
    assert sent["path"] == "/v1/chat/completions" and sent["auth"] == "Bearer saved-key-1"
    assert sent["body"]["messages"] == [{"role": "user", "content": "연결 시험입니다. ping 도구를 호출하세요."}]     # 내 데이터는 싣지 않는다
    fake_llm.reply = 401
    r = c.post("/api/chat/external/models", json={})
    assert r.status_code == 502 and r.json()["detail"] == "키가 맞지 않습니다 (401)"
    assert c.post("/api/chat/external/test").json() == {"ok": False, "tools": False, "error": "키가 맞지 않습니다 (401)"}


def test_api_status_survives_a_broken_settings_file(world, monkeypatch):
    def boom():
        raise RuntimeError("broken")
    monkeypatch.setattr(X, "summary", boom)
    st = client(world.deps()).get("/api/chat/status").json()
    assert st["available"] is True and st["engine"] == "local" and st["external"]["ready"] is False


# ---------------------------------------------------------------- 진짜 OS 금고 (Windows DPAPI) — 임시 폴더에서만

@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI 는 Windows 에만 있다")
def test_real_windows_vault_round_trip(monkeypatch):
    monkeypatch.undo()                                               # 메모리 금고를 떼고 진짜 함수로 (파일은 임시 data/ 에 생긴다)
    assert X.vault_available() is True
    X.agree(NOW)
    X.save("custom", EXT_URL, "ext-model", EXT_KEY)
    blob = (C.DATA_DIR / "external-key.bin").read_bytes()
    assert EXT_KEY.encode() not in blob and len(blob) > len(EXT_KEY)   # 파일에는 암호화된 덩어리만 있다
    assert X.slot() == X.Slot(EXT_URL, EXT_KEY, "ext-model")          # 이 Windows 계정으로는 풀린다
    X.clear()
    assert not (C.DATA_DIR / "external-key.bin").exists() and X.slot().ready is False
