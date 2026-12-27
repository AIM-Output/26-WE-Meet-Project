"""desktop.py 견고화 — 미리 bind 한 포트 · 지난번 포트 다시 쓰기 · stdin 닫힘 때 자식 정리를 먼저."""
import io
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import desktop  # noqa: E402


def test_bound_socket_keeps_port_reserved():
    s = desktop._bound_socket()
    try:
        port = s.getsockname()[1]
        other = socket.socket()
        try:
            other.bind(("127.0.0.1", port))
            raise AssertionError("포트가 비어 있었다 — 다른 프로세스가 가로챌 수 있다")
        except OSError:
            pass
        finally:
            other.close()
    finally:
        s.close()


def _port(root):
    s = desktop._app_socket(root)
    return s, s.getsockname()[1]


def test_app_port_is_remembered(tmp_path):
    """같은 주소로 다시 떠야 화면이 기억한 보기·정렬(창의 localStorage)이 남는다."""
    s, first = _port(tmp_path)
    s.close()
    assert first in desktop.PORT_RANGE
    for _ in range(3):
        s, port = _port(tmp_path)
        s.close()
        assert port == first
    assert (tmp_path / desktop.PORT_NOTE).read_text(encoding="utf-8").split() == [str(first)]


def test_busy_port_falls_back_and_comes_home(tmp_path):
    """지난번 포트를 남이 쓰고 있어도 앱은 뜬다 — 다음에도 같은 대신 포트를, 비면 처음 포트를 쓴다."""
    holder, first = _port(tmp_path)
    s, second = _port(tmp_path)
    s.close()
    assert second != first
    s, again = _port(tmp_path)
    s.close()
    assert again == second                               # 처음 것이 계속 막혀 있어도 매번 바뀌지 않는다
    holder.close()
    s, home = _port(tmp_path)
    s.close()
    assert home == first


def test_broken_port_note_is_ignored(tmp_path):
    note = tmp_path / desktop.PORT_NOTE
    for junk in (b"abc 0 80 99999 -5", b"\xff\xfe\x00", b""):
        note.write_bytes(junk)
        s, port = _port(tmp_path)
        s.close()
        assert port in desktop.PORT_RANGE and note.read_text(encoding="utf-8").split() == [str(port)]
    note.unlink()
    note.mkdir()                                         # 읽지도 쓰지도 못하는 자리
    s, port = _port(tmp_path)
    s.close()
    assert port


def test_port_note_does_not_grow(tmp_path):
    held = []
    for _ in range(desktop.PORT_KEEP + 2):
        held.append(_port(tmp_path)[0])
    for s in held:
        s.close()
    assert len((tmp_path / desktop.PORT_NOTE).read_text(encoding="utf-8").split()) == desktop.PORT_KEEP


def test_port_can_be_taken_again_right_after_the_server_stops():
    """서버가 먼저 끊은 연결이 남아 있어도(TIME_WAIT) 바로 다시 띄울 수 있어야 한다 — 맥은 SO_REUSEADDR 가 없으면 30초쯤 막힌다."""
    s = desktop._bound_socket()
    port = s.getsockname()[1]
    s.listen(1)
    client = socket.create_connection(("127.0.0.1", port), timeout=5)
    conn, _ = s.accept()
    conn.close()
    s.close()
    try:
        desktop._bound_socket(port).close()
    finally:
        client.close()


def test_stdin_close_kills_children_before_exit(monkeypatch):
    order = []

    class Server:
        def __setattr__(self, k, v):
            order.append(k)

    monkeypatch.setattr(desktop.osenv, "kill_children", lambda: order.append("kill"), raising=False)
    desktop._exit_with_stdin(Server(), io.BytesIO(b""))
    assert order == ["kill", "should_exit"]
