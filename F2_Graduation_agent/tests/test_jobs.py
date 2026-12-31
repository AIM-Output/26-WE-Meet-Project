"""가져오기 작업의 배관 — 종료 코드별 처리 · 저장 · 프로필 넘기기 · 성적 파일 삭제.
실제 학사정보시스템에는 접속하지 않는다 (C.run_group 을 가짜로 바꾼다)."""
import contextlib
import json
import re
import subprocess
from types import SimpleNamespace

import pytest

from graduation import config as C, curriculum, hakstd, jobs, service, store

DOC = {"fetchedAt": "2026-09-28T10:00:00",
       "courses": [{"year": 2024, "semester": "1", "rawCategory": "전필", "code": "CIS3001", "name": "자료구조",
                    "grade": "A0", "credits": 3.0}],
       "profile": {"gpa": {"value": 3.5, "scale": 4.5, "basis": "전체"}, "earned_credits": 3}}


@pytest.fixture()
def fake_run(monkeypatch, db):
    calls = {}

    def install(code: int, doc=DOC):
        def run(cmd, **kw):
            calls["cmd"] = cmd
            if code == 0:
                C.IMPORT_OUT.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, code)
        monkeypatch.setattr(C, "run_group", lambda cmd, timeout, **kw: run(cmd, **kw).returncode)
        return calls
    yield install
    jobs.on_profile = None
    jobs.on_change = None
    with jobs._lock:
        jobs._state["import"].update(running=False, startedAt=None)


def test_import_ok_saves_courses_and_hands_profile_to_c2(fake_run):
    calls = fake_run(0)
    got = {}
    jobs.on_profile = lambda p: got.update(p) or {"changed": ["gpa"]}
    st = jobs.run_import_blocking()
    assert st["ok"] and st["result"]["count"] == 1 and st["result"]["profile"] == {"changed": ["gpa"]}
    assert got["gpa"]["value"] == 3.5
    assert calls["cmd"][3:5] == ["-m", "graduation.hakstd"]
    assert not C.IMPORT_OUT.exists()                              # 성적이 담긴 파일은 남기지 않는다
    with store.connect() as con:
        assert [c["name"] for c in service.load_courses(con)] == ["자료구조"]


def test_import_login_required(fake_run):
    fake_run(2)
    st = jobs.run_import_blocking()
    assert st["ok"] is False and st["needLogin"]


def test_import_format_change_keeps_previous_courses(fake_run):
    with store.connect() as con:
        service.apply_import(con, DOC["courses"])
    fake_run(1)
    st = jobs.run_import_blocking()
    assert st["ok"] is False and "그대로" in st["error"]
    with store.connect() as con:
        assert len(service.load_courses(con)) == 1                # 이전 이수 내역은 그대로


@pytest.mark.parametrize("end, says", [
    (3, "인터넷 연결을 확인하고"),                                 # 인터넷이 끊김 — 예전에는 '형식 변경' (2026-12-31)
    (1, "학교 화면이 바뀌었을 수 있습니다"),
    (subprocess.TimeoutExpired("가져오기", 1), "인터넷 연결을 확인하고"),
    (OSError(2, "파일 없음"), "앱을 완전히 종료했다가 다시 켜 주세요"),
])
def test_failure_says_what_to_do(monkeypatch, fake_run, end, says):
    def run(cmd, timeout, **kw):
        if isinstance(end, Exception):
            raise end
        return end
    monkeypatch.setattr(C, "run_group", run)
    st = jobs.run_import_blocking()
    assert st["ok"] is False and not st["running"] and says in st["error"]
    assert not any(w in st["error"] for w in (str(C.STATE_DIR), "Errno", "Expired", "기록:"))        # 파일 위치·오류 이름은 기록에만


def test_locked_result_file_does_not_leave_it_running(monkeypatch, fake_run):
    """지난 결과 파일을 다른 프로그램이 쥐고 있어 지우지 못함 — 예전에는 '가져오는 중'에 멈춰 앱을 껐다 켜야 했다 (2026-12-31)."""
    class Locked:
        def unlink(self, missing_ok=False):
            raise PermissionError(13, "다른 프로세스가 쓰는 중")
    monkeypatch.setattr(C, "IMPORT_OUT", Locked())
    st = jobs.run_import_blocking()
    assert st["ok"] is False and not st["running"]


