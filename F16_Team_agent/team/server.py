"""유니버스 서버에 보내는 요청 하나. 답이 오류면 화면에 그대로 보일 문장을 담아 Failed 를 낸다.
(C5 휴대폰의 server.py 와 같은 일을 한다 — 기능 폴더끼리는 서로 불러 쓰지 않아 따로 둔다.)"""
from __future__ import annotations

import http.client
import json
import ssl
import sys
import urllib.error
import urllib.request
from typing import Optional

from . import config as C


# 사람이 아니라 앱에게 하는 말('없는 주소입니다' — 앱이 서버보다 새것이다) — 화면에는 다른 문장을 쓰고 원문은 기록에만 남긴다 (2026-12-31)
_TO_APP = ("not_found", "unauthorized", "invalid_json", "payload_too_large")


class Failed(Exception):
    """code 는 서버가 준 것(room_not_found · room_full · not_host …)이거나 offline · server · key(이 PC 의 열쇠를 못 쓴다)."""

    def __init__(self, code: str, message: str, status: int = 503) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _ssl_context() -> ssl.SSLContext:
    """OS 신뢰 저장소를 쓴다 — 다른 기능과 같은 처리. truststore 가 없으면 기본값."""
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:                                     # noqa: BLE001
        return ssl.create_default_context()


def call(method: str, path: str, key: str, body: Optional[dict] = None) -> dict:
    request = urllib.request.Request(
        C.SERVER + path, method=method, data=None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "UnivUs"})
    context = _ssl_context() if C.SERVER.startswith("https:") else None
    try:
        with urllib.request.urlopen(request, timeout=C.TIMEOUT, context=context) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            error = json.loads(e.read())["error"]
            code, message = str(error["code"]), str(error["message"])
        except (ValueError, KeyError, TypeError, OSError, http.client.HTTPException):     # 서버의 답이 아니다 — 점검 중이거나 하루 한도를 넘었거나, 중간에서 막았다
            raise Failed("server", "서버가 답하지 않습니다. 잠시 뒤에 다시 해 주세요", 503) from None
        if code in _TO_APP:
            print(f"팀플: 서버가 받지 않음 — {e.code} {code}: {message}", file=sys.stderr, flush=True)
            raise Failed(code, "서버가 요청을 받지 않았습니다. 유니버스가 최신 버전인지 확인해 주세요", 503) from None
        raise Failed(code, message, e.code) from None
    except (OSError, ValueError, http.client.HTTPException) as e:      # URLError · 시간 초과 · 받다가 끊김 · 서버의 답이 아닌 것(와이파이 로그인 화면)
        raise Failed("offline", "서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요") from e
