"""C0 osenv — OS 분기 (python -m pytest C0_Platform_agent/tests -q)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import osenv  # noqa: E402


def test_venv_python_windows(monkeypatch):
    monkeypatch.setattr(osenv, "IS_WINDOWS", True)
    assert osenv.venv_python("x/.venv") == Path("x/.venv/Scripts/python.exe")


def test_venv_python_posix(monkeypatch):
    monkeypatch.setattr(osenv, "IS_WINDOWS", False)
    assert osenv.venv_python(Path("x/.venv")) == Path("x/.venv/bin/python")


def test_task_launcher_is_the_app_above_the_bundle(monkeypatch, tmp_path):
    """Windows 설치본의 예약 실행은 콘솔이 없는 앱 실행 파일을 부른다 (터미널 창이 뜨지 않게) — 사이드카 폴더의 바로 위에 있다."""
    bundle = tmp_path / "Uni Vus" / "sidecar"               # 빈칸이 든 경로 (사용자 이름)
    bundle.mkdir(parents=True)
    monkeypatch.setattr(osenv, "IS_WINDOWS", True)
    monkeypatch.setattr(osenv, "FROZEN", True)
    monkeypatch.setattr(osenv.sys, "executable", str(bundle / "univus-backend.exe"))
    assert osenv.task_launcher() is None                    # 묶음만 따로 띄운 때 — 앱 실행 파일이 옆에 없다
    app = bundle.parent / osenv.APP_EXE
    app.write_bytes(b"")
    assert osenv.task_launcher() == app
    monkeypatch.setattr(osenv, "FROZEN", False)
    assert osenv.task_launcher() is None                    # 개발 모드 — python 옆에 같은 이름이 있어도 앱이 아니다
    monkeypatch.setattr(osenv, "FROZEN", True)
    monkeypatch.setattr(osenv, "IS_WINDOWS", False)
    assert osenv.task_launcher() is None                    # 맥은 launchd 가 사이드카를 바로 부른다 (터미널 창이 없다)


def test_pid_alive_self():
    assert osenv.pid_alive(os.getpid())                     # 이 테스트를 돌리는 python


def test_pid_alive_windows_does_not_start_a_program(monkeypatch):
    """상태를 물을 때마다 불린다 — 프로그램(tasklist)을 띄우지 않고 답하고, 끝난 프로세스·남의 프로그램은 세지 않는다."""
    if not osenv.IS_WINDOWS:
        return
    import subprocess
    p = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    other = subprocess.Popen(["cmd", "/c", "set /p x="], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    try:
        monkeypatch.setattr(osenv.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("프로그램을 띄웠다")))
        assert osenv.pid_alive(p.pid)
        assert not osenv.pid_alive(other.pid)               # 살아 있지만 python 이 아니다 — 재사용된 번호
    finally:
        p.communicate(b"\n")
        other.communicate(b"\n")
    assert not osenv.pid_alive(p.pid)                       # 끝났지만 p 가 아직 핸들을 쥐고 있다


def test_pid_alive_windows_falls_back_to_tasklist(monkeypatch):
    """열지 못하는 프로세스(권한)는 예전처럼 tasklist 로 이름을 본다."""
    if not osenv.IS_WINDOWS:
        return
    from types import SimpleNamespace
    monkeypatch.setattr(osenv, "_windows_name", lambda pid: None)
    monkeypatch.setattr(osenv.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout='"python.exe","4242","Console","1","9,000 K"'))
    assert osenv.pid_alive(4242)
    monkeypatch.setattr(osenv.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout='"svchost.exe","4242","Services","0","9,000 K"'))
    assert not osenv.pid_alive(4242)


def test_pid_alive_other_users_pid_is_not_ours(monkeypatch):
    if osenv.IS_WINDOWS:
        return
    def eperm(pid, sig):
        raise PermissionError
    monkeypatch.setattr(osenv.os, "kill", eperm)
    assert not osenv.pid_alive(1)                           # 재부팅 뒤 남의 프로세스가 같은 pid → 남은 잠금은 죽은 것


def test_pid_alive_dead():
    assert not osenv.pid_alive(2 ** 22 + 12345)             # 쓰이지 않을 pid


def test_rotate_log(tmp_path):
    log = tmp_path / "sync.log"
    osenv.rotate_log(log, limit=10)                         # 아직 없으면 아무 일도 없다
    log.write_bytes(b"x" * 11)
    osenv.rotate_log(log, limit=10)
    assert not log.exists() and (tmp_path / "sync.log.1").read_bytes() == b"x" * 11
    log.write_bytes(b"y" * 5)
    osenv.rotate_log(log, limit=10)                         # 작으면 그대로
    assert log.read_bytes() == b"y" * 5
    log.write_bytes(b"z" * 12)
    osenv.rotate_log(log, limit=10)                         # 앞서 접어 둔 것은 새것으로 바뀐다 — 하나만 남는다
    assert (tmp_path / "sync.log.1").read_bytes() == b"z" * 12


def _as_mac(monkeypatch, comm, frozen=False, exe="/usr/bin/python3"):
    """맥처럼 — 살아 있는 pid 이고 ps 가 comm 을 돌려준다. 부른 ps 명령을 담는 목록을 돌려준다."""
    from types import SimpleNamespace
    calls = []

    def ps(cmd, **kw):
        calls.append(cmd)
        if comm is None:
            raise FileNotFoundError("ps")
        return SimpleNamespace(stdout=comm + "\n")
    monkeypatch.setattr(osenv, "IS_WINDOWS", False)
    monkeypatch.setattr(osenv, "FROZEN", frozen)
    monkeypatch.setattr(osenv.sys, "executable", exe)
    monkeypatch.setattr(osenv.os, "kill", lambda pid, sig: None)
    monkeypatch.setattr(osenv.subprocess, "run", ps)
    return calls


def test_pid_alive_mac_checks_the_name(monkeypatch):
    """재부팅 뒤 그 번호를 내 다른 앱이 쓰고 있으면 남은 잠금은 죽은 것이다."""
    _as_mac(monkeypatch, "/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder")
    assert not osenv.pid_alive(501)
    _as_mac(monkeypatch, "/Library/Frameworks/Python.framework/Versions/3.12/Resources/Python.app/Contents/MacOS/Python")
    assert osenv.pid_alive(501)
    _as_mac(monkeypatch, "")                                # 그 사이 끝났다
    assert not osenv.pid_alive(501)
    _as_mac(monkeypatch, None)                              # ps 를 못 부르면 예전처럼 살아 있다고 본다
    assert osenv.pid_alive(501)


def test_pid_alive_mac_frozen_app_and_long_path(monkeypatch):
    app = "/Applications/UnivUs.app/Contents/Resources/univus-backend/univus-backend"
    calls = _as_mac(monkeypatch, app, frozen=True, exe=app)
    assert osenv.pid_alive(501)
    assert "-ww" in calls[0]                                # 빼면 맥의 ps 가 79글자에서 잘라 이름을 못 알아본다
    _as_mac(monkeypatch, app, frozen=False)
    assert not osenv.pid_alive(501)                         # 개발 모드에서 설치된 앱의 프로세스는 남이다


def _exists(pid):
    """프로세스가 있는가 — pid_alive 는 python 만 세므로 sleep 을 볼 때는 이것을 쓴다."""
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _wait_dead(pid, secs=3.0):
    import time
    end = time.time() + secs
    while time.time() < end and _exists(pid):
        time.sleep(0.05)
    return not _exists(pid)


def test_run_group_timeout_kills_grandchild(tmp_path):
    """시간 초과면 자식만이 아니라 손자(Chromium 같은)까지 그룹째 끈다 — subprocess.run 은 손자를 남겼다."""
    if osenv.IS_WINDOWS:
        return
    import subprocess
    import pytest
    f = tmp_path / "pid"
    with pytest.raises(subprocess.TimeoutExpired):
        osenv.run_group(["sh", "-c", f"sleep 30 & echo $! > {f}; wait"], 1)
    assert _wait_dead(int(f.read_text()))


def test_kill_children_stops_running_group(tmp_path):
    """사이드카 종료(kill_children) 때 아직 도는 자식 그룹을 끈다 — 기다리던 run_group 도 곧바로 돌아온다."""
    if osenv.IS_WINDOWS:
        return
    import threading
    import time
    f = tmp_path / "pid"
    codes = []
    t = threading.Thread(target=lambda: codes.append(
        osenv.run_group(["sh", "-c", f"sleep 30 & echo $! > {f}; wait"], 60)))
    t.start()
    end = time.time() + 5
    while time.time() < end and not (f.exists() and f.read_text().strip()):
        time.sleep(0.05)
    osenv.kill_children()
    osenv.kill_children()                                   # 여러 번 불러도 된다
    t.join(5)
    assert not t.is_alive() and codes and codes[0] != 0
    assert _wait_dead(int(f.read_text()))