def test_offline_has_its_own_exit_code(monkeypatch, tmp_path):
    pytest.importorskip("bs4")                                    # 까닭은 C2 의 hakstd 가 가려낸다

    def fetch(interactive):
        raise Exception("Page.goto: net::ERR_INTERNET_DISCONNECTED at https://hakstd.jnu.ac.kr/")
    monkeypatch.setattr(hakstd, "fetch", fetch)
    assert hakstd.main(["--out", str(tmp_path / "x.json")]) == 3


def test_profile_gets_the_same_total_as_graduation(fake_run):
    """프로필의 취득학점 = 졸업요건의 합 — 재수강은 한 번만, 성적이 없는 과목은 빼고, 반 학점까지. 직접 넣은 과목도 들어간다 (2026-12-31)."""
    row = {"year": 2024, "semester": "1", "rawCategory": "전필", "code": "CIS3001", "name": "자료구조", "grade": "C+", "credits": 3.0}
    fake_run(0, {**DOC, "courses": [row, {**row, "year": 2025, "grade": "A0"}, {**row, "code": "VOL1001", "name": "봉사", "credits": 0.5},
                                    {**row, "code": "CIS4001", "name": "운영체제", "grade": ""}],
                 "profile": {"grade": 3, "earned_credits": 9}})
    with store.connect() as con:
        service.add_manual(con, {"name": "학점교류 과목", "credits": 2, "grade": "P"}, set())
    got = {}
    jobs.on_profile = got.update
    assert jobs.run_import_blocking()["ok"]
    with store.connect() as con:
        assert got == {"grade": 3, "earned_credits": 5.5} and service.status(con, None)["total"]["earned"] == 5.5


def test_forget_leaves_no_department_name(fake_run):
    """'내 정보 전부 지우기' 뒤 — 마지막 결과 파일에 적힌 소속도 없앤다."""
    fake_run(0)
    jobs.on_profile = lambda p: {"affiliationFound": "AI융합대학 › 인공지능학부"}
    jobs.run_import_blocking()
    assert "인공지능학부" in jobs._last_file("import").read_text(encoding="utf-8")
    jobs.forget()
    assert not jobs._last_file("import").exists() and jobs.state("import")["result"] is None


# ── 성적 표가 여러 쪽인 학생 ─────────────────────────────────

def _grid(now: int, pages: int, *names: str) -> str:
    head = "".join(f"<th>{h}</th>" for h in ("년도", "학기", "교과구분", "교과목번호", "교과목명", "성적", "학점"))
    rows = "".join(f"<tr><td>2024</td><td>1</td><td>전선</td><td>{n}1</td><td>{n}</td><td>A0</td><td>3</td></tr>" for n in names)
    pager = "".join(f"<td>{p}</td>" if p == now else f"<td><a href=\"javascript:__doPostBack('gvData','Page${p}')\">{p}</a></td>"
                    for p in range(1, pages + 1))
    return f'<table id="x_gvData"><tr>{head}</tr>{rows}<tr><td colspan="7"><table><tr>{pager}</tr></table></td></tr></table>'


class _Screen:
    """기이수성적 화면 흉내 — 쪽 번호를 누를 때마다 다음 화면으로 바뀐다 (오류를 넣으면 누를 때 그 오류가 난다)."""
    url = "https://hakstd.jnu.ac.kr/Home/DashBoard"

    def __init__(self, first, *after):
        self.html, self.after = first, list(after)

    def content(self):
        return self.html

    def goto(self, *a, **kw):
        pass

    click = wait_for_load_state = wait_for_selector = goto

    def query_selector_all(self, _):
        def turn():
            nxt = self.after.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            self.html = nxt
        return [SimpleNamespace(get_attribute=lambda _, h=h: h, click=turn) for h in re.findall(r'href="([^"]+)"', self.html)]


