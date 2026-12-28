"""C0 OS 공통 계층 — Windows·macOS(·리눅스)에서 달라지는 것만 여기 모은다. 표준 라이브러리만.

기능 폴더는 OS 를 직접 묻지 않고 이 함수를 부른다 (WE-Meet_데스크톱앱_맥지원_계획.md 3·6절).

    venv_python(dir)   가상환경 안의 python   Windows .venv\\Scripts\\python.exe / 그 외 .venv/bin/python
    pid_alive(pid)     그 pid 가 살아 있는 python 프로세스인가   Windows OpenProcess(안 되면 tasklist) / 그 외 os.kill(pid, 0) + ps 로 이름
    process_path(pid)  그 pid 의 실행 파일 경로 (맥·리눅스 — ps)
    NO_WINDOW          subprocess creationflags — Windows 는 콘솔 창을 띄우지 않고, 그 외는 0
    rotate_log(path)   기록 파일이 커졌으면 <이름>.1 로 접어 둔다 (수집·서버를 시작할 때)
    run_group(cmd, timeout, **kw)   자식을 새 프로세스 그룹으로 띄워 기다림 — 시간 초과·kill_children()(사이드카 종료) 때 그룹째 끈다
    venv.ensure(...)   가상환경 만들기·패키지·Chromium (osenv/venv.py — 사이드카 빌드·개발용 desktop/sidecar/.venv)

기능마다 .venv 를 두지 않는다 — 데스크톱 앱(PyInstaller 로 묶은 실행 파일 하나 — FROZEN)이든 개발 모드(desktop/sidecar/.venv
의 python 으로 desktop.py)든, 자식 프로세스(수집기·로그인 창·예약 실행)는 **지금 도는 python 을 다른 모드로** 띄운다.
    FROZEN                    묶인 실행 파일로 도는 중인가
    module_cmd(mod, *args)    <python> -X utf8 -m mod … / 묶였으면 <실행 파일> --run-module mod … (univ_us_local/backend/desktop.py)
    task_launcher()           Windows 예약 실행이 부를 창 없는 실행 파일 — 설치된 앱의 UnivUs.exe (register-task.ps1 -Launcher). 없으면 None
    task_command(mod, *args)  그것이 없을 때(개발 모드)의 작업 스케줄러용 PowerShell 명령 (register-task.ps1 -Command)
    browsers_dir()            Playwright Chromium 자리 — PLAYWRIGHT_BROWSERS_PATH(앱 데이터 폴더) 또는 지금 python 의 venv/pw-browsers
    appdata                   앱 데이터 폴더 (osenv/appdata.py)

빌려 쓰는 법 (다른 기능 폴더를 빌리는 기존 방식과 같다 — 폴더 경로 환경변수 + sys.path):

    C0_AGENT_DIR = Path(os.environ.get("C0_AGENT_DIR") or PROJECT_ROOT / "C0_Platform_agent")
    if str(C0_AGENT_DIR) not in sys.path:
        sys.path.append(str(C0_AGENT_DIR))
    from osenv import venv_python

패키지 이름이 `platform` 이 아닌 이유: 표준 라이브러리 platform 을 가린다 (C1 의 calendar 와 같은 함정).
"""
from __future__ import annotations

import atexit
import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FROZEN = bool(getattr(sys, "frozen", False))


def venv_python(venv_dir: str | os.PathLike) -> Path:
    """가상환경 폴더 안의 python 실행 파일 자리 (있는지는 보지 않는다)."""
    d = Path(venv_dir)
    return d / "Scripts" / "python.exe" if IS_WINDOWS else d / "bin" / "python"


def module_cmd(module: str, *args: str) -> list[str]:
    """`python -m module args` 를 지금 도는 python 으로 띄울 명령. 묶인 앱이면 같은 실행 파일(--run-module).
    -m 처럼 현재 폴더(cwd)를 import 경로 맨 앞에 두므로, 부르는 쪽은 cwd 를 기능 폴더로 준다."""
    if FROZEN:
        return [sys.executable, "--run-module", module, *args]
    return [sys.executable, "-X", "utf8", "-m", module, *args]


APP_EXE = "UnivUs.exe"                                    # 앱 실행 파일 이름 (desktop/src-tauri/tauri.conf.json 의 mainBinaryName)


