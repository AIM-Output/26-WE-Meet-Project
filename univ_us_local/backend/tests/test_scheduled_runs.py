"""예약 실행(Windows 작업 스케줄러)이 터미널 창 없이 도는 길 — 이름이나 자리가 한 곳이라도 어긋나면 말없이 깨진다 (2026-12-28).

    작업 스케줄러 ─→ UnivUs.exe --run-module <모듈> tick --log <기록 파일>     콘솔이 없는 앱 실행 파일 (desktop/src-tauri/src/main.rs)
                       └→ sidecar/univus-backend.exe --run-module …           창 없이 띄운다 — backend/desktop.py 가 모듈을 돌린다

0.3.2 까지는 숨긴 powershell 로 수집기를 불렀다. Windows 11 에서는 그 터미널 창이 숨겨지지 않아 수집 내내 화면에 떠 있었다.
여기서는 실행 파일을 만들지도 작업을 등록하지도 않는다 — 글자를 맞춰 보고, 등록 스크립트는 가짜 등록 함수로 돌린다(Windows 에서만).
기능 쪽(무엇을 넘기는가 · 앞 버전의 등록을 알아보고 바꾸는가)은 F1·F6 의 tests/test_tasks_windows.py 가 본다."""
import inspect
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402

sys.path.insert(0, str(C.PROJECT_ROOT / "C0_Platform_agent"))

import osenv  # noqa: E402

TAURI = C.PROJECT_ROOT / "desktop" / "src-tauri"
SIDECAR = C.PROJECT_ROOT / "desktop" / "sidecar"
FEATURES = {"bachelor": C.F1_AGENT_DIR, "eclass": C.F6_AGENT_DIR}      # 수집 모듈 → 기능 폴더 (register-task.ps1 이 있는 곳)


def test_names_and_places_agree():
    conf = json.loads((TAURI / "tauri.conf.json").read_text(encoding="utf-8"))
    rust = (TAURI / "src" / "main.rs").read_text(encoding="utf-8")
    spec = (SIDECAR / "univus-backend.spec").read_text(encoding="utf-8")
    assert osenv.APP_EXE == conf["mainBinaryName"] + ".exe"                  # 기능이 찾는 이름 = 설치되는 앱 실행 파일
    (_, dest), = conf["bundle"]["resources"].items()
    name, = set(re.findall(r'\bname="([^"]+)"', spec))
    assert f'dir.join("{dest.rstrip("/")}").join("{name}.exe")' in rust     # 앱 실행 파일이 찾는 수집기 자리 = 설치되는 자리 (기능은 그 위 폴더에서 앱을 찾는다)

    assert 'const RUN_MODULE_ARG: &str = "--run-module";' in rust           # 앱 실행 파일 → 수집기 → 모듈, 셋이 같은 인자를 쓴다
    assert 'argv[:1] == ["--run-module"]' in (C.ROOT / "backend" / "desktop.py").read_text(encoding="utf-8")
    for module, folder in FEATURES.items():
        script = (folder / "register-task.ps1").read_text(encoding="utf-8-sig")
        assert f'-Argument "--run-module {module} tick --log `"$Log`""' in script
        assert '"tick"' in (folder / module / "__main__.py").read_text(encoding="utf-8")

    assert '#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]' in rust      # 콘솔이 없는 프로그램이어야 창이 생기지 않는다
    main = rust[rust.index("\nfn main() {"):]
    assert main.index("run_module_if_asked();") < main.index("tauri::Builder::default()")    # '한 번만 실행'보다 앞 — 앱이 켜져 있어도 수집이 돈다
    launcher = rust[rust.index("fn run_module_if_asked()"):rust.index("fn tie_to_this_process(")]
    assert ".creation_flags(0x0800_0000)" in launcher                        # 수집기도 창 없이 (CREATE_NO_WINDOW)
    assert "current_dir" not in launcher                                     # 작업이 정해 준 기능 폴더 그대로 — 수집기가 거기서 모듈을 찾는다
    assert "tie_to_this_process(&child);" in launcher                        # 앱 실행 파일이 끝나면 수집기도 끝난다 (설치 프로그램 · 작업 끝내기)


# ---------------------------------------------------------------- 등록 스크립트가 만드는 작업 (Windows)

