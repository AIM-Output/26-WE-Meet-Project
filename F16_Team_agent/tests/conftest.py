"""테스트 공통 — 임시 data/ 를 쓰고, 바깥으로는 아무것도 보내지 않는다. 서버는 FakeServer 가 흉내 낸다.
방은 여럿이 쓰는 것이라 PC 도 여러 대를 흉내 낸다 — sit('민준') 으로 자리를 옮겨 앉는다."""
import copy
import os
import socket
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

os.environ["F16_DATA_DIR"] = str(Path(tempfile.mkdtemp(prefix="f16test_")) / "data")
os.environ["UNIVUS_SERVER_URL"] = "http://127.0.0.1:9"     # 아무도 듣지 않는 곳 — 흉내를 빠뜨린 테스트가 진짜 서버로 가지 않게
# http.server 는 뜰 때 자기 이름을 찾는데, 맥에서는 그것이 한 번에 몇 초씩 걸린다 — 이 PC 안의 시험 서버에는 필요 없다
socket.getfqdn = lambda name="": name or "localhost"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from team import config as C  # noqa: E402
from team import server, service, slots, vault  # noqa: E402
from team.server import Failed  # noqa: E402


REAL_CALL = server.call                                    # 아래에서 흉내로 바꾸기 전의 것 (test_server.py)


def day(n: int) -> str:
    """방의 날짜(한국 시각) — 오늘에서 n 일 뒤."""
    return (datetime.now(slots.KST) + timedelta(days=n)).date().isoformat()


DATES = [day(3), day(4), day(5)]
ROOM = {"name": "캡스톤 3조", "dates": DATES, "from": 600, "to": 720, "length": 60}      # 10:00~12:00 — 하루에 네 칸


