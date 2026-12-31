"""담아 둔 공지의 마감이 바뀌면 캘린더 일정이 따라간다 — 내가 손으로 옮긴 일정은 그대로 둔다 (2026-12-31)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import scholarship  # noqa: E402


@pytest.fixture
def c1(tmp_path, monkeypatch):
    from calendar_core import store
    monkeypatch.setattr(store.C, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store.C, "DB_PATH", tmp_path / "test.db")
    store.init()
    return store


@pytest.mark.parametrize("was, end, start, all_day", [
    ("2027-01-12", "2027-01-26", "2027-01-26", True),
    ("2027-01-12", "2027-01-26T18:00", "2027-01-26T18:00:00", False),
    ("2027-01-12T17:00", "2027-01-20", "2027-01-20", True),
])
def test_calendar_follows_the_new_deadline(c1, was, end, start, all_day):
    timed = "T" in was
    ev = c1.create_event(title="[신청 마감] 가나 장학생", start=f"{was}:00" if timed else was, all_day=not timed, origin="sch:www:1")
    scholarship._move_event(ev["id"], was, end)
    now = c1.get_event(int(ev["id"]))
    assert (now["start"], now["allDay"], now["title"]) == (start, all_day, "[신청 마감] 가나 장학생")


def test_event_i_moved_myself_stays(c1):
    ev = c1.create_event(title="[신청 마감] 가나 장학생", start="2027-01-10", all_day=True, origin="sch:www:1")
    scholarship._move_event(ev["id"], "2027-01-12", "2027-01-26")
    assert c1.get_event(int(ev["id"]))["start"] == "2027-01-10"


def test_deleted_event_is_ignored(c1):
    scholarship._move_event("999", "2027-01-12", "2027-01-26")
    scholarship._move_event("not-a-number", "2027-01-12", "2027-01-26")