def task_launcher() -> Optional[Path]:
    """Windows 예약 실행(작업 스케줄러)이 부를 **창 없는** 실행 파일 — 설치된 앱의 UnivUs.exe. 없으면 None.
    작업 스케줄러가 콘솔 프로그램(이 묶인 실행 파일 · powershell)을 부르면 Windows 가 콘솔 창을 만든다. Windows 11 에서는 그것이
    Windows 터미널 창이고 `-WindowStyle Hidden` 으로도 숨겨지지 않아 수집 내내 화면에 떠 있었다 (2026-12-28 실측).
    앱 실행 파일은 콘솔이 없는 프로그램이고, `--run-module …` 로 부르면 앱을 띄우지 않고 이 실행 파일(사이드카)을 같은 인자로
    창 없이 띄운 뒤 그 종료 코드로 끝난다 (desktop/src-tauri/src/main.rs run_module_if_asked).
    설치 폴더에서 앱 실행 파일은 사이드카 폴더의 바로 위에 있다 (tauri.conf.json resources). 개발 모드나 묶음만 따로 띄운 때에는
    그 자리에 없다 → None, 부르는 쪽은 task_command 로 간다."""
    if not (IS_WINDOWS and FROZEN):
        return None
    exe = Path(sys.executable).parent.parent / APP_EXE
    return exe if exe.is_file() else None


def task_command(module: str, *args: str) -> str:
    """Windows 작업 스케줄러(register-task.ps1 -Command)가 부를 PowerShell 명령 — module_cmd 를 `& '<실행 파일>' …` 로.
    설치된 앱은 이것을 쓰지 않는다(task_launcher) — 숨긴 powershell 을 거치는 길이라 Windows 11 에서는 터미널 창이 보인다.
    묶인 앱이면 `& '<앱 실행 파일>' --run-module <mod> …`. 작업은 환경변수 없이 돌고 WorkingDirectory 가 기능 폴더다."""
    exe, *rest = module_cmd(module, *args)
    q = lambda s: "'" + str(s).replace("'", "''") + "'"   # noqa: E731 — PowerShell 작은따옴표 문자열
    return " ".join(["&", q(exe), *(a if re.fullmatch(r"[\w.-]+", a) else q(a) for a in rest)])


def browsers_dir() -> Path:
    """Playwright Chromium 폴더. 앱·개발 모드는 desktop.py 가 PLAYWRIGHT_BROWSERS_PATH 를 정한다(앱 데이터 폴더 / venv).
    명령줄에서 python -m … 으로 바로 부르면 그 python 의 venv 안 pw-browsers."""
    env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    return Path(env) if env and env != "0" else Path(sys.prefix) / "pw-browsers"


INSTALLING_MARK = ".univus-installing"                     # 데스크톱 앱이 첫 실행 때 Chromium 을 받는 동안 둔다


def chromium_state(path: str | os.PathLike) -> str:
    """'ready' · 'installing'(내려받는 중) · 'missing'. 폴더가 있으면 준비된 것으로 본다 (저장소 setup 과 같은 기준)."""
    p = Path(path)
    if (p / INSTALLING_MARK).exists():
        return "installing"
    return "ready" if p.is_dir() else "missing"


def process_path(pid: int) -> Optional[str]:
    """맥·리눅스 — 그 pid 의 실행 파일 경로(리눅스는 이름). 없는 프로세스면 "", 알아내지 못했으면 None.
    -ww 를 빼면 안 된다: 맥의 ps 는 터미널이 아닌 곳에서 부르면 한 줄을 79글자에서 자른다 — 앱 데이터 폴더 안의
    실행 파일은 경로가 그보다 길어 이름이 잘려 나간다."""
    try:
        p = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", "comm="], capture_output=True, text=True,
                           errors="replace", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip()


