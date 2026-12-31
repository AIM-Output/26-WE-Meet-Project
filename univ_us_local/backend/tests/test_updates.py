"""새 버전 안내(app/updates.py) — 새 버전이 있을 때 · 없을 때 · 인터넷이 없을 때 · 답이 이상할 때.
진짜 GitHub 에는 묻지 않는다. 이 PC 에 띄운 가짜 서버가 답하고, 받은 요청을 적어 둔다. 화면까지 가는 길은 test_desktop_session.py 가 본다."""
import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402
from app import updates  # noqa: E402

API, CURRENT = updates.API, updates.CURRENT                       # 아래 fixture 가 바꾸기 전의 진짜 값


class GitHub:
    """공개 릴리스 주소 흉내."""

    def __init__(self):
        self.code, self.body = 200, b"{}"
        self.asked: list[tuple[str, dict]] = []                   # 받은 요청 (주소, 머리글)
        self.answering = threading.Event()
        self.answering.set()                                      # clear() 하면 답을 미룬다

    def publish(self, version: str) -> None:
        self.code = 200
        self.body = json.dumps({"tag_name": f"v{version}", "html_url": "https://example.invalid/다른-곳", "assets": []}).encode()


@pytest.fixture
def github(monkeypatch, tmp_path):
    fake = GitHub()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            fake.asked.append((self.path, dict(self.headers)))
            fake.answering.wait(10)
            self.send_response(fake.code)
            self.send_header("Content-Length", str(len(fake.body)))
            self.end_headers()
            self.wfile.write(fake.body)

        def log_message(self, *_):
            pass

    monkeypatch.setattr(socket, "getfqdn", lambda name="": name or "localhost")       # 맥에서는 이것이 몇 초씩 걸린다 (http.server)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()     # 0.01초마다 끝낼지 본다 (기본 0.5초면 시험마다 그만큼 기다린다)
    fake.url = f"http://127.0.0.1:{server.server_port}/releases/latest"
    monkeypatch.delenv("UNIVUS_UPDATE_CHECK", raising=False)
    for name, value in {"API": fake.url, "FILE": tmp_path / "update.json", "CURRENT": (0, 3, 9), "_note": None, "_next_try": 0.0}.items():
        monkeypatch.setattr(updates, name, value)
    yield fake
    fake.answering.set()
    server.shutdown()
    server.server_close()


def look():
    """화면이 두 번 본다 — 처음에 뒤에서 묻기 시작하고, 답은 다음번에 실린다."""
    updates.status()
    for t in threading.enumerate():
        if t.name == "update-check":
            t.join(20)
    return updates.status()


def restart(monkeypatch, day=None):
    """앱을 껐다 켠다 (day — 그날로 넘어가서)."""
    monkeypatch.setattr(updates, "_note", None)
    monkeypatch.setattr(updates, "_next_try", 0.0)
    if day:
        monkeypatch.setattr(updates, "_today", lambda: day)


def test_new_version_is_told_with_our_own_link(github):
    github.publish("0.3.10")                                      # 글자로 견주면 0.3.9 보다 낮다
    assert look() == {"version": "0.3.10", "url": "https://github.com/AIM-Output/26-WE-Meet-Project/releases/latest"}


@pytest.mark.parametrize("latest", ["0.3.9", "0.3.8", "0.2.10", "0.0.99"])
def test_nothing_to_tell_when_already_newest(github, latest):
    github.publish(latest)
    assert look() is None
    assert len(github.asked) == 1


@pytest.mark.parametrize("latest", ["0.4.0", "1.0.0", "0.10.0"])
def test_any_number_can_go_up(github, latest):
    github.publish(latest)
    assert look()["version"] == latest


def test_asks_once_a_day_even_after_restart(github, monkeypatch):
    github.publish("0.3.9")
    restart(monkeypatch, "2026-12-27")
    for _ in range(5):
        look()
    restart(monkeypatch)
    look()
    assert len(github.asked) == 1
    github.publish("0.3.10")
    assert look() is None                                         # 오늘은 이미 물었다
    restart(monkeypatch, "2026-12-28")
    assert look()["version"] == "0.3.10"
    assert len(github.asked) == 2


def test_closed_version_is_not_told_again(github, monkeypatch):
    github.publish("0.3.10")
    restart(monkeypatch, "2026-12-27")
    assert look()["version"] == "0.3.10"
    updates.dismiss("0.3.10")
    assert updates.status() is None
    restart(monkeypatch, "2026-12-28")
    assert look() is None                                         # 껐다 켜도, 다음 날 다시 물어도
    github.publish("0.3.11")
    restart(monkeypatch, "2026-12-29")
    assert look()["version"] == "0.3.11"                          # 더 높은 버전은 다시 알린다


def test_offline_is_quiet_and_tries_again_later(github, monkeypatch, capfd):
    """묻지도 못했으면 그날 몫을 쓴 것이 아니다 — 노트북을 열 때마다 와이파이보다 먼저 물으면 영영 모른다."""
    with socket.create_server(("127.0.0.1", 0)) as s:
        closed = s.getsockname()[1]
    monkeypatch.setattr(updates, "API", f"http://127.0.0.1:{closed}/releases/latest")
    assert look() is None
    assert capfd.readouterr() == ("", "")
    monkeypatch.setattr(updates, "API", github.url)
    github.publish("0.3.10")
    assert look() is None and github.asked == []                  # 1분마다 두드리지 않는다
    monkeypatch.setattr(updates, "_next_try", 0.0)                # RETRY 가 지났다
    assert look()["version"] == "0.3.10"


