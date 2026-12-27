"""대화(F9)에 넘겨주는 읽기 함수 — 학기가 바뀌어도 지난 시험과 막 끝난 학기 과목이 사라지지 않는다 (F9-R25 · 전역 결정 G8)."""
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import chat  # noqa: E402

STORE = NS(connect=nullcontext)


def test_past_exams_cover_every_term_newest_first(monkeypatch):
    seen = {}

    def overview(con, get_courses, semester, with_scope):
        seen.update(semester=semester, with_scope=with_scope)
        return {"exams": [{"id": "next"}], "past": [
            {"id": "mid", "date": "2026-10-20", "time": None}, {"id": "final1", "date": "2026-12-15", "time": "13:30"},
            {"id": "final2", "date": "2026-12-15", "time": "15:00"}]}
    monkeypatch.setattr(chat.exams, "f5", NS(store=STORE, service=NS(overview=overview)))
    out = chat._exams_overview()
    assert seen == {"semester": "all", "with_scope": False}               # 지금 학기만 넘기면 종강 다음 날 '지난 시험이 없습니다'가 된다
    assert [e["id"] for e in out["past"]] == ["final2", "final1", "mid"] and out["exams"] == [{"id": "next"}]


def test_courses_of_the_term_that_just_ended_carry_its_name(monkeypatch):
    rows = {"2026-W": [{"id": "w"}], "2026-2": [{"id": "x"}, {"id": "y"}]}
    service = NS(active_semesters=lambda con, day: ["2026-W", "2026-2"], terms=NS(short={"2026-2": "2학기"}.get),
                 build_semester=lambda con, sid, now, cal: ({}, rows[sid]))
    monkeypatch.setattr(chat.attendance, "f3", NS(store=STORE, AC=NS(load=dict), service=service))
    assert chat._attendance_courses() == [{"id": "w"}, {"id": "x", "past": "2학기"}, {"id": "y", "past": "2학기"}]


def test_the_reason_is_the_one_on_screen(monkeypatch):
    monkeypatch.setattr(chat.eclass_data, "status_block", lambda: {"list": {"semester": "2026-W"}})
    monkeypatch.setattr(chat.terms, "block", lambda eclass: {"available": True, "reason": {"title": eclass["list"]["semester"]}})
    assert chat._no_courses() == {"title": "2026-W"}
