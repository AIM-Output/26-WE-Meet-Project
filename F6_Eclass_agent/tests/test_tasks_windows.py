"""Windows 예약 실행 — 설치된 앱은 콘솔이 없는 앱 실행 파일(UnivUs.exe)을 거쳐 수집기를 띄운다 (2026-12-28).

작업 스케줄러가 콘솔 프로그램(수집기 · powershell)을 바로 부르면 Windows 가 콘솔 창을 만든다. Windows 11 에서는 그것이 터미널 창이고
`-WindowStyle Hidden` 으로도 숨겨지지 않아 수집 내내 화면에 떠 있었다. 앞 버전이 그렇게 등록해 둔 것은 앱을 올린 뒤 처음 켤 때 바꾼다.
작업 스케줄러는 건드리지 않는다 — PowerShell 호출은 가짜다. 등록 스크립트가 만드는 작업은 backend/tests/test_scheduled_runs.py 가 본다."""
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

ELSEWHERE = r"D:\예전 자리\UnivUs\sidecar\univus-backend.exe"       # 다른 폴더에 깔았던 앱


def old_way(exe, log) -> str:
    """0.3.2 까지 등록한 모양 — 숨긴 powershell 이 수집기를 부른다 (task_info 가 읽는 "실행 파일 인자")."""
    return f"powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command \"& '{exe}' --run-module eclass tick --log '{log}'\""


def new_way(app, log) -> str:
    return f'"{app}" --run-module eclass tick --log "{log}"'


@pytest.fixture
def win(monkeypatch, tmp_path, state):
    """설치된 Windows 앱처럼 — <설치 폴더>/sidecar/univus-backend.exe 로 돌고 그 위에 앱 실행 파일이 있다.
    등록된 작업은 tasks(이름 → "실행 파일 인자")로 흉내 내고, 부른 PowerShell 명령은 calls 에 담긴다."""
    from eclass import config as C, jobs
    import osenv
    bundle = tmp_path / "Uni Vus" / "sidecar"                      # 빈칸이 든 경로 (사용자 이름)
    bundle.mkdir(parents=True)
    w = SimpleNamespace(jobs=jobs, C=C, exe=bundle / "univus-backend.exe", app=bundle.parent / osenv.APP_EXE, tasks={}, calls=[])
    w.app.write_bytes(b"")

    def run(cmd, **kw):
        w.calls.append(cmd)
        if "-File" in cmd:                                         # register-task.ps1
            return subprocess.CompletedProcess(cmd, 0, "등록 완료".encode(), b"")
        found = [{"name": n, "state": "Ready", "args": a, "next": None, "last": None, "result": 0} for n, a in w.tasks.items()]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(found).encode(), b"")

    monkeypatch.delenv("F6_TASKS", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(osenv, "IS_WINDOWS", True)
    monkeypatch.setattr(osenv, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", str(w.exe))
    monkeypatch.setattr(jobs.subprocess, "run", run)
    jobs._task_cache.update(at=0.0, value=None)
    yield w
    jobs._task_cache.update(at=0.0, value=None)


def registrations(w) -> list[list[str]]:
    return [c for c in w.calls if "-File" in c]


def test_installed_app_registers_through_the_app_executable(win):
    """앱 실행 파일과 기록 파일의 자리만 넘긴다 — 무엇을 부를지는 register-task.ps1 이 짠다."""
    assert win.jobs._task_args() == ["-Launcher", str(win.app), "-Log", str(win.C.LOG_FILE)]
    assert win.jobs.register_task(6)["ok"]
    cmd, = registrations(win)
    assert cmd[cmd.index("-File") + 1:] == [str(win.C.ROOT / "register-task.ps1"), "-IntervalHours", "6",
                                            "-Launcher", str(win.app), "-Log", str(win.C.LOG_FILE)]


def test_without_the_app_executable_it_falls_back(win):
    """묶음만 따로 띄운 때(옆에 앱 실행 파일이 없다) — 예전처럼 숨긴 powershell 로 수집기를 부른다."""
    win.app.unlink()
    args = win.jobs._task_args()
    assert args[0] == "-Command" and args[1].startswith(f"& '{win.exe}' --run-module eclass tick --log ")


def test_task_info_tells_the_old_way_from_the_new(win):
    jobs, C = win.jobs, win.C
    win.tasks[C.TASK_NAME] = old_way(win.exe, C.LOG_FILE)
    info = jobs.task_info(force=True)
    assert info["registered"] and info["pathOk"] is True and info["windowless"] is False     # 앞 버전이 등록한 것 — 이 앱의 것이 맞고, 창이 뜬다
    win.tasks[C.TASK_NAME] = new_way(str(win.app).upper(), C.LOG_FILE)                          # Windows 는 경로의 대소문자를 가리지 않는다
    info = jobs.task_info(force=True)
    assert info["pathOk"] is True and info["windowless"] is True
    win.tasks[C.TASK_NAME] = old_way(ELSEWHERE, C.LOG_FILE)
    info = jobs.task_info(force=True)
    assert info["pathOk"] is False and info["windowless"] is False                               # 화면이 '다시 등록'을 권한다
    win.app.unlink()
    win.tasks[C.TASK_NAME] = old_way(win.exe, C.LOG_FILE)
    info = jobs.task_info(force=True)
    assert info["pathOk"] is True and info["windowless"] is None                                 # 창 없는 방식을 쓸 수 없는 실행 — 바꿀 것이 없다


def test_upgrade_moves_what_the_previous_version_registered(win):
    """앱을 올린 뒤 처음 켤 때 — 켜 둔 예약 실행을 같은 주기로, 창 없는 방식으로 다시 등록한다."""
    from eclass import runs as R
    R.save_settings(intervalHours=6)
    win.tasks[win.C.TASK_NAME] = old_way(win.exe, win.C.LOG_FILE)
    res = win.jobs.upgrade_task()
    assert res and res["ok"]
    cmd, = registrations(win)
    assert cmd[cmd.index("-IntervalHours") + 1] == "6" and "-Command" not in cmd
    assert cmd[-4:] == ["-Launcher", str(win.app), "-Log", str(win.C.LOG_FILE)]


@pytest.mark.parametrize("case", ["off", "already-new", "other-folder", "no-app-exe", "tasks-off", "mac"])
def test_upgrade_leaves_everything_else_alone(win, monkeypatch, case):
    """꺼 둔 것을 켜지 않고, 이미 바뀐 것 · 다른 폴더의 앱이 등록한 것 · 창 없는 방식을 쓸 수 없는 실행은 건드리지 않는다."""
    C = win.C
    if case == "already-new":
        win.tasks[C.TASK_NAME] = new_way(win.app, C.LOG_FILE)
    elif case == "other-folder":
        win.tasks[C.TASK_NAME] = old_way(ELSEWHERE, C.LOG_FILE)
    elif case != "off":
        win.tasks[C.TASK_NAME] = old_way(win.exe, C.LOG_FILE)
    if case == "no-app-exe":
        win.app.unlink()
    if case == "tasks-off":
        monkeypatch.setenv("F6_TASKS", "off")                      # 개발 모드 · 격리 서버
    if case == "mac":
        monkeypatch.setattr(sys, "platform", "darwin")
    assert win.jobs.upgrade_task() is None
    assert registrations(win) == []
    if case in ("no-app-exe", "tasks-off", "mac"):
        assert win.calls == []                                     # 등록 상태를 읽지도 않는다 (PowerShell 은 1~2초 걸린다)
