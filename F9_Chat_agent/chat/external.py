"""외부 AI 연결 — 사용자가 동의하고 자기 API 키를 넣었을 때만 쓰는 두 번째 대화 엔진의 설정 (요구사항 F9 D6 · R45~R47 · 전역 G6).

    data/external.json    제공자 · 주소 · 모델 · 동의한 때 · 고른 엔진 (비밀 아님)
    OS 금고               API 키 — 파일·로그·API 응답 어디에도 평문으로 남기지 않는다(응답에는 끝 4글자만)
                          Windows: DPAPI 로 암호화한 data/external-key.bin (이 Windows 계정으로만 풀린다) · 맥: 로그인 키체인

순서는 **동의 → 연결 저장 → 엔진 고르기**다. 동의 없이는 키를 저장하지도, 바깥 주소로 요청을 보내지도 않는다.
OpenAI 호환 chat/completions 를 주는 곳이면 어디든 된다(OpenAI 는 Responses — external_llm). 모델 이름은 코드에 두지 않는다 —
연결한 곳의 /models 목록에서 고르거나 직접 적는다(modelHint 는 입력 칸의 예시일 뿐).
주소를 바꾸면 저장된 키를 쓰지 않는다 — 예전 키를 새 주소로 보내지 않기 위해서다(키를 같이 넣어야 저장된다).
.env 의 LLM_* 는 이 엔진과 상관없다 — 그것은 내장 모델 대신 AI팀 서버로 시험하는 개발용 길이다(config.llm_mode).

구조는 Fiveguys 판(campus/CA2_Assistant_agent/assistant/settings.py)에서 옮겼다 — 달라진 것: 동의·엔진을 여기서 같이 다루고,
.env 로 대신 채우지 않으며, 저장이 실패하면 아무것도 바꾸지 않는다.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional
from urllib.parse import urlsplit

from . import config as C
from .loopback import is_local

# 키 금고의 이름 — 바꾸면 이미 저장된 키를 못 찾는다. C3 로그인 금고와 겹치지 않는 F9 만의 이름이다.
KEY_SERVICE = "kr.univus.desktop.f9"                     # 맥 키체인 항목 (서비스)
KEY_ACCOUNT = "external-llm-api-key"                     # 맥 키체인 항목 (계정)
_KEY_ENTROPY = b"univus-f9/external-llm-api-key/v1"      # Windows DPAPI 의 덧붙임 값
_KEY_DESCRIPTION = "univus-f9"

# 주소는 2026-12-26 기준. 모델 이름은 두지 않는다 — /models 에서 고르거나 직접 적는다.
PROVIDERS = [
    {"key": "openai", "label": "OpenAI", "baseUrl": "https://api.openai.com/v1"},
    {"key": "gemini", "label": "Google AI Studio (Gemini)", "baseUrl": "https://generativelanguage.googleapis.com/v1beta/openai"},
    {"key": "upstage", "label": "Upstage Solar", "baseUrl": "https://api.upstage.ai/v1"},
    {"key": "groq", "label": "Groq", "baseUrl": "https://api.groq.com/openai/v1"},
    {"key": "openrouter", "label": "OpenRouter", "baseUrl": "https://openrouter.ai/api/v1"},
    {"key": "custom", "label": "직접 입력 (OpenAI 호환 주소)", "baseUrl": ""},
]
_PROVIDER_KEYS = {p["key"] for p in PROVIDERS}


class Invalid(ValueError):
    """값이 틀렸다 — 사용자에게 보일 문장 (422)."""


class NotAllowed(RuntimeError):
    """아직 할 수 없다 — 동의 전 · 연결 전 (409)."""


class Slot(NamedTuple):
    base_url: str
    api_key: str
    model: str

    @property
    def ready(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)


# ---------------------------------------------------------------- 파일 (비밀 아님)

def _file() -> Path:
    return C.DATA_DIR / "external.json"


def _load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    C.ensure_dirs()
    tmp = _file().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _file())                             # 쓰다 끊겨도 반쪽 파일이 남지 않게


# ---------------------------------------------------------------- 키 금고 (테스트는 아래 넷을 바꿔 끼운다)

def _key_file() -> Path:
    return C.DATA_DIR / "external-key.bin"


def vault_available() -> bool:
    """이 OS 에 키를 맡길 금고가 있는가 — Windows(DPAPI) · 맥(키체인)."""
    try:
        from osenv import IS_MAC, IS_WINDOWS             # type: ignore[import-not-found]
    except Exception:                                    # noqa: BLE001 — C0 폴더를 못 찾으면 금고도 없다
        return False
    return bool(IS_WINDOWS or IS_MAC)


def _key_get() -> Optional[str]:
    from osenv import IS_MAC, IS_WINDOWS                 # type: ignore[import-not-found]
    from osenv import creds                              # type: ignore[import-not-found]
    if IS_WINDOWS:
        if not _key_file().exists():
            return None
        return creds.dpapi_unprotect(_key_file().read_bytes(), _KEY_ENTROPY).decode("utf-8")
    if IS_MAC:
        return creds.keychain_get(KEY_SERVICE, KEY_ACCOUNT)
    return None


def _key_set(value: str) -> None:
    from osenv import IS_MAC, IS_WINDOWS                 # type: ignore[import-not-found]
    from osenv import creds                              # type: ignore[import-not-found]
    if IS_WINDOWS:
        C.ensure_dirs()
        tmp = _key_file().with_suffix(".tmp")
        tmp.write_bytes(creds.dpapi_protect(value.encode("utf-8"), _KEY_ENTROPY, _KEY_DESCRIPTION))
        os.replace(tmp, _key_file())
    elif IS_MAC:
        creds.keychain_set(KEY_SERVICE, KEY_ACCOUNT, value)
    else:
        raise Invalid(C.MSG["ext_no_vault"])


def _key_delete() -> None:
    from osenv import IS_MAC, IS_WINDOWS                 # type: ignore[import-not-found]
    from osenv import creds                              # type: ignore[import-not-found]
    if IS_WINDOWS:
        _key_file().unlink(missing_ok=True)
    elif IS_MAC:
        creds.keychain_delete(KEY_SERVICE, KEY_ACCOUNT)


def _stored_key() -> str:
    try:
        return _key_get() or ""
    except Exception:                                    # noqa: BLE001 — 금고가 없거나 다른 계정이 만든 파일이면 '키 없음'
        return ""


# ---------------------------------------------------------------- 동의 (F9-R45)

def consented() -> bool:
    c = _load().get("consent")
    return isinstance(c, dict) and c.get("version") == C.EXTERNAL_CONSENT_VERSION and bool(c.get("at"))


def consented_at() -> Optional[str]:
    c = _load().get("consent")
    return str(c.get("at")) if consented() and isinstance(c, dict) else None


def agree(now: Optional[datetime] = None) -> dict:
    """외부 AI 사용에 동의한다 — 언제 동의했는지와 동의 문구의 판을 적는다. 철회는 clear()."""
    if not consented():
        at = (now or datetime.now()).isoformat(timespec="seconds")
        _write({**_load(), "consent": {"at": at, "version": C.EXTERNAL_CONSENT_VERSION}})
    return view()


# ---------------------------------------------------------------- 연결

def slot() -> Slot:
    s = _load()
    base, model = str(s.get("baseUrl") or ""), str(s.get("model") or "")
    if not (base and model):
        return Slot("", "", "")
    key = _stored_key() or ("local" if is_local(base) else "")       # 내 PC 의 모델 서버는 키가 필요 없다
    return Slot(base, key, model)


def usable() -> bool:
    """지금 외부 AI 로 보낼 수 있는가 — 동의했고 연결(주소 · 모델 · 키)이 다 있다."""
    return consented() and slot().ready


def not_ready_text() -> Optional[str]:
    if not consented():
        return C.MSG["ext_no_consent"]
    if not slot().ready:
        return C.MSG["ext_not_configured"]
    return None


def engine() -> str:
    """화면이 고른 엔진 — 'external' 은 지금 쓸 수 있을 때만 돌려준다(아니면 'local')."""
    return "external" if _load().get("engine") == "external" and usable() else "local"


def set_engine(value: str) -> str:
    if value not in C.ENGINES:
        raise Invalid(C.MSG["bad_engine"])
    if value == "external" and (why := not_ready_text()):
        raise NotAllowed(why)
    _write({**_load(), "engine": value})
    return engine()


def target_name() -> str:
    """연결한 곳을 부르는 이름 — 화면이 '어디로 전송되는지'에 쓴다.
    목록의 제공자를 골랐고 주소도 그 제공자의 것이면 그 이름, 아니면 주소의 호스트(직접 입력 · 제공자를 고른 뒤 주소를 고쳐 적은 경우).
    이름표와 실제로 가는 곳이 어긋나면 안 된다."""
    s, cur = _load(), slot()
    if not cur.base_url:
        return ""
    p = next((p for p in PROVIDERS if p["key"] == s.get("provider")), None)
    if p and p["baseUrl"] and p["baseUrl"].rstrip("/") == cur.base_url:
        return p["label"]
    return urlsplit(cur.base_url).netloc


def view() -> dict:
    """화면에 주는 모양 — 키는 있는지와 끝 4글자만."""
    s, cur = _load(), slot()
    key = _stored_key()
    return {"providers": PROVIDERS, "provider": str(s.get("provider") or ""), "baseUrl": cur.base_url, "model": cur.model,
            "configured": cur.ready, "hasKey": bool(key), "keyHint": f"…{key[-4:]}" if len(key) >= 8 else "",
            "local": bool(cur.base_url) and is_local(cur.base_url), "consented": consented(), "consentedAt": consented_at(),
            "vault": vault_available(), "engine": engine()}


def summary() -> dict:
    """/api/status 의 chat.external 칸 — 대시보드 타일·대화 화면이 모드를 그릴 만큼만."""
    cur = slot()
    return {"consented": consented(), "configured": cur.ready, "ready": consented() and cur.ready, "model": cur.model,
            "provider": target_name(), "local": bool(cur.base_url) and is_local(cur.base_url)}


def check_url(base_url: str) -> str:
    base_url = (base_url or "").strip().rstrip("/")
    if len(base_url) > 500:
        raise Invalid("주소가 너무 깁니다")
    try:
        u = urlsplit(base_url)
        host = u.hostname
    except ValueError as e:
        raise Invalid("주소는 https://… 모양이어야 합니다") from e
    if u.scheme not in ("http", "https") or not host:
        raise Invalid("주소는 https://… 모양이어야 합니다")
    if u.username or u.password:
        raise Invalid("주소에 계정이나 비밀번호를 넣지 마세요 — 키는 'API 키' 칸에 넣습니다")
    if u.query or u.fragment:
        raise Invalid("주소에 ? 나 # 뒤의 값은 넣지 않습니다")
    if u.scheme == "http" and not is_local(base_url):
        raise Invalid("내 PC(localhost)가 아닌 주소는 https 여야 합니다 — 키가 암호화 없이 나갑니다")
    return base_url


def check_key(api_key: Optional[str]) -> str:
    key = (api_key or "").strip()
    if key and (not key.isascii() or any(ch.isspace() or not ch.isprintable() for ch in key)):
        raise Invalid("API 키에 공백 · 줄바꿈이나 쓸 수 없는 글자가 들어 있습니다 — 키만 다시 붙여 넣어 주세요")
    if len(key) > 1000:
        raise Invalid("API 키가 너무 깁니다")
    return key


def save(provider: str, base_url: str, model: str, api_key: Optional[str] = None) -> dict:
    """연결을 저장한다. 값이 틀리면 **아무것도 바꾸지 않고** Invalid."""
    if not consented():
        raise NotAllowed(C.MSG["ext_no_consent"])
    base_url = check_url(base_url)
    model = (model or "").strip()
    if not model:
        raise Invalid("모델 이름을 고르거나 적어 주세요")
    if len(model) > 200:
        raise Invalid("모델 이름이 너무 깁니다")
    api_key = check_key(api_key)
    old = _load()
    changed = old.get("baseUrl") != base_url
    if not (api_key or is_local(base_url) or (not changed and _stored_key())):
        raise Invalid("API 키를 넣어 주세요 — 주소를 바꾸면 그 주소의 키를 다시 넣어야 합니다" if changed and _stored_key()
                      else "API 키를 넣어 주세요")
    try:
        if api_key:
            if not vault_available():
                raise Invalid(C.MSG["ext_no_vault"])
            if changed and old.get("baseUrl"):
                _write({**old, "baseUrl": "", "model": ""})      # 새 키와 예전 주소가 짝이 되는 순간이 없게 — 도중에 끊겨도 '연결 안 됨'으로 남는다
            try:
                _key_set(api_key)
            except Exception as e:                       # noqa: BLE001 — 키체인 잠김 · DPAPI 실패. 이유에 키는 들어가지 않는다
                if changed and old:
                    _write(old)
                if isinstance(e, Invalid):
                    raise
                raise Invalid("API 키를 안전하게 저장하지 못했습니다 — 다시 시도해 주세요") from e
        elif changed:
            _key_delete()                                # 예전 주소의 키 — 새 주소(내 PC)로는 보내지 않는다
        _write({**old, "provider": provider if provider in _PROVIDER_KEYS else "custom", "baseUrl": base_url, "model": model})
    except OSError as e:                                 # 디스크가 가득 찼거나 파일이 잠겼다
        raise Invalid("연결을 저장하지 못했습니다 — 저장 공간을 확인하고 다시 해 주세요") from e
    return view()


def clear() -> dict:
    """연결 지우기 = 동의 철회 — 키 · 연결 설정 · 동의를 지우고 엔진을 이 PC 로 돌린다."""
    try:
        _key_delete()
    except Exception:                                    # noqa: BLE001 — 금고가 없어도 설정 파일은 지운다
        pass
    try:
        _file().unlink(missing_ok=True)
    except OSError:
        _write({})
    return view()


def models_target(base_url: Optional[str], api_key: Optional[str]) -> tuple[str, str]:
    """모델 목록을 물을 (주소, 키) — 저장된 키는 **저장된 주소로만** 보낸다."""
    if not consented():
        raise NotAllowed(C.MSG["ext_no_consent"])
    cur = slot()
    base = check_url(base_url) if (base_url or "").strip() else cur.base_url
    key = check_key(api_key)
    if not key and base:
        if base == cur.base_url:
            key = cur.api_key
        elif is_local(base):
            key = "local"
    if not base or not key:
        raise Invalid("주소와 API 키를 넣어 주세요")
    return base, key
