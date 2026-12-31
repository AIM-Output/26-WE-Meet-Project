"""서버가 이 PC 를 알아보는 열쇠 — 무작위 글자이고, 가진 사람은 서버에 올린 것을 볼 수 있다. 그래서 OS 금고에 둔다.
Windows 는 DPAPI 로 잠근 data/server-key.bin (이 Windows 계정으로만 풀린다) · 맥은 로그인 키체인."""
from __future__ import annotations

import os
import secrets
from typing import Optional

from . import config as C

SERVICE = "kr.univus.desktop.c5"                          # 맥 키체인 항목 — 바꾸면 이미 연결한 것을 못 찾는다
ACCOUNT = "phone-server-key"
_ENTROPY = b"univus-c5/phone-server-key/v1"               # Windows DPAPI 의 덧붙임 값


class Unreadable(Exception):
    """열쇠는 있는데 읽지 못한다 — 금고가 잠겼거나, 다른 Windows 계정에서 만들었거나, 파일이 깨졌다."""


def _file():
    return C.DATA_DIR / "server-key.bin"


def get() -> Optional[str]:
    """열쇠. 만든 적이 없으면 None, 있는데 읽지 못하면 Unreadable — 둘을 섞으면 한 번 못 읽은 것만으로 연결을 잊고,
    '모두 끊고 서버에서 지우기'가 서버에는 그대로 둔 채 지웠다고 말한다 (2026-12-31)."""
    from osenv import IS_MAC, IS_WINDOWS, creds           # type: ignore[import-not-found]
    try:
        if IS_WINDOWS:
            return creds.dpapi_unprotect(_file().read_bytes(), _ENTROPY).decode("ascii") if _file().exists() else None
        return creds.keychain_get(SERVICE, ACCOUNT) if IS_MAC else None
    except Exception as e:                                # noqa: BLE001
        raise Unreadable(f"{type(e).__name__}: {e}") from e


def create() -> str:
    from osenv import IS_MAC, IS_WINDOWS, creds           # type: ignore[import-not-found]
    key = secrets.token_urlsafe(32)
    if IS_WINDOWS:
        C.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _file().with_suffix(".tmp")
        tmp.write_bytes(creds.dpapi_protect(key.encode("ascii"), _ENTROPY, "univus-c5"))
        os.replace(tmp, _file())
    elif IS_MAC:
        creds.keychain_set(SERVICE, ACCOUNT, key)
    else:
        raise RuntimeError("이 운영체제에는 열쇠를 맡길 금고가 없습니다")
    return key


def delete() -> None:
    from osenv import IS_MAC, IS_WINDOWS, creds           # type: ignore[import-not-found]
    if IS_WINDOWS:
        _file().unlink(missing_ok=True)
    elif IS_MAC:
        creds.keychain_delete(SERVICE, ACCOUNT)
