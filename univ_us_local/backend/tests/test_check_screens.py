"""화면 점검 도구(desktop/check_screens.py)가 무엇을 문제로 세는가 — 릴리스가 여기에 걸려 있다 (하나라도 걸리면 설치 파일을 만들지 않는다).

멀쩡한 앱을 문제로 세면 릴리스가 막히고, 문제를 놓치면 깨진 앱이 나간다. 2026-12-29 에 멀쩡한 앱을 문제로 세던 것을 고치며
예외를 넣었다 (끊긴 연결의 기록 · 늦게 그려진 화면) — 그 예외가 진짜 문제까지 빼지 않는지 본다.
브라우저도 서버도 띄우지 않는다 — 화면을 실제로 여는 것은 맥 자동 검사와 릴리스가 한다."""
import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402

_spec = importlib.util.spec_from_file_location("check_screens", C.PROJECT_ROOT / "desktop" / "check_screens.py")
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)

# 화면을 닫을 때 받던 응답이 끊기면 Windows 의 서버 기록에 남는 덩어리 — 서버가 잘못한 것이 아니다
DROPPED = r"""Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)
handle: <Handle _ProactorBasePipeTransport._call_connection_lost(None)>
Traceback (most recent call last):
  File "C:\Python312\Lib\asyncio\events.py", line 88, in _run
    self._context.run(self._callback, *self._args)
  File "C:\Python312\Lib\asyncio\proactor_events.py", line 165, in _call_connection_lost
    self._sock.shutdown(socket.SHUT_RDWR)
ConnectionResetError: [WinError 10054] 현재 연결은 원격 호스트에 의해 강제로 끊겼습니다""".splitlines()
BROKEN = r"""ERROR:    Exception in ASGI application
Traceback (most recent call last):
  File "uvicorn\protocols\http\h11_impl.py", line 411, in run_asgi
  File "C:\app\bachelor\api.py", line 231, in notifications
    rows = store.connect()
sqlite3.DatabaseError: file is not a database""".splitlines()
IN_OUR_CODE = r"""ERROR:    Exception in ASGI application
Traceback (most recent call last):
  File "C:\app\eclass\client.py", line 40, in fetch
    return session.get(url)
ConnectionResetError: [WinError 10054] 현재 연결은 원격 호스트에 의해 강제로 끊겼습니다""".splitlines()


def _server_errors(log: list[str]) -> int:
    return len([i for i, line in enumerate(log) if line.startswith("Traceback") and not cs.hung_up(log, i)])


@pytest.mark.parametrize("log, counted", [
    (DROPPED, 0),
    ([*DROPPED[:-1], "ConnectionAbortedError: [WinError 10053] An established connection was aborted"], 0),
    (DROPPED + DROPPED + ["INFO:     Shutting down"], 0),
    (BROKEN, 1),                                                             # 자료 파일이 깨져 500 을 낸 것
    (IN_OUR_CODE, 1),                                                        # 같은 오류라도 우리 코드에서 난 것은 센다
    ([*DROPPED[:-1], "ValueError: closing went wrong"], 1),                  # 같은 자리에서 난 다른 오류
    (DROPPED + BROKEN + DROPPED, 1),
    (BROKEN + DROPPED, 1),
    (DROPPED[2:], 1),                                                        # 앞줄이 없으면 무엇이 낸 것인지 모른다 — 센다
])
def test_only_a_dropped_connection_is_not_a_server_error(log, counted):
    assert _server_errors(log) == counted


class Page:
    """그려지는 데 시간이 걸리는 화면 — 잴 때마다 다음 글자 수를 돌려준다."""

    def __init__(self, *texts: int) -> None:
        self.texts, self.waited = list(texts), []

    def goto(self, url, **kw) -> None:
        pass

    def wait_for_timeout(self, ms: int) -> None:
        self.waited.append(ms)

    def evaluate(self, js: str) -> dict:
        return {"over": 0, "wide": [], "title": "", "stopped": False, "text": self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]}


def test_a_late_screen_is_measured_again_before_it_counts_as_empty():
    late = Page(28, 575)                                                     # 처음 잴 때는 머리줄뿐, 그 뒤에 본문이 그려진다
    m, found = cs.check(late, "http://127.0.0.1:1/", [], 1200)
    assert (m["text"], found, len(late.waited)) == (575, [], 2)
    ready = Page(575)
    assert cs.check(ready, "http://127.0.0.1:1/", [], 1200)[1] == [] and ready.waited == [1200]      # 그려진 화면은 더 기다리지 않는다
    assert cs.check(Page(28), "http://127.0.0.1:1/", [], 1200)[1] == ["화면이 비어 있음 (글자 28개)"]   # 끝내 빈 화면은 건다
    assert cs.check(Page(575), "http://127.0.0.1:1/", ["500 /api/x", "500 /api/x"], 1200)[1] == ["500 /api/x"]


def test_the_app_is_started_by_its_full_path(monkeypatch, tmp_path):
    """릴리스는 --app 을 'desktop/sidecar/…/univus-backend.exe' 로 준다 — Windows 는 슬래시로 적은 상대 경로의 실행 파일을 찾지 못한다."""
    started = []

    class Popen:
        stdout = [b'UNIVUS_READY {"launchUrl": "http://127.0.0.1:1/desktop/launch?code=x"}\n']
        stderr = []

        def __init__(self, cmd, **kw) -> None:
            started.append(cmd)

    monkeypatch.setattr(cs.subprocess, "Popen", Popen)
    srv = cs.Server("desktop/sidecar/dist/univus-backend/univus-backend.exe", str(tmp_path), tmp_path / "server.log")
    assert Path(started[0][0]).is_absolute() and Path(started[0][0]).name == "univus-backend.exe"
    assert srv.launch.endswith("/desktop/launch?code=x")
