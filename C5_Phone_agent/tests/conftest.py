"""테스트 공통 — 임시 data/ 를 쓰고, 바깥으로는 아무것도 보내지 않는다. 서버는 FakeServer 가 흉내 낸다."""
import os
import socket
import sys
import tempfile
from pathlib import Path

os.environ["C5_DATA_DIR"] = str(Path(tempfile.mkdtemp(prefix="c5test_")) / "data")
os.environ["UNIVUS_SERVER_URL"] = "http://127.0.0.1:9"     # 아무도 듣지 않는 곳 — 흉내를 빠뜨린 테스트가 진짜 서버로 가지 않게
# http.server 는 뜰 때 자기 이름을 찾는데, 맥에서는 그것이 한 번에 몇 초씩 걸린다 — 이 PC 안의 시험 서버에는 필요 없다
socket.getfqdn = lambda name="": name or "localhost"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from phone import config as C  # noqa: E402
from phone import server, service, vault  # noqa: E402

PHONE = {"id": "p1", "name": "갤럭시", "linkedAt": "2026-12-30T07:00:00.000Z", "lastSeenAt": "2026-12-30T07:00:00.000Z", "push": True}


class FakeServer:
    """server/src/routes/phones.ts 의 답을 흉내 낸다. calls 에 부른 것이 남는다."""

    def __init__(self):
        self.calls, self.phones, self.waiting, self.registered, self.down = [], [], None, False, False
        self.kept = {}                                    # 맡아 둔 자료 — {종류: 자료}

    def __call__(self, method, path, key, body=None):
        self.calls.append((method, path, body))
        if self.down:
            raise server.Failed("offline", "서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요")
        if path == "/v1/users":
            self.registered = True
            return {"user": {"id": "u"}}
        if not self.registered:
            raise server.Failed("unknown_user", "등록되지 않은 기기입니다", 401)
        match method, path:
            case "GET", "/v1/phones":
                return {"phones": list(self.phones), "code": self.waiting}
            case "POST", "/v1/phones/code":
                self.waiting = {"waiting": None}
                return {"code": "AB2CD3EF", "expiresIn": 300}
            case "POST", "/v1/phones/allow":
                self.phones, self.waiting = [dict(PHONE)], None
            case "POST", "/v1/phones/test":
                return {"sent": 1, "failed": 0}
            case "DELETE", "/v1/phones/code":
                self.waiting = None
                return {"ok": True}
            case "PUT", "/v1/phones/sync":
                self.kept = {p: (body.get("data") or {}).get(p, self.kept.get(p)) for p in body["picks"]} if self.phones else {}
            case "DELETE", "/v1/phones":
                self.phones, self.registered = [], False
            case "DELETE", _:
                self.phones = [p for p in self.phones if not path.endswith(p["id"])]
        return {"phones": list(self.phones)}

    def sent(self):
        """올린 것들 — PUT 의 본문."""
        return [body for method, path, body in self.calls if (method, path) == ("PUT", "/v1/phones/sync")]


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    """새 PC — 적어 둔 것도 열쇠도 없다."""
    C.STATE.unlink(missing_ok=True)
    keys = {}
    monkeypatch.setattr(vault, "get", lambda: keys.get("key"))
    monkeypatch.setattr(vault, "create", lambda: keys.setdefault("key", "k" * 43))
    monkeypatch.setattr(vault, "delete", keys.clear)
    monkeypatch.setattr(service, "_next", 0.0)
    out = FakeServer()
    monkeypatch.setattr(server, "call", out)
    return out


@pytest.fixture
def connected(fake):
    """과제와 일정을 골라 휴대폰 한 대를 연결한 PC."""
    service.set_picks(["assignments", "schedule"], agree=True)
    service.new_code()
    service.allow("12")
    fake.calls.clear()
    return fake
