"""맥 예약 실행 — task_info·register·unregister 가 launchd(C0 osenv.launchd)로 간다. launchctl 은 가짜."""
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def mac(monkeypatch, tmp_path):
    from eclass import config as C, jobs
    import osenv
    from osenv import launchd
    calls = []

    def run(args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "state = not running\n" if args[1] == "print" else "", "")

    monkeypatch.delenv("F6_TASKS", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(osenv, "IS_WINDOWS", False)
    monkeypatch.setattr(launchd, "AGENTS_DIR", tmp_path / "LaunchAgents")
    monkeypatch.setattr(launchd, "_uid", lambda: 501)
    monkeypatch.setattr(launchd, "_run", run)
    jobs._task_cache.update(at=0.0, value=None)
    return jobs, C, launchd, calls


def test_register_info_unregister(mac):
    jobs, C, launchd, calls = mac
    assert jobs.tasks_enabled()
    res = jobs.register_task(6)
    assert res["ok"], res
    pl = plistlib.loads(launchd.plist_path(C.LAUNCHD_LABEL).read_bytes())
    assert [s["Hour"] for s in pl["StartCalendarInterval"]] == [0, 6, 12, 18]
    assert pl["ProgramArguments"][1:] == ["-X", "utf8", "-m", "eclass", "tick", "--log", str(C.LOG_FILE)]
    env = pl["EnvironmentVariables"]
    # 환경변수는 받은 값 그대로 넘기고 config 는 그것을 resolve() 해서 쓴다. 임시 폴더가 링크를 거치면(맥의 /var → /private/var)
    # 글자는 달라도 같은 폴더이므로, 글자가 아니라 가리키는 곳으로 견준다.
    assert Path(env["F6_STATE_DIR"]).resolve() == C.STATE_DIR and env["PLAYWRIGHT_BROWSERS_PATH"]
    assert "PATH" not in env                                # 전체 환경을 plist 에 적지 않는다

    info = jobs.task_info(force=True)
    assert info["available"] and info["registered"] and info["pathOk"] and info["nextRun"]

    assert jobs.unregister_task()["ok"]
    assert jobs.task_info(force=True)["registered"] is False
