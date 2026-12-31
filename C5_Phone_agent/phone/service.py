"""휴대폰 연결 · 볼 것 고르기 · 끊기 · 맞추기.

연결하기 전에는 서버에 아무 요청도 하지 않는다. 순서는 볼 것 고르기와 동의 → 코드 → (휴대폰이 코드를 넣음) → 허용이고, 하나라도 연결돼
있는 동안만 고른 종류의 자료와 알림을 올린다. 고르기를 끄면 그 종류는 서버에서 바로 지운다. 마지막 휴대폰이 끊어지면(휴대폰에서 끊어도
다음 답으로 안다) 올리기를 그만두고, 서버는 올린 것을 모두 지운다.

따로 도는 예약은 없다 — 화면이 1분마다 부르는 /api/status 가 tick 을 부르고, 맞추는 일은 뒤에서 한다(화면을 붙잡지 않는다).
올릴 것을 만드는 함수(build)는 백엔드가 넘겨준다 (univ_us_local/backend/app/phone.py).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import traceback
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import quote

from . import config as C
from . import server, vault
from .picks import PICKS, fit
from .server import Failed

# (지금, {고른 종류: 고르고 연결까지 된 때}) → (알림 목록, 이번에 못 읽은 알림의 종류, {고른 종류: 자료})
Build = Callable[[datetime, dict[str, datetime]], tuple[list[dict], list[str], dict[str, dict]]]

_lock = threading.RLock()                                 # phone.json 을 읽고 고치는 동안. 서버를 기다리는 동안에는 잡지 않는다
_sending = threading.Lock()                               # 고른 것을 서버에 알리는 동안 — 끈 뒤에, 끄기 전에 만든 것이 뒤늦게 올라가지 않게
_working = False
_next = 0.0                                               # time.monotonic() 이 이보다 커야 다시 맞춘다. 0 이면 곧바로 한 번 더


# ---------------------------------------------------------------- 적어 둔 것

def _load() -> dict:
    """{consent, picks, phones, since, sent, error} — 없거나 깨졌으면 아직 아무것도 하지 않은 것."""
    try:
        state = json.loads(C.STATE.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = C.STATE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    for wait in (0.05, 0.2, 0.5, None):                   # Windows 는 다른 프로세스(예약 수집)가 읽는 순간에는 바꾸지 못한다
        try:
            os.replace(tmp, C.STATE)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _set_phones(phones: list[dict], **more) -> dict:
    """서버가 알려 준 휴대폰 목록을 적는다. 하나도 없으면 올린 것에 관한 기록은 잊는다 — 다음에 연결하면 처음부터다.
    동의와 고른 것은 남는다. 다시 연결할 때 앞서 고른 것을 채워 보여 준다."""
    with _lock:
        old = _load()
        if phones:
            state = {**old, "phones": phones, "since": old.get("since") or _stamp(), **more}
        else:
            state = {k: old[k] for k in ("consent", "picks") if old.get(k)}
        if state != old:
            _save(state)
        return state


def _consented(state: dict) -> bool:
    return (state.get("consent") or {}).get("version") == C.CONSENT_VERSION


def linked() -> bool:
    """올려도 되는가 — 지금의 글에 동의했고, 연결된 휴대폰이 있다."""
    state = _load()
    return _consented(state) and bool(state.get("phones"))


def _key(anew: bool = False) -> Optional[str]:
    """이 PC 의 열쇠 (만든 적이 없으면 None). 있는데 못 읽으면 까닭을 말하고 멈춘다 — 연결은 그대로 둔다 (2026-12-31).
    anew 는 연결 창에서 누른 것: 끝내 못 읽어도 새로 연결할 길은 남긴다. 한 번 못 읽은 것만으로 쓰던 연결을 버리지 않게, 두 번째부터 None 이다."""
    try:
        return vault.get()
    except vault.Unreadable as e:
        said = "이 PC에 저장한 휴대폰 연결 정보를 읽지 못했습니다. PC를 다시 켠 뒤에도 그러면 휴대폰에서 연결을 끊고 새로 연결해 주세요"
        with _lock:
            state = _load()
            if anew and (not state.get("phones") or state.get("error") == said):
                return None
            if anew:
                _save({**state, "error": said})
        raise Failed("key", said) from e


def _new_key() -> str:
    try:
        return vault.create()
    except Exception as e:                                # noqa: BLE001 — 금고가 잠겼거나 거절했거나, 디스크에 쓰지 못한다
        raise Failed("key", "휴대폰 연결 정보를 이 PC에 저장하지 못했습니다. PC를 다시 켠 뒤에 다시 해 주세요") from e


def _call(method: str, path: str, body: Optional[dict] = None, anew: bool = False) -> dict:
    """연결한 뒤의 요청. 서버가 이 PC 를 모르면(서버에서 지워졌거나 열쇠를 잃었다) 연결이 없어진 것으로 적는다."""
    key = _key(anew)
    try:
        if key is None:
            raise Failed("unknown_user", "")
        return server.call(method, path, key, body)
    except Failed as e:
        if e.code != "unknown_user":
            raise
        _set_phones([])
        raise Failed("unlinked", "휴대폰 연결이 끊어져 있습니다. 다시 연결해 주세요", 409) from None


def _since(state: dict) -> dict[str, datetime]:
    """{고른 종류: 고르고 연결까지 된 때} — 그 전의 알림은 목록에만 넣고 울리지 않는다."""
    first = datetime.fromisoformat(state["since"])
    return {pick: max(first, datetime.fromisoformat(at)) for pick, at in state.get("picks", {}).items()}


# ---------------------------------------------------------------- 연결

def view(live: bool = False) -> dict:
    """설정 화면. live 면 서버에 물어 지금 연결된 휴대폰과, 코드를 넣고 기다리는 휴대폰까지 — 동의하기 전에는 묻지 않는다.
    서버에 닿지 못하면 마지막으로 아는 것을 까닭과 함께 준다."""
    state, code, trouble = _load(), None, None
    if live and _consented(state):
        try:
            if _key():
                answer = _call("GET", "/v1/phones")
                state, code = _set_phones(answer["phones"]), answer["code"]
        except Failed as e:
            state, trouble = _load(), None if e.code == "unlinked" else e.message
    return {"consented": _consented(state), "picks": list(state.get("picks") or {}), "phones": state.get("phones") or [], "code": code,
            "sentAt": (state.get("sent") or {}).get("at"), "error": trouble or state.get("error")}


def set_picks(picks: list[str], agree: bool = False) -> dict:
    """휴대폰에서 볼 것을 바꾼다. 동의하기 전이면 agree 가 있어야 한다.
    연결된 휴대폰이 있으면 서버에서 끈 것을 먼저 지우고, 그게 되어야 적는다 — 지우지 못했는데 꺼진 것으로 보이지 않게."""
    if not (agree or _consented(_load())):
        raise Failed("consent", "먼저 무엇을 보내는지 읽고 동의해 주세요", 409)
    with _sending:
        if _load().get("phones"):
            _set_phones(_call("PUT", "/v1/phones/sync", {"picks": picks}, anew=agree)["phones"])
        with _lock:
            state = _load()
            old, now = state.get("picks") or {}, _stamp()
            state["picks"] = {p: old.get(p) or now for p in PICKS if p in picks}
            if agree:
                state["consent"] = {"at": now, "version": C.CONSENT_VERSION}
            if state.get("sent"):
                state["sent"] = {"at": state["sent"]["at"]}   # 무엇을 올렸는지는 잊는다 — 곧 전부 다시 올린다
            _save(state)
    _hurry()
    return view()


def new_code() -> dict:
    """연결 코드 {code, expiresIn(초), url} — 한 번만 쓸 수 있다. 볼 것을 고르고 동의한 뒤에만 만든다."""
    state = _load()
    if not _consented(state):
        raise Failed("consent", "먼저 무엇을 보내는지 읽고 동의해 주세요", 409)
    if not state.get("picks"):
        raise Failed("picks", "휴대폰에서 볼 것을 하나 이상 골라 주세요", 409)
    key = _key(anew=True) or _new_key()                   # 못 읽는 열쇠를 새것으로 바꿨으면 앞의 연결은 서버의 다음 답으로 없어진다
    server.call("POST", "/v1/users", key)                 # 처음이면 등록하고, 이미 있으면 아무 일도 없다
    code = server.call("POST", "/v1/phones/code", key)
    return {**code, "url": f"{C.SERVER}/m/#c={code['code']}"}


def cancel_code() -> None:
    """코드를 거두거나, 기다리는 휴대폰을 거절한다."""
    _call("DELETE", "/v1/phones/code")


def allow(check: str) -> dict:
    """기다리는 휴대폰을 허용한다. check 는 사용자가 화면에서 본 확인 숫자. 곧바로 고른 것을 올린다."""
    _set_phones(_call("POST", "/v1/phones/allow", {"check": check})["phones"], sent=None)
    _hurry()
    return view()


def disconnect(phone_id: str) -> dict:
    _set_phones(_call("DELETE", f"/v1/phones/{quote(phone_id, safe='')}")["phones"])
    return view()


def forget() -> dict:
    """모두 끊고 서버에서 지운다 — 열쇠 · 동의 · 고른 것까지 지워 처음으로 돌아간다.
    서버에 닿지 못하거나 열쇠를 읽지 못하면 아무것도 바꾸지 않는다 — 지운 척하지 않는다."""
    if _key():
        try:
            _call("DELETE", "/v1/phones")
        except Failed as e:
            if e.code != "unlinked":                      # 서버에 이미 없으면 지운 것과 같다
                raise
    vault.delete()
    with _lock:
        C.STATE.unlink(missing_ok=True)
    return view()


def test() -> dict:
    """{sent, failed} — 알림을 켜 둔 휴대폰에 시험 알림을 보낸다."""
    return _call("POST", "/v1/phones/test")


# ---------------------------------------------------------------- 맞추기

def sync(build: Build) -> None:
    """고른 자료와 알림을 서버와 맞춘다. 바뀐 것만 올리고, 없으면 30분에 한 번 '그대로'라고만 알린다. 하루에 한 번은 전부 다시 올린다."""
    while linked():
        state, now = _load(), datetime.now()
        items, keep, data = build(now, _since(state))
        data = {pick: fit(part) for pick, part in data.items()}
        with _sending:
            if _load().get("picks") == state.get("picks") and _send(state, now, {"items": items, "keep": keep}, data):
                return                                    # 만들거나 보내는 사이에 고르기가 바뀌었으면 다시 한다


def _mark(part: dict) -> str:
    return hashlib.sha256(json.dumps(part, ensure_ascii=False).encode("utf-8")).hexdigest()


def _send(state: dict, now: datetime, notices: dict, data: dict[str, dict]) -> bool:
    """맞췄으면 True. False 는 보내는 사이에 다른 프로세스(앱 · 예약 수집)가 고르기를 바꾼 것 — 방금 보낸 것이 그것을 되돌렸을 수 있다."""
    sent, today = state.get("sent") or {}, now.date().isoformat()
    before = sent.get("marks", {}) if sent.get("day") == today else {}
    marks = {name: _mark(part) for name, part in {"notices": notices, **data}.items()}
    changed = {name for name, mark in marks.items() if mark != before.get(name)}
    if not changed and not state.get("error") and now - datetime.fromisoformat(sent["at"]) < C.STILL:
        return True
    body = {"picks": list(state.get("picks") or {}), **(notices if "notices" in changed else {}),
            "data": {pick: part for pick, part in data.items() if pick in changed}}
    phones = _call("PUT", "/v1/phones/sync", body)["phones"]
    with _lock:
        if not linked():                                  # 기다리는 사이 모두 끊었으면 되살리지 않는다
            return True
        same = _load().get("picks") == state.get("picks")
        _set_phones(phones, sent={"at": _stamp(), **({"day": today, "marks": {**before, **marks}} if same else {})}, error=None)
        return same


def _hurry() -> None:
    """다음 부름에 바로 — 지금 맞추는 중이면 끝나는 대로 한 번 더."""
    global _next
    with _lock:
        _next = 0.0


def tick(build: Build) -> None:
    """연결된 휴대폰이 있으면 뒤에서 한 번 맞춘다 — 화면이 자주 불러도 1분에 한 번쯤만."""
    global _working
    with _lock:
        if _working or time.monotonic() < _next or not linked():
            return
        _working = True
    threading.Thread(target=_work, args=(build,), name="phone-sync", daemon=True).start()


def _work(build: Build) -> None:
    global _working, _next
    while True:
        _next = time.monotonic() + C.EVERY
        try:
            sync(build)
        except Exception as e:                            # noqa: BLE001 — 못 올려도 이 PC 의 것은 그대로다. 화면에는 까닭만 적는다
            with _lock:
                _next = _next and time.monotonic() + C.RETRY
                state = _load()
                if not isinstance(e, Failed) and not state.get("error"):
                    traceback.print_exc()                 # backend.log 로 간다 — 같은 일이 이어져도 한 번만
                if linked():
                    _save({**state, "error": e.message if isinstance(e, Failed) else "휴대폰으로 보내지 못했습니다. 잠시 뒤에 다시 합니다"})
        with _lock:
            if _next:
                _working = False
                return