ODD = {
    "빈 답": (200, b""),
    "로그인 화면": (200, b"<!doctype html><title>Wi-Fi</title>"),
    "목록": (200, b"[]"),
    "태그 없음": (200, b'{"message": "hi"}'),
    "태그가 숫자": (200, b'{"tag_name": 4}'),
    "버전이 아닌 태그": (200, b'{"tag_name": "nightly"}'),
    "시험판 꼴": (200, b'{"tag_name": "v9.9.9-beta"}'),
    "두 자리 버전": (200, b'{"tag_name": "v9.9"}'),
    "글자가 깨짐": (200, b'{"tag_name": "\xff\xfe"}'),
    "너무 긴 답": (200, b'{"tag_name": "v9.9.9", "body": "' + b"x" * updates.MAX_ANSWER + b'"}'),
    "너무 많이 물음": (403, b'{"tag_name": "v9.9.9"}'),
    "릴리스 없음": (404, b'{"message": "Not Found"}'),
    "서버 오류": (500, b""),
}


@pytest.mark.parametrize("code, body", ODD.values(), ids=ODD.keys())
def test_odd_answer_changes_nothing(github, monkeypatch, code, body):
    """이상한 답은 버린다 — 화면에는 아무 말도 하지 않고, 어제 알던 새 버전은 그대로 알리고, 오늘은 더 묻지 않는다."""
    github.code, github.body = code, body
    restart(monkeypatch, "2026-12-27")
    assert look() is None
    github.publish("0.3.10")
    restart(monkeypatch, "2026-12-28")
    assert look()["version"] == "0.3.10"
    github.code, github.body = code, body
    restart(monkeypatch, "2026-12-29")
    assert look()["version"] == look()["version"] == "0.3.10"
    assert len(github.asked) == 3


def test_slow_answer_never_holds_the_screen(github, monkeypatch):
    monkeypatch.setattr(updates, "TIMEOUT", 0.5)
    github.publish("0.3.10")
    github.answering.clear()
    start = time.monotonic()
    assert updates.status() is None
    assert time.monotonic() - start < 0.3
    assert look() is None                                         # 시간 안에 답하지 않으면 그만둔다
    assert len(github.asked) == 1


def test_request_says_nothing_about_the_user(github):
    """주소 뒤에 붙는 것도, 지금 버전이나 PC 를 알 수 있는 머리글도 없다."""
    assert API == "https://api.github.com/repos/AIM-Output/26-WE-Meet-Project/releases/latest"
    look()
    (path, headers), = github.asked
    assert path == "/releases/latest"
    assert headers.pop("Host").startswith("127.0.0.1:")
    assert headers == {"User-Agent": "UnivUs", "Accept": "application/vnd.github+json", "Accept-Encoding": "identity", "Connection": "close"}


def test_off_switch_stops_asking_but_still_tells(github, monkeypatch):
    monkeypatch.setenv("UNIVUS_UPDATE_CHECK", "off")
    updates.FILE.write_text('{"latest": "0.3.10"}', encoding="utf-8")
    assert look()["version"] == "0.3.10"
    assert github.asked == []


def test_without_app_data_folder_it_does_nothing(github, monkeypatch):
    """앱이 아니라 시험이 서버 코드를 불러 쓸 때 — 묻지도, 엉뚱한 자리에 적지도 않는다."""
    monkeypatch.setattr(updates, "FILE", None)
    updates.dismiss("0.3.10")
    assert look() is None and github.asked == []


@pytest.mark.parametrize("saved", ["", "{", "[]", "null", '{"asked": 1, "latest": ["0.3.10"], "dismissed": {}}'])
def test_broken_note_is_started_over(github, saved):
    updates.FILE.write_text(saved, encoding="utf-8")
    github.publish("0.3.10")
    assert look()["version"] == "0.3.10"
    assert json.loads(updates.FILE.read_text(encoding="utf-8"))["latest"] == "0.3.10"


def test_unwritable_folder_is_remembered_while_running(github, monkeypatch, tmp_path):
    """적어 두지 못해도 1분마다 다시 묻거나, 닫은 안내가 되살아나지 않는다."""
    monkeypatch.setattr(updates, "FILE", tmp_path / "없는 폴더" / "update.json")
    github.publish("0.3.10")
    assert look()["version"] == "0.3.10"
    monkeypatch.setattr(updates, "_next_try", 0.0)
    updates.dismiss("0.3.10")
    assert look() is None
    assert len(github.asked) == 1


def test_current_version_is_the_app_version():
    conf = json.loads((C.PROJECT_ROOT / "desktop" / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    assert ".".join(map(str, CURRENT)) == conf["version"]


def test_unknown_current_version_tells_nothing(github, monkeypatch):
    """지금 버전을 모르면 견줄 수 없다 — 아무 버전이나 새 버전이라고 하지 않는다."""
    monkeypatch.setattr(updates, "CURRENT", ())
    github.publish("0.3.10")
    assert look() is None and github.asked == []