def _fetch(monkeypatch, *screens) -> dict:
    page = _Screen(*screens)
    monkeypatch.setattr(hakstd, "_c2_hakstd", lambda: SimpleNamespace(
        hakstd_page=lambda interactive: contextlib.nullcontext(page), _settle=lambda *a: True,
        parse_dashboard=lambda html: {}, parse_grades=lambda html: {}))
    return hakstd.fetch()


def test_every_page_is_read(monkeypatch):
    got = _fetch(monkeypatch, _grid(1, 3, "가", "나"), _grid(2, 3, "다"), _grid(3, 3, "라"))
    assert [c["name"] for c in got["courses"]] == ["가", "나", "다", "라"] and got["grid"] == {"state": "ok", "skipped": 0, "pages": 3}


@pytest.mark.parametrize("second", [
    RuntimeError("Timeout 30000ms exceeded"),                      # 누르지 못함
    _grid(1, 2, "가", "나"),                                        # 눌렀는데 앞쪽 그대로
    "<html>일시적인 오류입니다</html>",                              # 다른 화면
])
def test_missing_page_is_a_failure_not_a_short_list(monkeypatch, second):
    """뒤쪽을 못 읽었으면 실패다 — 예전에는 앞쪽만 저장하고 '성공'이라 해서, 전에 가져온 뒤쪽 과목까지 사라졌다 (2026-12-31)."""
    with pytest.raises(RuntimeError):
        _fetch(monkeypatch, _grid(1, 2, "가", "나"), second)


def test_freshman_with_no_courses_is_not_a_failure(fake_run):
    """첫 학기 신입생 — 학사정보시스템에 이수한 과목이 한 건도 없다. 예전에는 '형식 변경 의심'으로 실패했다 (전역 G7)."""
    fake_run(0, {"fetchedAt": "2026-03-10T10:00:00", "courses": [], "grid": {"state": "empty", "skipped": 0, "pages": 1},
                 "profile": {"grade": 1}})
    st = jobs.run_import_blocking()
    assert st["ok"] and st["result"]["count"] == 0 and st["result"]["empty"] is True
    with store.connect() as con:
        assert service.load_courses(con) == [] and store.get_meta(con, "imported_at")


def test_empty_result_never_wipes_existing_courses(fake_run):
    with store.connect() as con:
        service.apply_import(con, DOC["courses"])
    fake_run(0, {"fetchedAt": "2026-03-10T10:00:00", "courses": [], "grid": {"state": "empty", "skipped": 0, "pages": 1}, "profile": {}})
    st = jobs.run_import_blocking()
    assert st["ok"] is False and "그대로" in st["error"]
    with store.connect() as con:
        assert len(service.load_courses(con)) == 1


def test_curriculum_job_keeps_empty_codes_and_still_gets_the_rest(monkeypatch, db):
    """전공 코드에 교과목이 없어도(학부 코드에만 편성) 작업이 실패하지 않고, '없음'을 남겨 다시 받으라고 되풀이하지 않는다."""
    def crawl(college, code, year, http=None, log=print):
        courses = [] if code == "m9" else [{"category": "전필", "name": "개론", "code": "X1", "credits": 3}]
        return {"code": code, "collegeCode": college, "year": year, "fetchedAt": jobs.datetime.now().isoformat(), "courses": courses}
    monkeypatch.setattr(jobs.curriculum, "crawl", crawl)
    monkeypatch.setattr(jobs.curriculum, "Http", lambda: None)
    try:
        jobs._run_curriculum("c9", ["d9", "m9"], 2026)
        st = jobs.state("curriculum")
        assert st["ok"] and st["result"]["codes"] == [{"code": "d9", "count": 1}] and st["result"]["empty"] == ["m9"]
        cs = service.curriculum_state({"collegeCode": "c9", "deptCode": "d9", "majorCode": "m9", "admissionYear": 2026})
        assert cs["missing"] == [] and cs["have"] == ["d9", "m9"]
    finally:
        for code in ("d9", "m9"):
            (C.LOCAL_CURRICULUM / code / "2026.json").unlink(missing_ok=True)
        with jobs._lock:
            jobs._state["curriculum"].update(running=False, startedAt=None)


