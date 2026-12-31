"""서버에 보내는 요청 하나 (server.py) — 진짜 HTTP 로, 답을 정해 두는 작은 서버에."""
import http.server
import json
import sys
import threading

import pytest
from conftest import REAL_CALL

from team import config as C
from team.server import Failed


@pytest.fixture
def web(monkeypatch):
    answer, seen = {}, {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(path=self.path, headers=dict(self.headers), body=self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            self.send_response(answer["status"])
            if "length" in answer:
                self.send_header("Content-Length", str(answer["length"]))
            self.end_headers()
            self.wfile.write(answer["body"])

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(C, "SERVER", f"http://127.0.0.1:{httpd.server_port}")
    yield answer, seen
    httpd.shutdown()


def said(code: str, message: str) -> bytes:
    return json.dumps({"error": {"code": code, "message": message}}).encode()


def test_real_request(web):
    answer, seen = web
    answer.update(status=200, body='{"ok": "예"}'.encode())
    assert REAL_CALL("POST", "/v1/rooms", "k" * 43, {"name": "캡스톤 3조"}) == {"ok": "예"}
    assert seen["path"] == "/v1/rooms" and json.loads(seen["body"]) == {"name": "캡스톤 3조"}
    assert seen["headers"]["Authorization"] == "Bearer " + "k" * 43 and seen["headers"]["User-Agent"] == "UnivUs"


@pytest.mark.parametrize("status, body, code", [
    (409, said("room_full", "이 방은 20명이 다 찼습니다"), "room_full"),
    (502, "<html>점검 중</html>".encode(), "server"),
    (200, "<html>와이파이 로그인</html>".encode(), "offline"),
])
def test_odd_answers(web, status, body, code):
    web[0].update(status=status, body=body)
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/rooms", "k")
    assert e.value.code == code and e.value.message


@pytest.mark.parametrize("status, code", [(200, "offline"), (500, "server")])
def test_an_answer_that_breaks_off(web, status, code):
    """답을 받다가 끊겼다 — 와이파이가 바뀌는 순간, 노트북을 덮는 순간 (2026-12-31)."""
    web[0].update(status=status, body=b'{"room": {', length=4000)
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/rooms", "k")
    assert e.value.code == code


def test_what_the_server_tells_the_app_stays_in_the_log(web, capsys):
    """앱이 서버보다 새것이면 '없는 주소입니다'가 온다 — 쓰는 사람에게는 할 수 있는 일을 말한다."""
    web[0].update(status=404, body=said("not_found", "없는 주소입니다"))
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/rooms", "k")
    assert e.value.message == "서버가 요청을 받지 않았습니다. 유니버스가 최신 버전인지 확인해 주세요" and e.value.status == 503
    assert "없는 주소입니다" in capsys.readouterr().err


def test_what_the_server_tells_people_is_shown_as_it_is(web, capsys):
    web[0].update(status=404, body=said("code_not_found", "코드를 다시 확인해 주세요. 방이 닫혔을 수도 있습니다"))
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/rooms/join", "k")
    assert (e.value.code, e.value.status) == ("code_not_found", 404) and "코드를 다시" in e.value.message and not capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="Windows 는 닫힌 포트에 연결할 때 2초를 기다린다")
def test_no_server(monkeypatch):
    monkeypatch.setattr(C, "SERVER", "http://127.0.0.1:9")
    with pytest.raises(Failed) as e:
        REAL_CALL("GET", "/v1/rooms", "k")
    assert e.value.code == "offline"