TASK = "UnivUs-Test-Scheduled-Run"                # 가짜가 듣지 않더라도 진짜 작업 이름은 건드리지 않게
NOBODY = "univus-test-no-such-user"               # 〃 — 없는 사용자로는 진짜 등록이 되지 않는다
COMMAND = "& 'C:\\py 3\\python.exe' -X utf8 -m {module} tick --log 'C:\\x y\\sync.log'"      # 개발 모드가 넘기는 모양

# 진짜 작업 스케줄러 모듈을 먼저 들이고, 등록 · 조회 · 삭제만 가짜로 덮는다(가까운 범위의 함수가 이긴다). 덮이지 않았으면 아무것도 돌리지 않는다.
PROBE = r"""
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Import-Module ScheduledTasks
$global:last = $null
& {
  function Get-ScheduledTask { [CmdletBinding()] param([string]$TaskName) }
  function Unregister-ScheduledTask { [CmdletBinding()] param([string]$TaskName, [switch]$Confirm) }
  function Register-ScheduledTask {
    [CmdletBinding()] param([string]$TaskName, $Action, $Trigger, $Settings, [string]$User, [switch]$Force, [string]$Description)
    $global:last = [ordered]@{ name = $TaskName; execute = $Action.Execute; arguments = $Action.Arguments; dir = $Action.WorkingDirectory
                               triggers = @($Trigger).Count; limit = [string]$Settings.ExecutionTimeLimit; instances = [string]$Settings.MultipleInstances }
  }
  foreach ($n in "Get-ScheduledTask", "Unregister-ScheduledTask", "Register-ScheduledTask") {
    if ((Get-Command $n).Module) { throw "the real $n would run" }
  }
  $out = @()
  foreach ($case in $cases) {
    $global:last = $null; $err = $null; $p = $case.params
    try { & $case.script @p | Out-Null } catch { $err = $_.Exception.Message }
    $out += [ordered]@{ key = $case.key; registered = $global:last; error = $err }
  }
  "RESULT " + (ConvertTo-Json -InputObject $out -Depth 5 -Compress)
}
"""


def _ps(value) -> str:
    """파이썬 값을 PowerShell 글자로 — 숫자 · 목록 · 작은따옴표 글자열."""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "@(" + ", ".join(_ps(v) for v in value) + ")"
    return "'" + str(value).replace("'", "''") + "'"


@pytest.fixture(scope="module")
def registered(tmp_path_factory):
    """두 등록 스크립트를 경우마다 돌려 본 결과 {"<모듈>:<경우>": {registered, error}} 와 넘긴 앱 실행 파일 · 기록 파일 자리."""
    if sys.platform != "win32":
        pytest.skip("Windows 작업 스케줄러의 등록 스크립트")
    tmp = tmp_path_factory.mktemp("tasks")
    launcher = tmp / "홍 길동's PC" / "UnivUs" / "UnivUs.exe"               # 빈칸 · 한글 · 작은따옴표가 든 사용자 폴더
    log = launcher.parent.parent / "자료" / "state" / "sync.log"
    cases = []
    for module, folder in FEATURES.items():
        base = {"TaskName": TASK, **({"IntervalHours": 6, "LegacyTaskNames": [TASK + "-Old"]} if module == "eclass" else {"At": ["08:00"]})}
        for key, extra in (("launcher", {"Launcher": launcher, "Log": log}), ("command", {"Command": COMMAND.format(module=module)}),
                           ("nothing", {}), ("no-log", {"Launcher": launcher})):
            params = "; ".join(f"{k} = {_ps(v)}" for k, v in {**base, **extra}.items())
            cases.append(f"  @{{ key = {_ps(f'{module}:{key}')}; script = {_ps(folder / 'register-task.ps1')}; params = @{{ {params} }} }}")
    probe = tmp / "probe.ps1"
    probe.write_text("$cases = @(\n" + ",\n".join(cases) + "\n)\n" + PROBE, encoding="utf-8-sig")     # BOM 이 없으면 한글 경로가 깨진다
    env = {**os.environ, "USERNAME": NOBODY, "F6_STATE_DIR": str(tmp / "state")}                       # 주기를 적는 설정 파일도 임시 폴더에
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe)],
                       capture_output=True, timeout=180, env=env)
    out = p.stdout.decode("utf-8", "replace")
    line = next((x for x in out.splitlines() if x.startswith("RESULT ")), None)
    assert line, (p.returncode, out[-2000:], p.stderr.decode("utf-8", "replace")[-2000:])
    return {r["key"]: r for r in json.loads(line[7:])}, str(launcher), str(log)


