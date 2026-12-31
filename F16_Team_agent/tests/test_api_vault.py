"""라우터의 모양 · 열쇠 금고(이 PC 의 진짜 금고, 임시 폴더에)."""
import importlib
import sys
from pathlib import Path

import pytest
from conftest import DATES, ROOM
from fastapi import FastAPI
from fastapi.testclient import TestClient

from team import api, service, vault

ME = {"name": "유진", "dept": "인공지능학부", "sid": "22학번"}


@pytest.fixture
def client(me):
    app = FastAPI()
    app.include_router(api.build_router(me.hooks()))
    return TestClient(app)


def test_whole_story(client, fake, me):
    first = client.get("/api/team?live=1").json()
    assert first["rooms"] == [] and first["consented"] is False and first["limits"]["members"] == 20 and fake.calls == []
    refused = client.post("/api/team/rooms", json={**ROOM, "me": ME})
    assert refused.status_code == 409 and "동의" in refused.json()["detail"]

    made = client.post("/api/team/rooms", json={**ROOM, "me": ME, "agree": True}).json()
    rid, code = made["room"]["id"], made["room"]["code"]
    assert made["room"]["members"][0] == {**made["room"]["members"][0], **ME, "isHost": True, "isMe": True}
    assert set(made) == {"room", "heat", "best", "now", "error"} and made["error"] is None
    assert client.get("/api/team?live=1").json()["rooms"][0]["code"] == code
    assert client.post("/api/team/join", json={"code": code, "me": ME}).json()["room"]["id"] == rid       # 이미 들어 있는 방

    put = client.put(f"/api/team/rooms/{rid}/slots", json={"slots": {DATES[0]: "0110"}}).json()
    assert put["heat"][DATES[0]] == [0, 1, 1, 0] and put["best"][0] == {"date": DATES[0], "from": 630, "to": 690, "count": 1, "of": 1, "missing": []}
    assert client.post(f"/api/team/rooms/{rid}/autofill").json()["slots"][DATES[0]] == "1111"
    assert client.put(f"/api/team/rooms/{rid}/me", json={"name": "김유진"}).json()["room"]["members"][0]["name"] == "김유진"
    assert client.patch(f"/api/team/rooms/{rid}", json={"name": "최종 발표", "length": 30}).json()["room"]["length"] == 30
    assert client.post(f"/api/team/rooms/{rid}/code").json()["room"]["code"] != code

    fixed = client.put(f"/api/team/rooms/{rid}/confirmed", json={"date": DATES[0], "start": 630, "place": "302호"}).json()
    assert fixed["room"]["confirmed"]["place"] == "302호" and me.events[f"team:{rid}"]["title"] == "최종 발표"
    assert client.get(f"/api/team/rooms/{rid}").json()["room"]["confirmed"]["start"] == 630
    assert client.delete(f"/api/team/rooms/{rid}/confirmed").json()["room"]["confirmed"] is None
    gone = client.delete(f"/api/team/rooms/{rid}/members/nobody")
    assert gone.status_code == 404 and gone.json()["detail"] == "이미 방에 없는 사람입니다"
    myself = client.delete(f"/api/team/rooms/{rid}/members/{fixed['room']['members'][0]['id']}")
    assert myself.status_code == 400 and myself.json()["detail"] == "입력한 값을 다시 확인해 주세요"
    assert client.delete(f"/api/team/rooms/{rid}").json()["rooms"] == []
    assert client.delete("/api/team").json()["consented"] is False


def test_leave_route(client):
    rid = client.post("/api/team/rooms", json={**ROOM, "me": ME, "agree": True}).json()["room"]["id"]
    assert client.delete(f"/api/team/rooms/{rid}/me").json()["rooms"] == []
    assert client.get(f"/api/team/rooms/{rid}").status_code == 404


def test_values_the_screen_should_never_send(client, fake):
    bad = [
        {"dates": []}, {"dates": [f"2027-01-{d:02d}" for d in range(1, 16)]}, {"dates": ["2027-02-30"]}, {"dates": ["내일"]},
        {"from": 605}, {"from": 720, "to": 720}, {"to": 1470}, {"length": 45}, {"length": 150}, {"name": ""}, {"me": {"name": ""}}, {"me": {}},
    ]
    for more in bad:
        answer = client.post("/api/team/rooms", json={**ROOM, "me": ME, "agree": True, **more})
        assert answer.status_code in (400, 422), more
    assert fake.calls == []
    assert client.get("/api/team/rooms/bad id!").status_code == 422
    rid = client.post("/api/team/rooms", json={**ROOM, "me": ME, "agree": True}).json()["room"]["id"]
    assert client.put(f"/api/team/rooms/{rid}/confirmed", json={"date": DATES[0], "start": 615}).status_code == 422
    assert client.put(f"/api/team/rooms/{rid}/slots", json={"slots": {DATES[0]: "11"}}).status_code == 400
    assert client.put(f"/api/team/rooms/{rid}/slots", json={}).status_code == 422


def test_errors_are_sentences(client, fake, sit):
    made = client.post("/api/team/rooms", json={**ROOM, "me": ME, "agree": True}).json()["room"]
    guest = sit("민준")
    service.join(made["code"], guest.card(), agree=True)
    refused = client.delete(f"/api/team/rooms/{made['id']}")
    assert refused.status_code == 403 and refused.json()["detail"] == "방장만 할 수 있습니다"
    wrong = client.post("/api/team/join", json={"code": "ZZZZ9999", "me": ME})
    assert wrong.status_code == 404 and "코드" in wrong.json()["detail"]
    fake.down = True
    answer = client.put(f"/api/team/rooms/{made['id']}/slots", json={"slots": None})
    assert answer.status_code == 503 and "인터넷" in answer.json()["detail"]
    assert "인터넷" in client.get("/api/team?live=1").json()["error"]


def test_status_block_does_not_call_the_server_without_rooms(fake):
    assert api.status_summary() == {"available": True, "rooms": 0, "waiting": 0, "next": None, "updatedAt": None, "calendar": None} and fake.calls == []


@pytest.mark.skipif(sys.platform != "win32", reason="맥에서는 로그인 키체인을 건드린다")
def test_key_is_locked_on_disk(monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "C0_Platform_agent"))
    real = importlib.reload(vault)                        # conftest 의 흉내를 걷은 원래 것
    try:
        assert real.get() is None
        key = real.new()
        assert len(key) == 43 and real.get() is None       # 만들기만 해서는 금고에 들어가지 않는다
        real.put(key)
        assert real.get() == key
        assert key.encode() not in real._file().read_bytes()
        real._file().write_bytes(b"broken")
        with pytest.raises(real.Unreadable):              # 못 읽는 것과 없는 것은 다르다 — 없는 것으로 보면 들어 있던 방을 잃는다 (2026-12-31)
            real.get()
        real.delete()
        assert real.get() is None and not real._file().exists()
    finally:
        real.delete()
    assert service.vault is vault
