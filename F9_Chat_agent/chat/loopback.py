"""이 PC 안(127.0.0.1)에서 도는 서버로 가는 요청 — 시스템 프록시를 거치지 않게 한다. 표준 라이브러리만.

Windows 설정에서 프록시를 손으로 켠 PC('로컬 주소에는 쓰지 않음'을 고르지 않았을 때)에서는 파이썬(urllib)이 127.0.0.1 로 가는 요청까지
프록시로 보낸다. 그러면 이 PC 안의 대화 모델에 닿지 못해 켤 때마다 '시작하지 못했습니다'로 끝난다 (2026-12-31).
바깥 주소는 평소대로다 — 학교 · 회사 프록시를 거쳐야 나갈 수 있는 곳이 있다.
"""
from __future__ import annotations

import urllib.request
from typing import Any, Union
from urllib.parse import urlsplit

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def is_local(url: str) -> bool:
    """주소가 이 PC 인가 — 그러면 밖으로 나가지 않는다."""
    return (urlsplit(url or "").hostname or "") in LOCAL_HOSTS


def handlers(url: str) -> list[Any]:
    """build_opener 에 더할 것 — 이 PC 의 주소면 프록시를 끈다."""
    return [urllib.request.ProxyHandler({})] if is_local(url) else []


def open_url(req: Union[str, urllib.request.Request], timeout: float):
    """urlopen 과 같다 — 이 PC 의 주소만 프록시를 거치지 않는다."""
    url = req if isinstance(req, str) else req.full_url
    if is_local(url):
        return urllib.request.build_opener(*handlers(url)).open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)