def _argv(command_line: str) -> list[str]:
    """Windows 가 프로그램에 넘기는 인자 목록 — 작업 스케줄러가 '실행 파일 인자'로 띄울 때 앱 실행 파일이 받는 것."""
    import ctypes
    from ctypes import wintypes
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.argtypes, split.restype = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)], ctypes.POINTER(wintypes.LPWSTR)
    n = ctypes.c_int()
    items = split(command_line, ctypes.byref(n))
    try:
        return [items[i] for i in range(n.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(items)


@pytest.mark.parametrize("module", FEATURES)
def test_register_script_calls_the_app_executable(registered, module):
    """설치된 앱이 켠 예약 실행 — 작업 스케줄러가 부르는 것은 앱 실행 파일 하나다 (powershell 도 수집기도 아니다)."""
    results, launcher, log = registered
    r = results[f"{module}:launcher"]
    assert r["error"] is None, r["error"]
    task = r["registered"]
    assert task["name"] == TASK and task["execute"] == f'"{launcher}"'
    assert _argv(f'{task["execute"]} {task["arguments"]}') == [launcher, "--run-module", module, "tick", "--log", log]
    assert Path(task["dir"]) == FEATURES[module]                             # 수집기가 모듈을 찾는 폴더
    assert task["limit"] == "PT2H" and task["instances"] == "IgnoreNew"      # 두 시간 제한 · 겹치면 새 실행은 무시 — 앱 실행 파일이 수집이 끝날 때까지 기다려야 듣는다
    assert task["triggers"] == (5 if module == "eclass" else 2)              # 6시간마다 네 번(또는 하루 한 번) + 로그인할 때


@pytest.mark.parametrize("module", FEATURES)
def test_register_script_keeps_the_way_without_the_app(registered, module):
    """설치하지 않고 돌릴 때(개발)는 앱 실행 파일이 없다 — 예전처럼 숨긴 powershell 이 부른다."""
    r = registered[0][f"{module}:command"]
    assert r["error"] is None, r["error"]
    task = r["registered"]
    assert task["execute"] == "powershell.exe" and "-WindowStyle Hidden" in task["arguments"]
    assert task["arguments"].endswith(f'-Command "{COMMAND.format(module=module)}"')


@pytest.mark.parametrize("module", FEATURES)
@pytest.mark.parametrize("case", ["nothing", "no-log"])
def test_register_script_refuses_without_something_to_run(registered, module, case):
    r = registered[0][f"{module}:{case}"]
    assert r["registered"] is None and "-Launcher" in (r["error"] or "")


# ---------------------------------------------------------------- 앱을 올린 뒤 처음 켤 때

def test_startup_moves_old_registrations_without_holding_the_server(monkeypatch, capsys):
    """앞 버전이 등록해 둔 예약 실행을 서버가 뜰 때 바꾼다 — 따로 돌고(등록 상태를 읽는 데 몇 초), 하나가 안 돼도 다음 것은 한다."""
    from app import main
    gate, order = threading.Event(), []

    def eclass():
        gate.wait(10)
        order.append("eclass")
        raise RuntimeError("등록 상태를 읽지 못함")

    def academic():
        order.append("academic")
        return {"ok": True, "output": "등록 완료"}

    monkeypatch.setattr(main.eclass_data, "upgrade_task", eclass)
    monkeypatch.setattr(main.academic, "upgrade_task", academic)
    thread = main._upgrade_tasks()
    assert order == []                                                       # 기다리지 않고 돌아왔다
    gate.set()
    thread.join(10)
    assert order == ["eclass", "academic"]
    err = capsys.readouterr().err
    assert "RuntimeError: 등록 상태를 읽지 못함" in err
    line = next(x for x in err.splitlines() if "다시 등록" in x)             # 기록 파일의 다른 줄처럼 시각으로 시작하는 한 줄
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d desktop: 학사일정 예약 실행을 창 없는 방식으로 다시 등록 — 됨", line)
    assert "_upgrade_tasks" in inspect.getsource(main.lifespan)              # 서버가 뜰 때 부른다
