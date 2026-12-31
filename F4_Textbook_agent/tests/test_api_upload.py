"""직접 추가(POST /api/materials) — 파일·sqlite·스캔이 이벤트 루프 밖(스레드풀)에서 도는지 · 도중에 끊겨도 남는 것이 없는지."""
import asyncio
import contextlib
import json
from pathlib import Path
from urllib.parse import urlencode

from conftest import make_pdf
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect


def _on_loop() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def test_upload_runs_blocking_work_off_event_loop(eclass, monkeypatch):
    from test_service import courses_getter
    from textbook import api, service
    seen = {}
    for name in ("upload_target", "finish_upload"):
        real = getattr(service, name)

        def wrap(*a, _real=real, _name=name, **kw):
            seen[_name] = _on_loop()
            return _real(*a, **kw)
        monkeypatch.setattr(service, name, wrap)
    app = FastAPI()
    app.include_router(api.build_router(courses_getter))
    r = TestClient(app).post("/api/materials", params={"course": "100", "name": "보충.pdf"}, content=make_pdf(3))
    assert r.status_code == 200, r.text
    assert r.json()["material"]["pages"] == 3
    assert seen == {"upload_target": False, "finish_upload": False}


# ---------------------------------------------------------------- 도중에 끊긴 업로드 (2026-12-31)

def _post(name: str, parts: list[dict]) -> list[dict]:
    """요청 조각을 그대로 흘려 넣는다 → 서버가 보낸 것."""
    from test_service import courses_getter
    from textbook import api
    app = FastAPI()
    app.include_router(api.build_router(courses_getter))
    sent, left = [], iter(parts)

    async def receive():
        return next(left)

    async def send(message):
        sent.append(message)
    scope = {"type": "http", "method": "POST", "path": "/api/materials", "raw_path": b"/api/materials", "root_path": "", "scheme": "http",
             "query_string": urlencode({"course": "100", "name": name}).encode(), "headers": [], "http_version": "1.1",
             "server": ("127.0.0.1", 80), "client": ("127.0.0.1", 1)}
    with contextlib.suppress(ClientDisconnect):
        asyncio.run(app(scope, receive, send))
    return sent


def test_interrupted_upload_leaves_nothing_behind(db):
    """올리는 도중에 창을 닫으면 받다 만 파일을 지운다 — 예전에는 '보충.pdf.part' 가 자료 목록에 남았다."""
    from textbook import catalog, config as C, store
    _post("보충.pdf", [{"type": "http.request", "body": make_pdf(3), "more_body": True}, {"type": "http.disconnect"}])
    assert not [p for p in C.UPLOAD_DIR.rglob("*") if p.is_file()]
    catalog.ensure_scan(db)
    assert not [r["title"] for r in store.all_rows(db) if r["source"] == "upload"]


def test_failed_save_is_told_in_plain_words(eclass, monkeypatch):
    """디스크가 찼을 때 등 — 안내에 오류 원문과 폴더 위치를 붙이지 않는다."""
    from textbook import config as C

    def full(self, target):
        raise OSError(28, "No space left on device", str(self))
    monkeypatch.setattr(Path, "replace", full)
    start, body = _post("보충.pdf", [{"type": "http.request", "body": make_pdf(3), "more_body": False}])[:2]
    assert start["status"] == 500
    assert json.loads(body["body"])["detail"] == "파일을 저장하지 못했습니다 — 저장 공간이 남아 있는지 확인하고 다시 추가해 주세요"
    assert not [p for p in C.UPLOAD_DIR.rglob("*") if p.is_file()]
