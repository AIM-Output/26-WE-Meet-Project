"""라우터의 모양 · 열쇠 금고(이 PC 의 진짜 금고, 임시 폴더에)."""
import importlib
import sys
from pathlib import Path

import pytest
from conftest import PHONE
from fastapi import FastAPI
from fastapi.testclient import TestClient

from phone import api, service, vault


@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    app.include_router(api.build_router(lambda now, since: ([], [], {})))
    return TestClient(app)


def test_whole_story(client, fake):
    assert client.get("/api/phone").json()["phones"] == []
    refused = client.post("/api/phone/code")
    assert refused.status_code == 409 and "동의" in refused.json()["detail"]
    assert client.put("/api/phone/picks", json={"picks": ["schedule"]}).status_code == 409
    assert client.put("/api/phone/picks", json={"picks": ["성적"], "agree": True}).status_code == 422
    chosen = client.put("/api/phone/picks", json={"picks": ["exams", "schedule"], "agree": True}).json()
    assert chosen["consented"] and chosen["picks"] == ["schedule", "exams"]
    assert client.post("/api/phone/code").json()["code"] == "AB2CD3EF"
    assert client.get("/api/phone?live=1").json()["code"]["waiting"] is None
    assert client.delete("/api/phone/code").json() == {"ok": True}
    assert client.post("/api/phone/allow", json={"check": "37"}).json()["phones"] == [PHONE]
    assert client.post("/api/phone/test").json() == {"sent": 1, "failed": 0}
    assert client.delete("/api/phone/p1").json()["phones"] == []
    assert client.delete("/api/phone").json()["consented"] is False


def test_errors_are_sentences(client, fake):
    service.set_picks(["schedule"], agree=True)
    fake.down = True
    answer = client.post("/api/phone/code")
    assert answer.status_code == 503 and "인터넷" in answer.json()["detail"]


def test_status_block_does_not_call_the_server(fake):
    assert api.status_summary(lambda now, since: ([], [], {})) == {"available": True, "phones": 0} and fake.calls == []


@pytest.mark.skipif(sys.platform != "win32", reason="맥에서는 로그인 키체인을 건드린다")
def test_key_is_locked_on_disk(monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "C0_Platform_agent"))
    real = importlib.reload(vault)                        # conftest 의 흉내를 걷은 원래 것
    try:
        assert real.get() is None
        key = real.create()
        assert len(key) == 43 and real.get() == key
        assert key.encode() not in real._file().read_bytes()
        real._file().write_bytes(b"broken")
        assert real.get() is None                         # 못 읽으면 없는 것과 같다
        real.delete()
        assert real.get() is None and not real._file().exists()
    finally:
        real.delete()
    assert service.vault is vault