def _windows_name(pid: int) -> Optional[str]:
    """Windows — 그 pid 의 실행 파일 이름. 없거나 이미 끝난 프로세스면 "", 알아내지 못했으면 None.
    tasklist 를 띄우면 한 번에 0.4초가 넘게 걸려, 재시도를 기다리거나 수집하는 동안 상태를 물을 때마다 화면이 그만큼 늦었다."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes, k32.OpenProcess.restype = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE
    k32.WaitForSingleObject.argtypes, k32.WaitForSingleObject.restype = (wintypes.HANDLE, wintypes.DWORD), wintypes.DWORD
    k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k32.OpenProcess(0x00100000 | 0x1000, False, pid)    # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return "" if ctypes.get_last_error() == 87 else None    # ERROR_INVALID_PARAMETER — 그런 번호의 프로세스가 없다
    try:
        if k32.WaitForSingleObject(h, 0) != 258:            # WAIT_TIMEOUT 이어야 아직 돌고 있다 (끝난 것도 누가 쥐고 있으면 열린다)
            return ""
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buf))
        return buf.value.rsplit("\\", 1)[-1] if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else None
    finally:
        k32.CloseHandle(h)


def pid_alive(pid: int) -> bool:
    """pid 가 살아 있는 python 프로세스인가.
    Windows 는 OpenProcess 로 본다 (os.kill 은 Windows 에서 신호 확인이 아니라 프로세스를 죽인다). 열지 못하면 tasklist 로.
    이름에 python 이 있는지까지 보는 것은 pid 재사용으로 남의 프로세스를 잠금 주인으로 오인하지 않기 위해서다
    — 맥도 같다: 수집 도중 맥이 꺼지면 다시 켠 뒤 그 번호를 다른 앱이 쓰는 일이 흔하고, 그대로 믿으면 그 앱이 끝날 때까지 수집이 막힌다."""
    if IS_WINDOWS:
        try:
            name = _windows_name(pid)
        except Exception:                                   # noqa: BLE001
            name = None
        if name is not None:
            return "python" in name.lower() or (FROZEN and name.lower() == Path(sys.executable).name.lower())
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                 capture_output=True, text=True, errors="replace", timeout=10,
                                 creationflags=NO_WINDOW).stdout
        except Exception:                                   # noqa: BLE001
            return False
        low = out.lower()
        return f'"{pid}"' in out and ("python" in low or (FROZEN and Path(sys.executable).name.lower() in low))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:                                 # 다른 사용자의 프로세스 — 잠금을 쓰는 건 늘 내 프로세스이니
        return False                                        # pid 가 재사용된 것 (그대로 두면 sync.lock 이 영영 안 풀린다)
    except OSError:
        return False
    path = process_path(pid)
    if path is None:                                       # ps 를 못 부름 — 살아 있다는 것까지만 안다
        return True
    name = path.rsplit("/", 1)[-1].lower()
    return "python" in name or (FROZEN and name == Path(sys.executable).name.lower())


LOG_MAX_BYTES = 2 * 1024 * 1024


def rotate_log(path: str | os.PathLike, limit: int = LOG_MAX_BYTES) -> None:
    """기록 파일이 limit 를 넘었으면 path → path.1 (하나만 남긴다). 실행을 시작할 때 부른다 —
    기록은 몇 시간마다 덧붙고 화면은 상태를 물을 때마다 그 끝을 읽으므로, 그냥 두면 쓸수록 커지고 느려진다."""
    p = Path(path)
    try:
        if p.stat().st_size > limit:
            os.replace(p, p.with_name(p.name + ".1"))
    except OSError:                                         # 없거나, 다른 실행이 쓰는 중(Windows) — 다음에 접는다
        pass


_children: set = set()
_children_lock = threading.Lock()


def _kill_group(p: subprocess.Popen) -> None:
    """맥·리눅스는 프로세스 그룹째(Chromium 손자까지) SIGKILL. Windows 는 taskkill /T 로 자식 트리째."""
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=5,
                           creationflags=NO_WINDOW)
            p.kill()                                        # taskkill 이 없거나 실패해도 자식은 끈다
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except Exception:                                       # noqa: BLE001 — 이미 끝났다
        pass


def run_group(cmd: list[str], timeout: float, **kw) -> int:
    """subprocess.run(cmd, timeout=…) 대신 — 자식(수집기·로그인 창)을 새 프로세스 그룹으로 띄워 끝날 때까지 기다리고 종료 코드를 돌려준다.
    시간 초과면 그룹째 끄고 TimeoutExpired 를 그대로 올린다. 사이드카가 끝날 때(kill_children) 살아 있는 자식도 그룹째 끈다.
    stdout·stderr 를 주지 않으면 버린다 (수집기는 --log 파일에 쓴다)."""
    kw.setdefault("stdout", subprocess.DEVNULL)
    kw.setdefault("stderr", subprocess.DEVNULL)
    with subprocess.Popen(cmd, start_new_session=not IS_WINDOWS, **kw) as p:
        with _children_lock:
            _children.add(p)
        try:
            return p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(p)
            raise
        finally:
            with _children_lock:
                _children.discard(p)


def kill_children() -> None:
    """run_group 으로 띄운 아직 살아 있는 자식을 그룹째 끈다. 여러 번 불러도 되고 예외를 내지 않는다 (atexit · 사이드카 종료 처리)."""
    with _children_lock:
        alive = list(_children)
    for p in alive:
        _kill_group(p)


atexit.register(kill_children)

__all__ = ["IS_WINDOWS", "IS_MAC", "NO_WINDOW", "FROZEN", "venv_python", "module_cmd", "task_launcher", "task_command", "browsers_dir",
           "INSTALLING_MARK", "chromium_state", "process_path", "pid_alive", "rotate_log", "run_group", "kill_children"]
