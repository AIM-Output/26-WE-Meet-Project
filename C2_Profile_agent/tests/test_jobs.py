"""학사정보시스템 가져오기가 실패했을 때 — 화면에 나오는 말과, 다시 누를 수 있는 상태로 돌아오는지 (2026-12-31).
실제 학교 사이트에는 접속하지 않는다 (C.run_group · hakstd.fetch 를 가짜로 바꾼다)."""
import subprocess

import pytest

from student import config as C, hakstd, jobs


@pytest.fixture(autouse=True)
def _idle():
    yield
    with jobs._lock:
        jobs._state["import"].update(running=False, startedAt=None)


@pytest.mark.parametrize("end, says", [
    (3, "인터넷 연결을 확인하고"),                                             # 인터넷이 끊김 — 예전에는 '형식 변경 의심'
    (1, "학교 화면이 바뀌었을 수 있습니다"),
    (subprocess.TimeoutExpired("가져오기", 1), "인터넷 연결을 확인하고"),
    (OSError(2, "파일 없음"), "앱을 완전히 종료했다가 다시 켜 주세요"),
])
def test_failure_says_what_to_do(monkeypatch, db, end, says):
    def run(cmd, timeout, **kw):
        if isinstance(end, Exception):
            raise end
        return end
    monkeypatch.setattr(C, "run_group", run)
    st = jobs.run_import_blocking()
    assert st["ok"] is False and not st["running"] and says in st["error"]
    assert not any(w in st["error"] for w in (str(C.STATE_DIR), "Errno", "Expired", "로그 ", "기록:"))   # 파일 위치·오류 이름은 기록에만


def test_locked_result_file_does_not_leave_it_running(monkeypatch, db):
    """지난 결과 파일을 다른 프로그램이 쥐고 있어 지우지 못함 — 예전에는 '가져오는 중'에 멈춰 앱을 껐다 켜야 했다."""
    class Locked:
        def unlink(self, missing_ok=False):
            raise PermissionError(13, "다른 프로세스가 쓰는 중")
    monkeypatch.setattr(C, "IMPORT_OUT", Locked())
    monkeypatch.setattr(C, "run_group", lambda *a, **kw: pytest.fail("시작하지 말아야 한다"))
    st = jobs.run_import_blocking()
    assert st["ok"] is False and not st["running"]


class TimeoutError(Exception):                                                # noqa: A001 — playwright 의 것과 이름이 같다
    pass


@pytest.mark.parametrize("error, code", [
    (Exception("Page.goto: net::ERR_INTERNET_DISCONNECTED at https://hakstd.jnu.ac.kr/"), 3),
    (Exception("Page.goto: net::ERR_NAME_NOT_RESOLVED at https://hakstd.jnu.ac.kr/"), 3),
    (TimeoutError("Page.goto: Timeout 60000ms exceeded."), 3),
    (hakstd.LoginRequired("로그인이 필요합니다"), 2),
])
def test_offline_has_its_own_exit_code(monkeypatch, tmp_path, error, code):
    def fetch(interactive):
        raise error
    monkeypatch.setattr(hakstd, "fetch", fetch)
    assert hakstd.main(["--out", str(tmp_path / "x.json")]) == code


def test_other_errors_are_not_called_offline(monkeypatch, tmp_path):
    def fetch(interactive):
        raise TimeoutError("Page.click: Timeout 10000ms exceeded.")
    monkeypatch.setattr(hakstd, "fetch", fetch)
    with pytest.raises(TimeoutError):
        hakstd.main(["--out", str(tmp_path / "x.json")])


def test_forget_leaves_no_department_name(monkeypatch, db):
    """'내 정보 전부 지우기' 뒤 — 마지막 결과 파일에 적힌 소속도 없앤다."""
    from student import service, store
    with jobs._lock:
        jobs._state["import"].update(startedAt="2026-12-31T00:00:00")
    with store.connect() as con:
        jobs._finish("import", ok=True, result=service.apply_import(con, {"college": "AI융합대학", "department": "인공지능학부"}))
    assert "인공지능학부" in jobs._last_file("import").read_text(encoding="utf-8")
    jobs.forget()
    assert not jobs._last_file("import").exists() and jobs.state("import")["result"] is None
