"""라우터 — 백엔드가 넘겨주는 것(일정 · 시험 · 순위 · 할 일)을 어떻게 묶어 읽는지. 날짜는 오늘을 기준으로 만든다(라우터는 '지금'을 받지 않는다)."""
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from conftest import todo
from placement import api


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


@pytest.fixture
def world():
    """할 일 셋 — 닷새 뒤 · 이틀 밀린 것 · 오늘. 일정은 백엔드처럼 물어본 기간에 있는 것만 준다."""
    todos = [todo(1, day(5), "장학금 서류"), todo(2, day(-2), "밀린 할 일"), todo(3, day(0), "오늘 할 일")]

    def events(start, end):
        return [t for t in todos if (not start or t["start"] >= start) and (not end or t["start"] <= end)]

    load = (events, lambda with_progress: [], lambda: [], lambda: todos)
    app = FastAPI()
    app.include_router(api.build_router(*load))
    return TestClient(app), load, todos


def placed(client):
    p = client.post("/api/placement/preview", json={}).json()
    out = client.post("/api/placement", json={"signature": p["signature"], "at": p["at"]}).json()
    assert out["created"] == len(p["blocks"]) >= 2
    return p["blocks"]


def flags(load):
    return {b["title"]: b["extendedProps"]["conflict"] for b in api.calendar_events(day(0), day(20), *load)}


def test_open_todo_is_not_called_finished_after_placing(world):
    """할 일 블록은 가장 이른 공강에 들어간다 — 그 날에 그 할 일이 없다고 '끝낸 할 일'이 아니다 (2026-12-31)."""
    client, load, _ = world
    placed(client)
    assert set(flags(load).values()) == {None}
    assert client.get("/api/placement/conflicts").json()["count"] == 0


def test_finished_todo_is_still_flagged(world):
    client, load, todos = world
    placed(client)
    todos[0]["extendedProps"]["done"] = True
    assert flags(load)["장학금 서류"].startswith("끝낸 할 일")
    assert [i["title"] for i in client.get("/api/placement/conflicts").json()["items"]] == ["장학금 서류"]


def test_no_finished_mark_when_todos_cannot_be_read(world):
    """할 일을 못 읽었으면 '끝낸 작업' 표시를 하지 않는다 — 지워도 된다는 말은 확실할 때만."""
    client, load, todos = world
    placed(client)

    def broken():
        raise OSError("일정 DB 잠김")

    assert set(flags((*load[:3], broken)).values()) == {None}
    todos.clear()                                        # 다 지웠으면(읽기는 됐다) 표시한다
    assert all(v and v.startswith("끝낸 할 일") for v in flags(load).values())
