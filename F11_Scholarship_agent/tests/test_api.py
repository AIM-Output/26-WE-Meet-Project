"""API — 라우터를 작은 FastAPI 앱에 붙여 부른다 (대시보드와 같은 방식)."""
import threading

from conftest import PROFILE, add_notice
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scholarship import api, service, store

FULL = ("1. 지원자격: 본교 2학년 이상 재학생\n2. 성적기준: 직전학기 평점 3.0/4.5 이상\n"
        "3. 신청기간: 2026. 10. 1.(수) ~ 2099. 10. 20.(월) 18:00\n4. 제출서류: 장학금 신청서 1부\n")


def client(events=None):
    app = FastAPI()
    made = events if events is not None else []
    app.include_router(api.build_router(lambda: dict(PROFILE), lambda ev: made.append(ev) or {"id": "9", **ev}))
    return TestClient(app)


def test_flow():
    with store.connect() as con:
        add_notice(con, "www:1", "[장학안내] [(재)좋은장학재단] 장학생 선발", FULL)
    c = client()
    ov = c.get("/api/scholarships").json()
    assert ov["items"][0]["id"] == "www:1" and "sync" in ov
    d = c.get("/api/scholarships/items/www:1").json()
    assert d["reasons"] and d["documents"] == ["장학금 신청서 1부"]
    d = c.patch("/api/scholarships/items/www:1", json={"progress": "approved"}).json()
    assert d["progress"] == "approved" and d["progressLabel"] == "신청 예정"
    assert c.patch("/api/scholarships/items/www:1", json={"progress": "bogus"}).status_code == 422
    assert c.patch("/api/scholarships/items/www:1", json={"progress": "draft"}).status_code == 422
    d = c.post("/api/scholarships/items/www:1/calendar").json()
    assert d["onCalendar"]
    assert c.get("/api/scholarships/items/nope").status_code == 404


def test_draft_routes_are_gone():
    """신청서 초안 폐기(2026-11-19) — 초안·초안 재료 주소가 없다."""
    with store.connect() as con:
        add_notice(con, "www:1", "[장학안내] [(재)좋은장학재단] 장학생 선발", FULL)
    c = client()
    assert c.post("/api/scholarships/items/www:1/draft", json={}).status_code == 404
    for method in ("get", "put", "delete"):
        assert getattr(c, method)("/api/scholarships/materials").status_code in (404, 405)


def test_sources_endpoint():
    c = client()
    rows = c.get("/api/scholarships/sources").json()["sources"]
    assert any(r["key"] == "aicoss" and r["enabled"] for r in rows)
    r = c.patch("/api/scholarships/sources/greenbio", json={"enabled": True}).json()
    assert r["enabled"] and r["userSet"]
    assert c.patch("/api/scholarships/sources/nope", json={"enabled": True}).status_code == 404


def test_first_status_after_an_update_does_not_wait(monkeypatch):
    """새 버전으로 바꾼 뒤 처음 — 모아 둔 공지를 다시 읽는 동안에도 첫 화면은 바로 답을 받는다 (2026-12-31)."""
    with store.connect() as con:
        add_notice(con, "www:1", "[장학안내] [(재)좋은장학재단] 장학생 선발", FULL)
        con.execute("UPDATE notices SET extract_ver = 0")
    gate, real = threading.Event(), service._build
    monkeypatch.setattr(service, "_build", lambda row: gate.wait(10) and real(row))
    monkeypatch.setattr(api, "_reread", store.Rereader(store.connect, service.stale, service.refresh))
    st = api.status_summary(lambda: dict(PROFILE))
    assert st["available"] and st["rereading"] and "eligible" not in st and "sync" in st and api.rereading()
    gate.set()
    api._reread._thread.join(10)
    st = api.status_summary(lambda: dict(PROFILE))
    assert st["eligible"] == 1 and "rereading" not in st and not api.rereading()


def test_status_summary_with_push():
    pushed = []
    with store.connect() as con:
        add_notice(con, "www:1", "[장학안내] [(재)좋은장학재단] 장학생 선발", FULL)
    st = api.status_summary(lambda: dict(PROFILE), lambda *a: pushed.append(a))
    assert st["available"] and st["eligible"] == 1 and "sync" in st
