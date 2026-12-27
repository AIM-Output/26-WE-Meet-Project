"""새 버전 안내 — 새 버전이 나왔는지 하루 한 번 묻고, 지금 쓰는 것보다 높으면 대시보드에 한 줄로 알린다 (전역 결정 G10, 2026-12-27).

  - 묻는 곳은 공개 릴리스 하나다. 보내는 것은 프로그램 이름뿐 — 사용자 정보도 PC 정보도 지금 버전도 넣지 않고, 견주는 것은 여기서 한다.
  - 인터넷이 없거나 답이 이상하면 화면에는 아무 말도 하지 않는다. 전에 받아 둔 답이 있으면 그것으로 계속 알린다.
  - 저절로 내려받거나 설치하지 않는다 — 설치 파일에 아직 서명이 없다 (desktop/README.md '코드 서명').

따로 도는 예약은 없다. 화면이 1분마다 부르는 /api/status 가 겸사겸사 묻기 시작하고, 답은 그다음 번에 실린다.
"""
from __future__ import annotations

import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from . import config as C

API = "https://api.github.com/repos/AIM-Output/26-WE-Meet-Project/releases/latest"   # 게시한 것만 답한다 (초안 · 시험판은 빠진다)
PAGE = "https://github.com/AIM-Output/26-WE-Meet-Project/releases/latest"            # 내려받는 곳 — 답에 적힌 주소는 쓰지 않는다
VERSION = r"^[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}$"
TIMEOUT = 5                                      # 초
RETRY = 10 * 60                                  # 초 — 인터넷이 없어 묻지도 못했을 때. 노트북을 열면 와이파이가 붙기 전에 앱이 먼저 깨어난다
MAX_ANSWER = 1_000_000                           # 바이트 (보통 7천쯤). 넘으면 잘려서 '이상한 답'이 된다

_root = os.environ.get("UNIVUS_DATA_ROOT")       # 앱 데이터 폴더 — desktop.py 가 정한다. 없으면 앱이 아니라 시험이라 묻지 않는다
FILE = Path(_root) / "update.json" if _root else None      # {asked: 물은 날, latest: 최신 버전, dismissed: 닫은 버전}

_lock = threading.Lock()                         # 아래 둘을 지킨다
_note: Optional[dict] = None                     # FILE 의 내용 — 파일에 적지 못하는 PC 에서도 켜 둔 동안은 기억한다
_next_try = 0.0                                  # time.monotonic() 이 이보다 커야 묻는다


def _parts(version: object) -> tuple[int, ...]:
    """숫자로 견주려고 나눈다 — '0.3.10' → (0, 3, 10). 버전이 아니면 () 이고, () 는 어떤 버전보다도 낮다."""
    return tuple(map(int, version.split("."))) if isinstance(version, str) and re.fullmatch(VERSION, version) else ()


def _current() -> tuple[int, ...]:
    """지금 쓰는 버전 — 기준은 tauri.conf.json 하나다. 설치본에도 같은 자리에 넣는다 (desktop/sidecar/univus-backend.spec)."""
    try:
        conf = json.loads((C.PROJECT_ROOT / "desktop" / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
        return _parts(conf["version"])
    except (OSError, ValueError, KeyError, TypeError):
        C.log_exc("새 버전 안내 — 지금 버전 읽기")
        return ()


CURRENT = _current()


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _load() -> dict:
    global _note
    if _note is None:
        try:
            saved = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):            # 아직 없거나 깨졌다 — 처음부터 다시 묻는다
            saved = None
        _note = saved if isinstance(saved, dict) else {}
    return _note


def _save(**changes: str) -> None:
    note = _load()
    note.update(changes)
    tmp = FILE.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(note), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        C.log_exc("새 버전 안내 — 적어 두기")


def _ssl_context() -> ssl.SSLContext:
    """OS 신뢰 저장소(Windows 인증서 저장소 · 맥 키체인)를 쓴다 — 다른 기능과 같은 처리. truststore 가 없으면 기본값."""
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:                            # noqa: BLE001
        return ssl.create_default_context()


def _fetch() -> str:
    """공개된 최신 버전 '0.3.3'. 연결하지 못하면 URLError, 답이 이상하면 그 밖의 예외."""
    request = urllib.request.Request(API, headers={"User-Agent": "UnivUs", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT, context=_ssl_context()) as r:
        version = json.loads(r.read(MAX_ANSWER))["tag_name"].removeprefix("v")
    if not _parts(version):
        raise ValueError(f"버전이 아닌 태그 {version[:40]!r}")
    return version


def _ask() -> None:
    found = {}
    try:
        found["latest"] = _fetch()
    except Exception as e:                       # noqa: BLE001 — 답은 우리 것이 아니다. 무엇이 오든 조용히 넘어간다
        if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError):
            return                               # 보내지도 못했다 — 오늘 물은 것으로 치지 않고 RETRY 뒤에 다시 해 본다
        print(f"[새 버전 안내] 답을 쓰지 못했습니다 — 내일 다시 묻습니다: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    with _lock:
        _save(asked=_today(), **found)


def _off() -> bool:
    """묻지 않는다 — 시험 · 개발 모드(desktop.py --dev)는 UNIVUS_UPDATE_CHECK=off. 적어 둔 답은 그래도 보여 준다."""
    return os.environ.get("UNIVUS_UPDATE_CHECK", "").lower() in ("off", "0", "false", "no")


def status() -> Optional[dict]:
    """대시보드에 알릴 새 버전 {version, url} — 없거나 이미 닫았으면 None. 오늘 아직 묻지 않았으면 뒤에서 묻기 시작한다(기다리지 않는다)."""
    global _next_try
    if not (FILE and CURRENT):
        return None
    with _lock:
        note = _load()
        if not _off() and note.get("asked") != _today() and time.monotonic() >= _next_try:
            _next_try = time.monotonic() + RETRY
            threading.Thread(target=_ask, name="update-check", daemon=True).start()
        latest = note.get("latest")
        new = _parts(latest) > max(CURRENT, _parts(note.get("dismissed")))
    return {"version": latest, "url": PAGE} if new else None


def dismiss(version: str) -> None:
    """안내를 닫았다 — 이 버전은 다시 알리지 않는다. 더 높은 버전이 나오면 그때 다시 알린다."""
    if FILE:
        with _lock:
            _save(dismissed=version)