def test_curriculum_with_a_missing_page_is_not_saved(monkeypatch, db):
    """가운데 쪽이 오지 않았다 — 저장하면 '받았음'이 되어 나머지 과목을 다시 받지 않는다 (2026-12-31)."""
    page = ('<select id="x_ddl_sch_DEPT"></select><table id="x_grvwList"><tr><td>1</td><td>1</td><td>1</td><td>전필</td><td>과목{0}</td>'
            "<td>X{0}</td><td>3.0</td><td>3.0</td><td>0.0</td></tr></table><a href='?aPageNum=3' onclick='uChangePage(3)'>끝페이지</a>")
    pages = {1: page.format(1), 2: '<select id="x_ddl_sch_DEPT"></select>', 3: page.format(3)}
    monkeypatch.setattr(jobs.curriculum, "Http", lambda: SimpleNamespace(get=lambda url: pages[int(url.split("aPageNum=")[1])]))
    try:
        jobs._run_curriculum("c9", ["d7"], 2026)
        assert jobs.state("curriculum")["ok"] is False and curriculum.load("d7", 2026) is None
        pages[2] = page.format(2)
        jobs._run_curriculum("c9", ["d7"], 2026)
        assert [c["code"] for c in curriculum.load("d7", 2026)["courses"]] == ["X1", "X2", "X3"]
    finally:
        (C.LOCAL_CURRICULUM / "d7" / "2026.json").unlink(missing_ok=True)
        with jobs._lock:
            jobs._state["curriculum"].update(running=False, startedAt=None)


def test_auto_curriculum_waits_for_the_one_that_is_running(monkeypatch):
    """받는 중에 학과를 바꿨다 — 아직 시작하지 못한 것을 '해 봤다'고 적으면 6시간 동안 받지 않는다 (2026-12-31)."""
    p = {"collegeCode": "c9", "deptCode": "d6", "majorCode": None, "admissionYear": 2026}
    busy, asked = [True], []
    monkeypatch.setattr(C, "autosync_enabled", lambda: True)
    monkeypatch.setattr(jobs, "start_curriculum", lambda college, codes, year: asked.append(codes)
                        or {"running": True, **({"alreadyRunning": True} if busy[0] else {})})
    jobs._auto_tried.clear()
    jobs.auto_curriculum(p)
    busy[0] = False                                               # 앞의 것이 끝났다
    jobs.auto_curriculum(p)
    jobs.auto_curriculum(p)                                       # 이제는 시작했다 → 한동안 다시 하지 않는다
    assert asked == [["d6"], ["d6"]]
    jobs._auto_tried.clear()


def test_auto_curriculum_is_off_in_tests_and_throttled(monkeypatch):
    p = {"collegeCode": "c9", "deptCode": "d8", "majorCode": None, "admissionYear": 2026}
    assert jobs.auto_curriculum(p) is None                        # F2_AUTOSYNC=off (conftest) — 학교 서버에 요청하지 않는다
    started = []
    monkeypatch.setattr(C, "autosync_enabled", lambda: True)
    monkeypatch.setattr(jobs, "start_curriculum", lambda college, codes, year: started.append((college, codes, year)) or {"running": True})
    jobs._auto_tried.clear()
    assert jobs.auto_curriculum(p) == {"running": True} and started == [("c9", ["d8"], 2026)]
    assert jobs.auto_curriculum(p) is None and len(started) == 1  # 같은 대상은 한동안 다시 시도하지 않는다
    assert jobs.auto_curriculum(None) is None
    jobs._auto_tried.clear()


def test_profile_callback_failure_does_not_undo_courses(fake_run):
    fake_run(0)

    def boom(_):
        raise RuntimeError("C2 가 잠겨 있음")
    jobs.on_profile = boom
    st = jobs.run_import_blocking()
    assert st["ok"] and "error" in st["result"]["profile"]
