"""팀플(app/team.py) — 확정된 시간이 진짜 캘린더(C1)와 알림 센터(F1)에 들어가는 이음매 · 흩어져 있는 같은 값 (F16).
방과 되는 시간의 규칙은 F16_Team_agent/tests 가 본다. 여기서는 서버에 아무것도 보내지 않는다."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402
from app import calendar_events, main, team  # noqa: E402

service = team.f16.service
S = service.S
T = service.C                                     # F16 의 config


def room(rev, confirmed=None, answered=0, name="캡스톤 3조"):
    """서버가 준 방 — 내가 방장이고 민준이 들어와 있다."""
    members = [{"id": "m1", "name": "하람", "dept": "", "sid": "", "isHost": True, "isMe": True, "slots": None, "answeredAt": None, "joinedAt": "a"},
               {"id": "m2", "name": "민준", "dept": "", "sid": "", "isHost": False, "isMe": False,
                "slots": {"2027-01-05": "1100"} if answered else None, "answeredAt": None, "joinedAt": "b"}]
    return {"id": "r1", "name": name, "code": "ABCD2345", "dates": ["2027-01-05"], "from": 600, "to": 720, "length": 60, "confirmed": confirmed,
            "rev": rev, "isHost": True, "createdAt": "2026-12-31T00:00:00.000Z", "expiresAt": "2999-01-01T00:00:00.000Z", "members": members}


def when(start, place=""):
    return {"date": "2027-01-05", "start": start, "length": 60, "place": place, "note": "", "at": "2026-12-31T01:00:00.000Z"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """빈 PC — 팀플이 적어 두는 것 · 캘린더 · 알림 센터가 전부 임시 폴더에 있다."""
    from bachelor import store as f1store
    from calendar_core import config as c1config, store as c1store
    monkeypatch.setattr(T, "DATA_DIR", tmp_path)
    monkeypatch.setattr(T, "STATE", tmp_path / "team.json")
    monkeypatch.setattr(c1config, "DB_PATH", tmp_path / "univus.db")
    monkeypatch.setattr(f1store.C, "DATA_DIR", tmp_path)
    monkeypatch.setattr(f1store.C, "DB_PATH", tmp_path / "academic.db")
    monkeypatch.setattr(f1store.C, "ensure_dirs", lambda: None)

    def no_server(*args, **kwargs):
        raise AssertionError("이 테스트는 서버에 묻지 않는다")
    monkeypatch.setattr(service.server, "call", no_server)
    c1store.init()
    return c1store, f1store


def notes(f1store):
    with f1store.connect() as con:
        return [dict(r) for r in con.execute("SELECT id, kind, ref_id, title, body, href, read_at FROM notifications ORDER BY rowid")]


def test_routes_and_status_block():
    paths = main.app.openapi()["paths"].keys()
    assert {"/api/team", "/api/team/rooms", "/api/team/join", "/api/team/rooms/{room_id}", "/api/team/rooms/{room_id}/slots",
            "/api/team/rooms/{room_id}/autofill", "/api/team/rooms/{room_id}/me", "/api/team/rooms/{room_id}/confirmed",
            "/api/team/rooms/{room_id}/code", "/api/team/rooms/{room_id}/members/{member_id}"} <= paths
    source = Path(main.__file__).read_text(encoding="utf-8")
    assert '"team": team.status(),' in source[source.index("def get_status()"):source.index('@app.post("/api/update/dismiss")')]


def test_status_block_without_rooms_stays_on_this_pc(home):
    assert team.status() == {"available": True, "rooms": 0, "waiting": 0, "next": None, "updatedAt": None, "calendar": None}


def test_fill_reads_the_same_events_as_the_free_time_planner():
    assert service.hooks.busy is main._busy_events        # 수업 · 시험 · 내 일정 — 공강 계산(F8)과 같은 것
    assert service.hooks.profile is team.get_profile


def test_confirmed_time_becomes_my_calendar_event(home):
    c1store, _ = home
    service._keep(room(1))
    assert c1store.list_events() == []
    service._keep(room(2, when(840, "공대 7호관 302호")))
    event = c1store.find_by_origin("team:r1")
    assert event["title"] == "캡스톤 3조" and event["allDay"] is False
    assert event["start"] == S.local("2027-01-05", 840).isoformat(timespec="seconds")
    assert event["end"] == S.local("2027-01-05", 900).isoformat(timespec="seconds")
    assert event["extendedProps"] == {**event["extendedProps"], "kind": "user", "category": "team", "categoryLabel": "팀플", "isTodo": False,
                                      "memo": "장소: 공대 7호관 302호\n팀플 방에서 정한 시간입니다"}
    assert [e["id"] for e in calendar_events.collect((), "2027-01-01", "2027-01-31")] == [event["id"]]       # 캘린더 · 브리핑 · 휴대폰이 읽는 길

    c1store.update_event(int(event["id"]), {"category": "personal"})            # 내가 분류를 바꿨다
    service._keep(room(3, when(600)))
    moved = c1store.find_by_origin("team:r1")
    assert moved["id"] == event["id"] and len(c1store.list_events()) == 1       # 새로 만들지 않고 고친다
    assert moved["start"] == S.local("2027-01-05", 600).isoformat(timespec="seconds")
    assert moved["extendedProps"]["category"] == "personal" and moved["extendedProps"]["memo"] == "팀플 방에서 정한 시간입니다"

    service._keep(room(4))
    assert c1store.list_events() == []                                          # 방장이 확정을 취소했다


def test_event_i_deleted_stays_deleted(home):
    c1store, _ = home
    service._keep(room(1))
    service._keep(room(2, when(840)))
    c1store.delete_event(int(c1store.find_by_origin("team:r1")["id"]))
    service._calendar("r1")
    service._keep(room(3, when(840), answered=1))                               # 확정은 그대로다
    assert c1store.list_events() == []


def test_notices_reach_the_notification_center(home):
    _, f1store = home
    service._keep(room(1))
    service._keep(room(2, answered=1))
    service._keep(room(3, when(840, "302호"), answered=1), mine=True)            # 내가 확정했다 — 알리지 않는다
    service._keep(room(4, when(600, "302호"), answered=1))                       # 다른 PC 에서 바꿨다 (방장이 나라도 알린다)
    got = notes(f1store)
    assert [(n["id"], n["kind"], n["ref_id"], n["href"]) for n in got] == [
        ("team:r1:answers", "team", "r1", "/team?room=r1"), ("team:r1:when:4", "team", "r1", "/team?room=r1")]
    assert (got[0]["title"], got[0]["body"]) == ("‘캡스톤 3조’ 방에서 1명이 되는 시간을 냈습니다", "아직 1명이 남았습니다")
    assert got[1]["title"] == "팀플 시간이 바뀌었습니다" and got[1]["body"] == "캡스톤 3조 · 1월 5일(화) 10:00–11:00 · 302호"


def test_answer_notice_is_rewritten_not_piled_up(home):
    _, f1store = home
    service._notify({"id": "team:r1:answers", "upsert": True, "ref": "r1", "href": "/team?room=r1", "title": "1명", "body": "아직 2명"})
    service._notify({"id": "team:r1:answers", "upsert": True, "ref": "r1", "href": "/team?room=r1", "title": "2명", "body": "아직 1명"})
    assert [(n["id"], n["title"]) for n in notes(f1store)] == [("team:r1:answers", "2명")]


def test_values_kept_in_two_places_agree():
    """서버와 앱이 같은 한도를 따로 적어 둔다 — 한쪽만 바꾸면 화면은 받는데 서버가 거절한다."""
    server = C.PROJECT_ROOT / "server"
    public, = re.findall(r'"PUBLIC_URL":\s*"([^"]+)"', (server / "wrangler.jsonc").read_text(encoding="utf-8"))
    assert f'or "{public}")' in (C.F16_AGENT_DIR / "team" / "config.py").read_text(encoding="utf-8")
    rooms = (server / "src" / "routes" / "rooms.ts").read_text(encoding="utf-8")
    for name, value in (("ROOM_NAME_MAX", T.ROOM_NAME_MAX), ("NAME_MAX", T.NAME_MAX), ("DEPT_MAX", T.DEPT_MAX), ("SID_MAX", T.SID_MAX),
                        ("PLACE_MAX", T.PLACE_MAX), ("NOTE_MAX", T.NOTE_MAX), ("STEP", T.STEP), ("MAX_DATES", T.MAX_DATES),
                        ("MAX_MEMBERS", T.MAX_MEMBERS), ("MAX_ROOMS", T.MAX_ROOMS), ("AHEAD_DAYS", T.AHEAD_DAYS)):
        assert re.search(rf"^(?:export )?const {name} = {value};", rooms, re.M), name
    assert f"const MAX_LENGTH = {T.MAX_LENGTH // 60} * 60;" in rooms
    assert f"export const ROOM_CODE_LENGTH = {T.CODE_LENGTH};" in (server / "src" / "lib" / "crypto.ts").read_text(encoding="utf-8")


def test_team_notices_go_to_the_phone_with_the_schedule():
    from phone.picks import PICK_OF               # type: ignore[import-not-found]
    assert PICK_OF["team"] == "schedule"          # 정해진 시간은 내 일정이 되어 '일정'의 자료에도 들어 있다
