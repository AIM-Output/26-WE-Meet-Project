"""오늘의 학기(app/terms.py) — 브리핑은 화면과 같은 까닭을 말한다 (C4-R18 · C1-R42 · 전역 결정 G8)."""
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import briefing, eclass_data, terms  # noqa: E402

WINTER = {"id": "2026-W", "name": "겨울 계절학기", "kind": "seasonal", "phase": "in", "start": "2026-12-28", "end": "2027-01-22",
          "text": "겨울 계절학기 기간입니다 (12월 28일 ~ 1월 22일).", "next": {"id": "2027-1", "name": "1학기", "start": None}}
SEEN = {"semester": "2026-W", "checkedAt": "2027-01-05T07:50:00"}          # 마지막으로 본 e클래스 '나의 강의실'


@pytest.fixture
def day(monkeypatch):
    """겨울 계절학기의 하루 — day(e클래스 목록, 학적, 과목들) 로 그날 상태를 정한다. 실제 자료는 읽지 않는다."""
    core, empty = terms._core()
    fake = NS(at=lambda: dict(WINTER), sort_key=core.sort_key, options=lambda *a: [], spans=lambda: [])
    monkeypatch.setattr(terms, "_core", lambda: (fake, empty))

    def set_day(seen=None, enrollment=None, courses=()):
        monkeypatch.setattr(eclass_data, "status_block", lambda: {"available": True, "list": seen or {}})
        monkeypatch.setattr(eclass_data, "load_all_courses", lambda: list(courses))
        monkeypatch.setattr(terms.student_profile, "get_profile", lambda: {"enrollment": enrollment})
        return fake
    return set_day


def _briefing_says(term):
    """아무 일정도 없는 날의 브리핑 한 줄."""
    ing = {"term": term, "classes": {"classes": [], "totals": {"courses": 0}}}
    return briefing.c4.service.compose.build(ing, datetime(2027, 1, 5, 8))["emptyText"]


@pytest.mark.parametrize("seen, enrollment, code, words", [
    (None, None, "not_connected", "아직 e클래스를 연결하지 않았습니다"),
    (SEEN, "휴학", "leave", "휴학 중이라 겨울 계절학기 과목이 없습니다"),
    ({**SEEN, "semester": "2026-2"}, "재학", "pending", "e클래스에 아직 겨울 계절학기 과목이 열리지 않았습니다"),
    (SEEN, "재학", "seasonal_none", "이번 겨울 계절학기에 듣는 과목이 없습니다"),
])
def test_briefing_and_screens_give_the_same_reason(day, seen, enrollment, code, words):
    day(seen, enrollment)
    screen = terms.block(eclass_data.status_block())
    assert (screen["reason"]["code"], screen["reason"]["title"]) == (code, words)
    assert terms.today() == screen                                          # 브리핑이 받는 값 = 화면의 term 칸
    assert _briefing_says(terms.today()) == f"오늘은 일정이 없습니다. {words}"


def test_no_reason_when_there_is_a_course(day):
    day(SEEN, "재학", [{"id": "c1", "semester": "2026-W", "current": True, "dropped": False}])
    term = terms.today()
    assert term["courses"] == 1 and term["reason"] is None and _briefing_says(term) == "오늘은 일정이 없습니다"


def test_failure_reaches_the_briefing_but_not_the_status(day, capsys):
    """화면의 상태 응답은 500 이 되지 않고, 브리핑은 '못 읽은 재료'로 적을 수 있게 실패를 받는다."""
    fake = day(SEEN)
    fake.at = lambda: 1 / 0
    assert terms.block(eclass_data.status_block())["available"] is False
    with pytest.raises(ZeroDivisionError):
        terms.today()