class FakeServer:
    """server/src/routes/rooms.ts 의 답을 흉내 낸다 — 방과 참여자를 그대로 들고 있다. calls 에 부른 것이 남는다."""

    def __init__(self):
        self.calls, self.users, self.rooms, self.down, self.n = [], set(), {}, False, 0

    def _new(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def _view(self, room: dict, key: str) -> dict:
        members = [{"id": m["id"], "name": m["name"], "dept": m["dept"], "sid": m["sid"], "isHost": m["key"] == room["host"],
                    "isMe": m["key"] == key, "slots": copy.deepcopy(m["slots"]), "answeredAt": m["answeredAt"], "joinedAt": m["joinedAt"]}
                   for m in room["members"]]
        return {"room": {**self._brief(room, key), "members": members}}

    def _brief(self, room: dict, key: str) -> dict:
        return {**{k: copy.deepcopy(room[k]) for k in ("id", "name", "code", "dates", "from", "to", "length", "confirmed", "rev",
                                                        "createdAt", "expiresAt")}, "isHost": room["host"] == key}

    def _mine(self, room_id: str, key: str, host: bool = False) -> dict:
        room = self.rooms.get(room_id)
        if not room or all(m["key"] != key for m in room["members"]):
            raise Failed("room_not_found", "방을 찾을 수 없습니다. 닫혔거나 내보내졌을 수 있습니다", 404)
        if host and room["host"] != key:
            raise Failed("not_host", "방장만 할 수 있습니다", 403)
        return room

    def _member(self, key: str, me: dict) -> dict:
        return {"key": key, "id": self._new("m"), "name": me["name"], "dept": me.get("dept", ""), "sid": me.get("sid", ""),
                "slots": None, "answeredAt": None, "joinedAt": f"2026-12-31T00:00:{self.n:02d}.000Z"}

    def _leave(self, room: dict, key: str) -> None:
        room["members"] = [m for m in room["members"] if m["key"] != key]
        room["rev"] += 1
        if not room["members"]:
            del self.rooms[room["id"]]
        elif room["host"] == key:
            room["host"] = room["members"][0]["key"]

    def __call__(self, method, path, key, body=None):
        self.calls.append((method, path, body))
        if self.down:
            raise Failed("offline", "서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요")
        if (method, path) == ("POST", "/v1/users"):
            self.users.add(key)
            return {"user": {"id": "u"}}
        if key not in self.users:
            raise Failed("unknown_user", "등록되지 않은 기기입니다", 401)
        path, _, query = path.partition("?")
        parts = path.removeprefix("/v1/rooms").strip("/").split("/") if path != "/v1/rooms" else []
        match method, parts:
            case "POST", []:
                room = {"id": self._new("r"), "code": f"CODE{self._new('')[-4:].zfill(4)}", "confirmed": None, "rev": 1, "host": key,
                        "createdAt": f"2026-12-31T00:00:{self.n:02d}.000Z", "expiresAt": "2999-01-01T00:00:00.000Z",
                        **{k: body[k] for k in ("name", "dates", "from", "to", "length")}, "members": [self._member(key, body["me"])]}
                self.rooms[room["id"]] = room
            case "POST", ["join"]:
                room = next((r for r in self.rooms.values() if r["code"] == body["code"]), None)
                if room is None:
                    raise Failed("code_not_found", "코드를 다시 확인해 주세요. 방이 닫혔을 수도 있습니다", 404)
                if all(m["key"] != key for m in room["members"]):
                    if len(room["members"]) >= C.MAX_MEMBERS:
                        raise Failed("room_full", f"이 방은 {C.MAX_MEMBERS}명이 다 찼습니다", 409)
                    room["members"].append(self._member(key, body["me"]))
                    room["rev"] += 1
            case "GET", []:
                return {"rooms": [self._brief(r, key) for r in self.rooms.values() if any(m["key"] == key for m in r["members"])]}
            case "DELETE", []:
                for room in [r for r in self.rooms.values() if any(m["key"] == key for m in r["members"])]:
                    self._leave(room, key)
                self.users.discard(key)
                return {"ok": True}
            case "GET", [room_id]:
                room = self._mine(room_id, key)
                if query == f"rev={room['rev']}":
                    return {"same": True, "rev": room["rev"]}
            case "PUT", [room_id, "me"]:
                room = self._mine(room_id, key)
                me = next(m for m in room["members"] if m["key"] == key)
                me.update({k: v for k, v in body.items() if k in ("name", "dept", "sid", "slots")})
                if "slots" in body:
                    me["answeredAt"] = body["slots"] and "2026-12-31T01:00:00.000Z"
                room["rev"] += 1
            case "DELETE", [room_id, "me"]:
                self._leave(self._mine(room_id, key), key)
                return {"ok": True}
            case "PUT", [room_id, "confirmed"]:
                room = self._mine(room_id, key, host=True)
                room["confirmed"] = {"length": room["length"], **body, "at": f"2026-12-31T02:00:{room['rev']:02d}.000Z"}
                room["rev"] += 1
            case "DELETE", [room_id, "confirmed"]:
                room = self._mine(room_id, key, host=True)
                room["confirmed"], room["rev"] = None, room["rev"] + 1
            case "PATCH", [room_id]:
                room = self._mine(room_id, key, host=True)
                room.update(body)
                room["rev"] += 1
            case "POST", [room_id, "code"]:
                room = self._mine(room_id, key, host=True)
                room["code"], room["rev"] = f"NEW{self._new('')[-5:].zfill(5)}", room["rev"] + 1
            case "DELETE", [room_id, "members", member_id]:
                room = self._mine(room_id, key, host=True)
                who = next((m for m in room["members"] if m["id"] == member_id), None)
                if who is None:
                    raise Failed("member_not_found", "이미 방에 없는 사람입니다", 404)
                if who["key"] == key:
                    raise Failed("invalid_field", "나 자신은 내보낼 수 없습니다. 방에서 나가기를 써 주세요", 400)
                room["members"] = [m for m in room["members"] if m["id"] != member_id]
                room["code"], room["rev"] = f"NEW{self._new('')[-5:].zfill(5)}", room["rev"] + 1
            case "DELETE", [room_id]:
                del self.rooms[self._mine(room_id, key, host=True)["id"]]
                return {"ok": True}
            case _:
                raise AssertionError(f"흉내에 없는 요청: {method} {path}")
        return self._view(room, key)

    def asked(self) -> list[str]:
        """부른 것들 — 'GET /v1/rooms' 처럼."""
        return [f"{method} {path}" for method, path, _ in self.calls]


class PC:
    """한 사람의 PC — 적어 둔 것 · 열쇠 · 캘린더 · 알림 센터가 저마다 따로다."""

    def __init__(self, name: str, home: Path):
        self.name, self.state, self.keys = name, home / f"{name}.json", {}
        self.notes: list[dict] = []                       # 알림 센터에 들어온 것
        self.events: dict[str, dict] = {}                 # 캘린더 — {origin: 일정}
        self.busy: list[dict] = []                        # 수업 · 시험 · 내 일정
        self.asked: list[tuple[str, str]] = []            # 캘린더에 물은 기간
        self.profile = None
        self.broken = False                               # 캘린더가 잠겼다
        self.made = 0                                     # 만든 열쇠의 수

    def new_key(self) -> str:
        """새 열쇠 — 만들 때마다 다르다. 금고에 두는 것은 service 가 서버의 답을 받은 뒤에 한다."""
        self.made += 1
        return f"key-of-{self.name}-{self.made}"

    def card(self) -> dict:
        return {"name": self.name, "dept": "", "sid": ""}

    def hooks(self) -> service.Hooks:
        def busy(start, end):
            self.asked.append((start, end))
            return self.busy

        def put(origin, fields):
            if self.broken:
                raise RuntimeError("database is locked")
            self.events[origin] = fields

        def drop(origin):
            if self.broken:
                raise RuntimeError("database is locked")
            self.events.pop(origin, None)
        return service.Hooks(busy=busy, profile=lambda: self.profile, notify=self.notes.append, put_event=put, drop_event=drop)


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    out = FakeServer()
    monkeypatch.setattr(server, "call", out)
    monkeypatch.setattr(service, "_next", 0.0)
    monkeypatch.setattr(service, "_working", False)
    return out


@pytest.fixture
def sit(monkeypatch, tmp_path):
    """sit('민준') — 그 사람의 PC 앞에 앉는다. 같은 이름이면 같은 PC 다."""
    pcs: dict[str, PC] = {}

    def at(name: str) -> PC:
        pc = pcs.setdefault(name, PC(name, tmp_path))
        monkeypatch.setattr(C, "DATA_DIR", tmp_path)
        monkeypatch.setattr(C, "STATE", pc.state)
        monkeypatch.setattr(vault, "get", lambda: pc.keys.get("key"))
        monkeypatch.setattr(vault, "new", pc.new_key)
        monkeypatch.setattr(vault, "put", lambda key: pc.keys.update(key=key))
        monkeypatch.setattr(vault, "delete", pc.keys.clear)
        monkeypatch.setattr(service, "hooks", pc.hooks())
        return pc
    return at


@pytest.fixture(autouse=True)
def me(sit):
    """새 PC — 적어 둔 것도 열쇠도 없다."""
    return sit("유진")


@pytest.fixture
def pair(sit, fake):
    """유진이 방을 만들고 민준이 들어왔다 — (방 id, 유진의 PC, 민준의 PC). 유진의 자리에 앉은 채로 돌려준다."""
    host = sit("유진")
    room = service.create(ROOM, host.card(), agree=True)["room"]
    guest = sit("민준")
    service.join(room["code"], guest.card(), agree=True)
    sit("유진")
    service.refresh()
    fake.calls.clear()
    host.notes.clear()
    return room["id"], host, guest
