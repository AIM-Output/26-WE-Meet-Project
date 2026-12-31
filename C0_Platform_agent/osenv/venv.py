"""가상환경 만들기·패키지 맞추기 — OS 무관하게.

    ensure(venv_dir, requirements, log=None)   없으면 만들고, requirements 가 바뀌었으면 다시 설치

사이드카 빌드(desktop/sidecar/build.py)가 desktop/sidecar/.venv 를 맞출 때 쓴다 — 개발 모드도 같은 venv 를 쓴다.
다시 불러도 안전하다 — 이미 된 단계는 건너뛴다. Chromium 은 desktop.py 가 처음 실행 때 받는다.
requirements 는 내용 해시를 .venv/.univus-requirements 에 적어 두고, `git pull` 로 목록(-c · -r 로 읽는 파일까지)이 바뀌었을 때만 pip 를 다시 돌린다.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from typing import IO, Optional

from . import NO_WINDOW, venv_python

STAMP = ".univus-requirements"


class VenvError(RuntimeError):
    """사람이 읽을 이유를 담는다 (화면·로그에 그대로 쓴다)."""


def _req_hash(req: Path) -> str:
    """목록과, 그 목록이 `-c 파일` · `-r 파일` 로 읽는 것의 내용 — 하나라도 바뀌면 달라진다."""
    data = req.read_bytes()
    for line in data.decode("utf-8").splitlines():
        flag, _, name = line.partition(" ")
        if flag in ("-c", "-r") and (more := req.parent / name.strip()).is_file():
            data += more.read_bytes()
    return hashlib.sha256(data).hexdigest()


def _run(cmd: list[str], log: Optional[IO[str]]) -> int:
    if log is None:                                   # 터미널: 진행 상황을 그대로 보여 준다
        return subprocess.run(cmd).returncode
    log.flush()
    return subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW).returncode


def _say(log: Optional[IO[str]], msg: str) -> None:
    print(msg, file=log or sys.stdout, flush=True)


def ensure(venv_dir: str | os.PathLike, requirements: str | os.PathLike | None = None, *,
           log: Optional[IO[str]] = None, base_python: Optional[str] = None) -> Path:
    """venv 의 python 경로를 돌려준다. 실패하면 VenvError."""
    venv_dir = Path(venv_dir)
    py = venv_python(venv_dir)
    steps = 1 + bool(requirements)
    n = 0

    n += 1
    if not py.exists():
        _say(log, f"[{n}/{steps}] 가상환경(.venv) 만드는 중...")
        if _run([base_python or sys.executable, "-m", "venv", str(venv_dir)], log) != 0 or not py.exists():
            raise VenvError(f"가상환경을 만들지 못했습니다: {venv_dir} — Python 3.10 이상이 설치돼 있는지 확인하세요")

    if requirements:
        n += 1
        req = Path(requirements)
        stamp = venv_dir / STAMP
        want = _req_hash(req)
        try:
            have = stamp.read_text(encoding="utf-8").strip()
        except OSError:
            have = ""
        if have != want:
            _say(log, f"[{n}/{steps}] 패키지 설치 중... ({req.name})")
            if _run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(req)], log) != 0:
                raise VenvError("패키지 설치에 실패했습니다 — 인터넷 연결을 확인하고 다시 실행하세요")
            stamp.write_text(want, encoding="utf-8")

    return py
