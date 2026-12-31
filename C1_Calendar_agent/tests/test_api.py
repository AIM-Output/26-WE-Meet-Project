"""내 일정 라우터 — 비울 수 없는 칸의 null 과 달력에 없는 날짜를 받아도 멈추지 않는다 (2026-12-31)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from calendar_core import api, store


@pytest.fixture()
def client():
    store.init()
    app = FastAPI()
    app.include_router(api.build_router([]))
    return TestClient(app, raise_server_exceptions=False)


def make(client, **body):
    r = client.post("/api/events", json={"title": "약속", "start": "2026-12-31", "all_day": True, **body})
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_null_only_clears_what_can_be_empty(client):
    ev = make(client, end="2027-01-02", memo="메모")
    r = client.patch(f"/api/events/{ev['id']}", json={"title": None, "start": None, "category": None, "done": None})
    assert r.status_code == 200, r.text
    same = r.json()
    assert (same["title"], same["start"]) == (ev["title"], ev["start"])
    r = client.patch(f"/api/events/{ev['id']}", json={"end": None, "memo": None})
    assert r.status_code == 200, r.text
    assert not r.json()["end"] and not r.json()["extendedProps"].get("memo")


@pytest.mark.parametrize("start, all_day", [("2026-02-30", True), ("2026-13-01", True), ("2026-12-31T25:00", False),
                                            ("0000-00-00", True)])
def test_dates_that_do_not_exist_are_refused(client, start, all_day):
    r = client.post("/api/events", json={"title": "없는 날", "start": start, "all_day": all_day})
    assert 400 <= r.status_code < 500, r.text
    ev = make(client)
    r = client.patch(f"/api/events/{ev['id']}", json={"start": start, "all_day": all_day})
    assert 400 <= r.status_code < 500, r.text
