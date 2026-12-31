"""앱 안 서버의 문지기 — 이상한 실행 코드 · 쿠키는 조용히 거절하고, 생각하지 못한 오류는 할 일이 적힌 문장으로, 개발용 창구는 설치본에서 닫는다 (2026-12-31)."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402

from app import config as C  # noqa: E402
from app import main  # noqa: E402


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(C, "SESSION_TOKEN", "session-token")
    monkeypatch.setattr(C, "_launch_code", "launch-code")
    return TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False, follow_redirects=False)


def test_letters_that_are_not_ascii_are_simply_refused(web):
    """예전에는 비교하다 예외가 나서, 쿠키 없는 프로그램이 부를 때마다 18KB 짜리 오류가 backend.log 에 쌓였다."""
    assert web.get("/desktop/launch?code=%C3%A9").status_code == 403
    assert web.get("/desktop/launch?code=%ED%95%9C%EA%B8%80").status_code == 403
    assert web.get("/api/courses", headers={"Cookie": b"univus_session=\xe9"}).status_code == 403
    assert web.get("/api/courses", headers={"Cookie": "univus_session=session-token"}).status_code == 200
    assert web.get("/desktop/launch?code=launch-code").status_code == 303           # 맞는 코드는 그대로 된다
    assert web.get("/desktop/launch?code=launch-code").status_code == 403


def test_no_secret_means_no_match():
    assert not C.same_secret("", None) and not C.same_secret(None, None) and not C.same_secret("", "")


def test_an_unexpected_error_is_a_sentence(web, monkeypatch):
    def broken(semester):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(main.terms, "courses", broken)
    r = web.get("/api/courses", headers={"Cookie": "univus_session=session-token"})
    assert r.status_code == 500
    assert re.search("[가-힣]", r.json()["detail"]) and "locked" not in r.text and "Error" not in r.text


def test_installed_app_has_no_developer_doors():
    code = ("import sys, json; sys.frozen = True; sys.path.insert(0, '.'); from app import config as C, main; "
            "print(json.dumps([sorted(C.ALLOWED_ORIGINS), main.app.openapi_url, [getattr(r, 'path', '') for r in main.app.routes if 'docs' in getattr(r, 'path', '')]]))")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, encoding="utf-8",
                         env={**os.environ, "UNIVUS_PORT": "8020", "PYTHONUTF8": "1"}, timeout=60)
    origins, openapi, docs = json.loads(out.stdout.splitlines()[-1])
    assert origins == ["http://127.0.0.1:8020", "http://localhost:8020"] and openapi is None and docs == []
    assert "http://127.0.0.1:3000" in C.ALLOWED_ORIGINS                              # 개발할 때는 next dev 에서 부른다


FAKE_LLAMA = '''
import os, socket, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
socket.getfqdn = lambda name="": name or "localhost"      # 맥에서는 이것이 몇 초씩 걸린다
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")
    def do_POST(self):
        open(os.environ["FAKE_ASKED"], "w").close()
        time.sleep(60)
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
'''


def test_quitting_does_not_wait_for_an_answer(tmp_path):
    """대화 모델이 답을 만드는 중에 앱을 꺼도 서버가 바로 끝난다 — 예전에는 답이 끝날 때까지(최대 5분) 남아 있었다."""
    from test_desktop_session import _open, _spawn
    script, model, asked = tmp_path / "fake.py", tmp_path / "m.gguf", tmp_path / "asked"
    script.write_text(FAKE_LLAMA, encoding="utf-8")
    model.write_bytes(b"gguf")
    if sys.platform == "win32":
        exe = tmp_path / "llama-server.cmd"
        exe.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="mbcs")
    else:
        exe = tmp_path / "llama-server"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    p, ready = _spawn(tmp_path / "data", F9_MODEL_FILE=str(model), F9_LLAMA_SERVER=str(exe), FAKE_ASKED=str(asked), F9_LLM="", F9_LOCAL_LLM="")
    try:
        base = ready["launchUrl"].split("/desktop/")[0]
        try:
            _open(ready["launchUrl"], timeout=10)
        except urllib.error.HTTPError as e:
            cookie = e.headers["Set-Cookie"].split(";")[0]

        def ask():
            req = urllib.request.Request(base + "/api/chat", json.dumps({"text": "안녕"}).encode(),
                                         {"Cookie": cookie, "Content-Type": "application/json", "Origin": base})
            try:
                _open(req, timeout=60)
            except OSError:
                pass
        threading.Thread(target=ask, daemon=True).start()
        end = time.monotonic() + 30
        while not asked.exists() and time.monotonic() < end:
            time.sleep(0.1)
        assert asked.exists()
        t0 = time.monotonic()
        p.stdin.close()
        assert p.wait(timeout=15) == 0
        assert time.monotonic() - t0 < 5                                             # 앱 창은 5초 뒤 강제로 끝낸다
    finally:
        if p.poll() is None:
            p.kill()
