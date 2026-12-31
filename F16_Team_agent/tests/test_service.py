"""팀플 방 (service.py) — 동의 · 들어가기 · 되는 시간 · 확정이 캘린더와 알림으로 옮겨지는 것 · 뒤에서 확인하기."""
import json
import threading

import pytest
from conftest import DATES, ROOM, day

from team import config as C
from team import service, slots as S, vault
from team.server import Failed


def titles(pc):
    return [n["title"] for n in pc.notes]


def check(pc_name, sit):
    """그 사람의 PC 가 뒤에서 한 번 확인한다."""
    pc = sit(pc_name)
    service.refresh()
    return pc


# ---------------------------------------------------------------- 들어가기 전

def test_nothing_is_sent_before_entering_a_room(fake, me):
    assert service.view() == service.view(live=True)
    assert service.view()["rooms"] == [] and service.view()["consented"] is False
    assert service.summary() == {"rooms": 0, "waiting": 0, "next": None, "updatedAt": None, "calendar": None}
    service.tick()
    assert fake.calls == [] and not C.STATE.exists() and vault.get() is None


def test_first_room_needs_consent(fake, me):
    with pytest.raises(Failed) as e:
        service.create(ROOM, me.card())
    assert e.value.status == 409 and "동의" in e.value.message and fake.calls == []
    with pytest.raises(Failed):
        service.join("ABCD2345", me.card())
    assert fake.calls == [] and vault.get() is None

    made = service.create(ROOM, me.card(), agree=True)
    assert fake.asked() == ["POST /v1/users", "POST /v1/rooms"]
    assert made["room"]["isHost"] and made["room"]["members"][0]["name"] == "유진"
    assert service.view()["consented"] is True
    service.create({**ROOM, "name": "둘째 방"}, me.card())                 # 한 번 동의했으면 다시 묻지 않는다
    assert [r["name"] for r in service.view()["rooms"]] == ["둘째 방", "캡스톤 3조"]
    assert fake.asked().count("POST /v1/users") == 1       # 이 PC 를 등록하는 것도 처음 한 번뿐이다


def test_key_is_kept_only_after_the_server_takes_it(fake, me):
    """처음 등록하지 못했으면 열쇠를 남기지 않는다 — 남기면 그 뒤로 화면을 열 때마다 서버가 '이 PC 를 모른다'고만 답한다."""
    fake.down = True
    with pytest.raises(Failed) as e:
        service.create(ROOM, me.card(), agree=True)
    assert "인터넷" in e.value.message and vault.get() is None
    fake.calls.clear()
    shown = service.view(live=True)                        # 열쇠가 없으니 서버에 묻지 않는다
    service.tick()
    assert shown["rooms"] == [] and shown["error"] is None and shown["consented"] is True and fake.calls == []

    fake.down = False
    made = service.create(ROOM, me.card())                 # 동의는 이미 했다
    assert made["room"]["isHost"] and vault.get() == "key-of-유진-2" and fake.users == {"key-of-유진-2"}


def test_new_consent_text_asks_again(me, monkeypatch):
    service.create(ROOM, me.card(), agree=True)
    monkeypatch.setattr(C, "CONSENT_VERSION", "2099-01-01")
    assert service.view()["consented"] is False
    with pytest.raises(Failed):
        service.create(ROOM, me.card())
    assert len(service.view()["rooms"]) == 1               # 들어가 있던 방은 그대로 쓴다


def test_name_card(fake, me):
    me.profile = {"department": "인공지능학부", "admissionYear": 2022}
    assert service.view()["card"] == {"name": "", "dept": "인공지능학부", "sid": "22학번"}      # 이름은 프로필에 없다
    with pytest.raises(Failed) as e:
        service.create(ROOM, {"name": "  ", "dept": "인공지능학부"}, agree=True)
    assert e.value.status == 400 and "이름" in e.value.message and fake.calls == []

    service.create(ROOM, {"name": " 김 \n 유진 ", "dept": "인공지능학부", "sid": "220000"}, agree=True)
    sent = fake.calls[-1][2]["me"]
    assert sent == {"name": "김 유진", "dept": "인공지능학부", "sid": "220000"} == service.view()["card"]
    me.profile = {"department": "다른 학과", "admissionYear": 2020}
    assert service.view()["card"]["dept"] == "인공지능학부"       # 적어 둔 이름표가 먼저다


def test_join_by_code(fake, sit):
    host = sit("유진")
    code = service.create(ROOM, host.card(), agree=True)["room"]["code"]
    guest = sit("민준")
    with pytest.raises(Failed) as e:
        service.join("ABC", guest.card(), agree=True)
    assert e.value.status == 400 and fake.asked().count("POST /v1/users") == 1      # 자릿수가 틀리면 서버에 묻지 않는다
    with pytest.raises(Failed) as e:
        service.join("ZZZZ9999", guest.card(), agree=True)
    assert e.value.status == 404 and service.view()["rooms"] == []

    joined = service.join(f" {code[:4].lower()}-{code[4:]} ", guest.card())
    assert fake.calls[-1][2]["code"] == code
    assert [m["name"] for m in joined["room"]["members"]] == ["유진", "민준"] and not joined["room"]["isHost"]
    assert service.view()["rooms"][0]["members"] == 2 and guest.notes == []


# ---------------------------------------------------------------- 되는 시간

def test_slots_go_up_as_zeros_and_ones(fake, pair, sit):
    rid, host, guest = pair
    shown = service.set_slots(rid, {DATES[0]: "1100"})
    assert fake.calls[-1] == ("PUT", f"/v1/rooms/{rid}/me", {"slots": {DATES[0]: "1100", DATES[1]: "0000", DATES[2]: "0000"}})
    assert shown["heat"][DATES[0]] == [1, 1, 0, 0] and shown["best"][0]["count"] == 1
    assert service.view()["rooms"][0] == {**service.view()["rooms"][0], "answered": 1, "mine": True}

    sit("민준")
    both = service.set_slots(rid, {DATES[0]: "0110", DATES[2]: "1111"})
    assert both["heat"][DATES[0]] == [1, 2, 1, 0]
    assert both["best"] == []                              # 둘이 한 시간을 이어서 되는 때가 없다
    assert service.set_slots(rid, None)["room"]["members"][1]["slots"] is None


def test_slots_that_do_not_fit_never_leave_this_pc(fake, pair):
    rid, _, _ = pair
    for bad in ({DATES[0]: "11"}, {day(9): "1100"}, {DATES[0]: "abcd"}):
        with pytest.raises(Failed) as e:
            service.set_slots(rid, bad)
        assert e.value.status == 400
    with pytest.raises(Failed) as e:
        service.set_slots("no-such-room", {DATES[0]: "1100"})
    assert e.value.status == 404 and fake.calls == []


def test_fill_from_my_calendar_stays_on_this_pc(fake, pair):
    rid, host, _ = pair
    host.busy = [{"title": "자료구조", "start": S.local(DATES[0], 600).isoformat(), "end": S.local(DATES[0], 675).isoformat(),
                  "allDay": False, "extendedProps": {"kind": "class", "state": "scheduled"}}]
    out = service.autofill(rid)
    assert out == {"slots": {DATES[0]: "0001", DATES[1]: "1111", DATES[2]: "1111"},
                   "seen": {"classes": 1, "exams": 0, "events": 0, "allDay": 0}}
    assert host.asked == [(day(2), day(6))]                # 후보 날짜의 하루 앞뒤까지 읽는다
    assert fake.calls == [] and "자료구조" not in json.dumps(out, ensure_ascii=False)


def test_my_card_in_a_room(fake, pair):
    rid, _, _ = pair
    shown = service.set_card(rid, {"name": "김유진", "dept": "인공지능학부", "sid": "22학번"})
    assert shown["room"]["members"][0]["name"] == "김유진" and service.view()["card"]["name"] == "김유진"
    with pytest.raises(Failed):
        service.set_card(rid, {"name": ""})


# ---------------------------------------------------------------- 확정 → 캘린더 · 알림

def test_confirmed_time_lands_in_everyones_calendar(fake, pair, sit):
    rid, host, guest = pair
    shown = service.confirm(rid, DATES[1], 630, place=" 공대 7호관\n302호 ", note="노트북 지참")
    assert shown["room"]["confirmed"]["place"] == "공대 7호관 302호"
    start = S.local(DATES[1], 630)
    event = {"title": "캡스톤 3조", "start": start.isoformat(timespec="seconds"),
             "end": S.local(DATES[1], 690).isoformat(timespec="seconds"), "memo": "장소: 공대 7호관 302호\n노트북 지참\n팀플 방에서 정한 시간입니다"}
    assert host.events == {f"team:{rid}": event} and host.notes == []         # 내가 한 일은 알리지 않는다

    check("민준", sit)
    assert guest.events == {f"team:{rid}": event}
    assert len(guest.notes) == 1 and guest.notes[0]["title"] == "팀플 시간이 정해졌습니다"
    assert guest.notes[0]["body"] == f"캡스톤 3조 · {S.label(DATES[1], 630, 60)} · 공대 7호관 302호"
    assert guest.notes[0]["href"] == f"/team?room={rid}" and guest.notes[0]["ref"] == rid
    assert service.summary()["next"] == {"id": rid, "name": "캡스톤 3조", "date": DATES[1], "start": 630, "length": 60, "place": "공대 7호관 302호"}
    stamp = service.summary()["calendar"]
    assert stamp and sit("유진") and service.summary()["calendar"] == stamp       # 같은 확정을 넣은 두 PC 의 도장이 같다


def test_changes_and_cancellation_follow(fake, pair, sit):
    rid, host, guest = pair
    service.confirm(rid, DATES[1], 630, place="302호")
    check("민준", sit)

    sit("유진")
    service.confirm(rid, DATES[0], 600, length=90, place="302호")
    check("민준", sit)
    assert guest.events[f"team:{rid}"]["start"] == S.local(DATES[0], 600).isoformat(timespec="seconds")
    assert guest.events[f"team:{rid}"]["end"] == S.local(DATES[0], 690).isoformat(timespec="seconds")

    sit("유진")
    service.confirm(rid, DATES[0], 600, length=90, place="도서관 스터디룸")
    check("민준", sit)
    assert "도서관 스터디룸" in guest.events[f"team:{rid}"]["memo"]

    sit("유진")
    moved = service.summary()["calendar"]
    service.unconfirm(rid)
    assert host.events == {} and moved and service.summary()["calendar"] is None      # 캘린더가 바뀌면 도장도 바뀐다
    check("민준", sit)
    assert guest.events == {}
    assert titles(guest) == ["팀플 시간이 정해졌습니다", "팀플 시간이 바뀌었습니다", "팀플 장소 · 메모가 바뀌었습니다", "팀플 시간 확정이 취소되었습니다"]
    assert len({n["id"] for n in guest.notes}) == 4 and host.notes == []
    assert service.summary()["next"] is None


def test_an_event_i_deleted_is_not_put_back(fake, pair, sit):
    rid, host, guest = pair
    service.confirm(rid, DATES[1], 630)
    check("민준", sit)
    guest.events.clear()                                   # 캘린더에서 내가 지웠다
    service.refresh()
    service.room(rid)
    assert guest.events == {}

    sit("유진")
    service.rename(rid, name="캡스톤 최종 발표")            # 방 이름이 바뀌면 일정의 제목도 따라간다 — 지운 사람에게는 다시 생긴다
    assert host.events[f"team:{rid}"]["title"] == "캡스톤 최종 발표"
    check("민준", sit)
    assert guest.events[f"team:{rid}"]["title"] == "캡스톤 최종 발표" and len(guest.notes) == 1      # 이름만 바뀐 것은 알리지 않는다


def test_calendar_trouble_is_tried_again(fake, pair, sit, capsys):
    rid, host, guest = pair
    service.confirm(rid, DATES[1], 630)
    guest = sit("민준")
    guest.broken = True
    service.refresh()
    assert guest.events == {} and "database is locked" in capsys.readouterr().err
    assert len(guest.notes) == 1                           # 알림은 갔다
    guest.broken = False
    service.refresh()
    assert f"team:{rid}" in guest.events and len(guest.notes) == 1


def test_joining_a_room_that_already_has_a_time(fake, sit):
    host = sit("유진")
    room = service.create(ROOM, host.card(), agree=True)["room"]
    service.confirm(room["id"], DATES[0], 600)
    late = sit("서연")
    service.join(room["code"], late.card(), agree=True)
    assert f"team:{room['id']}" in late.events and late.notes == []


# ---------------------------------------------------------------- 방장에게 가는 알림

def test_host_hears_when_people_answer(fake, pair, sit):
    rid, host, _ = pair
    third = sit("서연")
    service.join(fake.rooms[rid]["code"], third.card(), agree=True)
    check("유진", sit)
    assert host.notes == []                                # 들어온 것만으로는 알리지 않는다

    sit("민준")
    service.set_slots(rid, {DATES[0]: "1100"})
    check("유진", sit)
    assert host.notes[-1] == {"id": f"team:{rid}:answers", "upsert": True, "ref": rid, "href": f"/team?room={rid}",
                              "title": "‘캡스톤 3조’ 방에서 1명이 되는 시간을 냈습니다", "body": "아직 2명이 남았습니다"}
    service.set_slots(rid, {DATES[0]: "1111"})             # 방장인 내가 낸 것은 알리지 않는다
    assert len(host.notes) == 1

    sit("서연")
    service.set_slots(rid, {DATES[0]: "0110"})
    check("유진", sit)
    assert host.notes[-1]["title"] == "‘캡스톤 3조’ 방의 3명이 모두 되는 시간을 냈습니다" and host.notes[-1]["id"] == f"team:{rid}:answers"
    assert sit("민준").notes == [] and sit("서연").notes == []      # 방장이 아니면 받지 않는다

    sit("유진")
    service.confirm(rid, DATES[0], 630)
    sit("민준")
    service.set_slots(rid, {DATES[0]: "0110"})
    count = len(check("유진", sit).notes)
    sit("서연")
    service.set_slots(rid, None)
    service.set_slots(rid, {DATES[0]: "0110"})
    assert len(check("유진", sit).notes) == count          # 확정한 뒤에는 조르지 않는다


def test_host_passes_on_when_leaving(fake, pair, sit):
    rid, host, guest = pair
    service.leave(rid)
    assert service.view()["rooms"] == [] and fake.rooms[rid]["host"] == "key-of-민준-1"
    check("민준", sit)
    assert titles(guest) == ["‘캡스톤 3조’ 방의 방장이 되었습니다"]
    assert service.view()["rooms"][0]["isHost"] is True


# ---------------------------------------------------------------- 방이 없어질 때

def test_kicked_or_closed_room_disappears_with_a_note(fake, pair, sit):
    rid, host, guest = pair
    service.confirm(rid, DATES[1], 630)
    check("민준", sit)
    sit("유진")
    member = next(m for m in service.room(rid)["room"]["members"] if not m["isMe"])
    kicked = service.kick(rid, member["id"])
    assert [m["name"] for m in kicked["room"]["members"]] == ["유진"]

    check("민준", sit)
    assert service.view()["rooms"] == []
    assert guest.notes[-1]["title"] == "‘캡스톤 3조’ 방이 닫혔습니다" and guest.notes[-1]["href"] == "/team"
    assert "캘린더에 넣은 일정은 그대로" in guest.notes[-1]["body"] and f"team:{rid}" in guest.events

    sit("유진")
    assert service.close(rid)["rooms"] == [] and rid not in fake.rooms
    assert host.notes == [] and f"team:{rid}" in host.events      # 내가 닫은 것은 알리지 않고, 일정은 남는다


def test_room_closed_while_i_am_looking_at_it(fake, pair, sit):
    rid, host, guest = pair
    service.close(rid)
    sit("민준")
    with pytest.raises(Failed) as e:
        service.room(rid)
    assert e.value.status == 404 and service.view()["rooms"] == [] and guest.notes == []


def test_expired_room_goes_quietly(fake, pair, sit):
    rid, host, guest = pair
    sit("민준")
    state = json.loads(C.STATE.read_text(encoding="utf-8"))
    state["rooms"][rid]["room"]["expiresAt"] = "2020-01-01T00:00:00.000Z"
    C.STATE.write_text(json.dumps(state), encoding="utf-8")
    del fake.rooms[rid]                                    # 서버가 날짜가 지난 방을 치웠다
    service.refresh()
    assert service.view()["rooms"] == [] and guest.notes == []


def test_leaving_keeps_my_calendar(fake, pair, sit):
    rid, host, guest = pair
    service.confirm(rid, DATES[1], 630)
    check("민준", sit)
    assert service.leave(rid)["rooms"] == []
    assert [m["name"] for m in fake.rooms[rid]["members"]] == ["유진"] and f"team:{rid}" in guest.events
    assert service.leave(rid)["rooms"] == []               # 이미 없는 방에서 나가도 오류가 아니다


def test_forget_erases_everything_but_my_calendar(fake, pair, sit):
    rid, host, guest = pair
    service.confirm(rid, DATES[1], 630)
    fake.down = True
    with pytest.raises(Failed):
        service.forget()
    assert vault.get() and len(service.view()["rooms"]) == 1      # 서버에 닿지 못하면 아무것도 바꾸지 않는다

    fake.down = False
    cleared = service.forget()
    assert cleared["rooms"] == [] and cleared["consented"] is False and cleared["card"]["name"] == ""
    assert vault.get() is None and not C.STATE.exists() and not any(key.startswith("key-of-유진") for key in fake.users)
    assert f"team:{rid}" in host.events
    check("민준", sit)
    assert service.view()["rooms"][0]["isHost"] is True    # 남은 사람이 방장이 된다


# ---------------------------------------------------------------- 서버에 닿지 못할 때

def test_offline_shows_the_last_copy(fake, pair):
    rid, _, _ = pair
    fake.down = True
    shown = service.room(rid)
    assert shown["room"]["name"] == "캡스톤 3조" and "인터넷" in shown["error"]
    assert "인터넷" in service.view(live=True)["error"] and len(service.view()["rooms"]) == 1
    with pytest.raises(Failed) as e:
        service.set_slots(rid, {DATES[0]: "1100"})
    assert e.value.status == 503


def test_asks_only_whether_something_changed(fake, pair, sit):
    rid, _, _ = pair
    service.room(rid)
    assert fake.asked() == [f"GET /v1/rooms/{rid}?rev=2"]
    assert service.room(rid, live=False)["room"]["rev"] == 2 and len(fake.calls) == 1

    sit("민준")
    service.set_slots(rid, {DATES[0]: "1111"})
    sit("유진")
    fake.calls.clear()
    service.refresh()
    assert fake.asked() == ["GET /v1/rooms", f"GET /v1/rooms/{rid}"]
    service.refresh()
    assert fake.asked()[2:] == ["GET /v1/rooms"]           # 달라진 것이 없으면 목록만 묻는다


def test_a_late_old_answer_does_not_undo_what_i_just_did(fake, pair):
    rid, host, _ = pair
    old = service.room(rid)["room"]
    service.confirm(rid, DATES[1], 630)
    assert service._keep(old)["confirmed"] is not None and host.notes == []
    assert service.room(rid, live=False)["room"]["confirmed"]["start"] == 630


def test_server_forgot_this_pc(fake, pair):
    rid, host, _ = pair
    fake.users.clear()
    with pytest.raises(Failed) as e:
        service.room(rid)
    assert e.value.status == 409 and "다시 들어가" in e.value.message
    assert service.view()["rooms"] == [] and service.view()["consented"] is True
    assert vault.get() is None                             # 서버가 모르는 열쇠는 버린다
    [note] = host.notes                                    # 뒤에서 확인하다 알게 돼도 까닭이 남는다
    assert note["id"].startswith("team:unlinked:") and note["href"] == "/team" and "다시 들어가" in note["title"]
    assert "초대 코드로 다시 들어가" in note["body"] and "캘린더" not in note["body"]     # 캘린더에 넣은 것이 없었다

    fake.calls.clear()
    assert service.view(live=True)["error"] is None and fake.calls == []      # 그 뒤로는 묻지 않는다 — 같은 말을 되풀이해 띄우지 않는다
    assert len(host.notes) == 1
    again = service.join(fake.rooms[rid]["code"], host.card())                # 다시 들어가면 새 열쇠로 등록한다
    assert fake.asked() == ["POST /v1/users", "POST /v1/rooms/join"] and vault.get() == "key-of-유진-2"
    assert [m["name"] for m in again["room"]["members"]] == ["유진", "민준", "유진"]      # 서버에는 새 사람이다 — 앞의 줄은 방장이 내보낸다


def test_entering_a_room_recovers_when_the_server_forgot_this_pc(fake, pair, sit):
    """서버가 이 PC 를 잊은 줄 모르는 채로 방을 만들거나 들어가도 한 번에 된다 — 까닭을 띄우고 다시 누르게 하지 않는다."""
    rid, host, _ = pair
    fake.users.discard("key-of-유진-1")
    made = service.create({**ROOM, "name": "새 방"}, host.card())
    assert fake.asked() == ["POST /v1/rooms", "POST /v1/users", "POST /v1/rooms"]
    assert made["room"]["name"] == "새 방" and vault.get() == "key-of-유진-2"
    assert [r["name"] for r in service.view()["rooms"]] == ["새 방"]          # 앞의 열쇠로 들어 있던 방은 이제 없는 것이다

    guest = sit("민준")
    fake.users.discard("key-of-민준-1")
    fake.calls.clear()
    assert service.join(made["room"]["code"], guest.card())["room"]["id"] == made["room"]["id"]
    assert fake.asked() == ["POST /v1/rooms/join", "POST /v1/users", "POST /v1/rooms/join"]


def locked(monkeypatch):
    """열쇠는 있는데 읽지 못하는 PC."""
    def get():
        raise vault.Unreadable("OSError: [WinError 87]")
    monkeypatch.setattr(vault, "get", get)


def test_a_key_that_cannot_be_read_does_not_lose_the_rooms(fake, pair, monkeypatch, sit):
    """금고가 잠겼거나 열어 주지 않았다 — 방은 그대로 두고 까닭을 말한다. 지운 척하지 않는다 (2026-12-31)."""
    rid, host, _ = pair
    before = C.STATE.read_text(encoding="utf-8")
    locked(monkeypatch)
    shown = service.view(live=True)
    assert len(shown["rooms"]) == 1 and shown["consented"] and "읽지 못했습니다" in shown["error"]
    assert "읽지 못했습니다" in service.room(rid)["error"] and service.room(rid)["room"]["name"] == "캡스톤 3조"
    for refused in (service.forget, service.refresh, lambda: service.leave(rid), lambda: service.confirm(rid, DATES[0], 600)):
        with pytest.raises(Failed) as e:
            refused()
        assert e.value.code == "key" and "PC를 다시 켠" in e.value.message and "WinError" not in e.value.message
    assert C.STATE.read_text(encoding="utf-8") == before and fake.calls == [] and host.notes == []
    sit("유진")                                            # 다시 읽히면 하던 대로 이어진다
    assert service.view(live=True)["error"] is None and len(service.view()["rooms"]) == 1


def test_forget_with_an_unreadable_key_says_it_was_not_erased(fake, pair, monkeypatch):
    locked(monkeypatch)
    with pytest.raises(Failed) as e:
        service.forget()
    assert "지우지 못했습니다" in e.value.message and "14일" in e.value.message and len(fake.rooms) == 1


def test_entering_again_is_the_way_out_of_a_key_that_stays_unreadable(fake, pair, monkeypatch):
    """한 번 못 읽은 것만으로 들어 있던 방을 버리지 않지만, 끝내 못 읽어도 새로 시작할 수 있다. 잃은 방은 알림으로 남긴다."""
    rid, host, _ = pair

    def put(key):
        monkeypatch.setattr(vault, "get", lambda: key)
    locked(monkeypatch)
    monkeypatch.setattr(vault, "put", put)
    with pytest.raises(Failed) as e:
        service.create({**ROOM, "name": "새 방"}, host.card())
    assert e.value.code == "key" and service.view()["error"] == e.value.message and len(service.view()["rooms"]) == 1 and fake.calls == []
    made = service.create({**ROOM, "name": "새 방"}, host.card())
    assert vault.get() == "key-of-유진-2" and [r["name"] for r in service.view()["rooms"]] == ["새 방"]
    assert service.view(live=True)["error"] is None and made["room"]["isHost"]
    assert [n["title"] for n in host.notes] == ["팀플 방에 다시 들어가야 합니다"]


def test_one_failed_read_does_not_throw_the_rooms_away(fake, pair, monkeypatch, sit):
    rid, host, _ = pair
    locked(monkeypatch)
    with pytest.raises(Failed):
        service.create({**ROOM, "name": "새 방"}, host.card())
    sit("유진")
    service.create({**ROOM, "name": "새 방"}, host.card())
    assert vault.get() == "key-of-유진-1" and len(service.view()["rooms"]) == 2 and host.notes == []


def test_a_first_room_does_not_wait_for_a_key_nobody_needs(fake, me, monkeypatch):
    """들어 있는 방이 없으면 못 읽는 옛 열쇠를 아낄 까닭이 없다 — 한 번에 새로 시작한다."""
    monkeypatch.setattr(vault, "put", lambda key: monkeypatch.setattr(vault, "get", lambda: key))
    locked(monkeypatch)
    assert service.create(ROOM, me.card(), agree=True)["room"]["name"] == "캡스톤 3조"


def test_a_key_that_cannot_be_saved_is_told_in_a_sentence(fake, me, monkeypatch):
    def put(key):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(vault, "put", put)
    with pytest.raises(Failed) as e:
        service.create(ROOM, me.card(), agree=True)
    assert "저장하지 못했습니다" in e.value.message and fake.rooms == {}


def test_server_words_for_bad_input_are_replaced(fake, pair, monkeypatch):
    rid, _, _ = pair

    def picky(method, path, key, body=None):
        raise Failed("invalid_field", "dates: 날짜 1~14개가 필요합니다", 400)
    monkeypatch.setattr(service.server, "call", picky)
    with pytest.raises(Failed) as e:
        service.confirm(rid, DATES[0], 600)
    assert e.value.message == "입력한 값을 다시 확인해 주세요" and e.value.status == 400


# ---------------------------------------------------------------- 뒤에서 확인하기

def wait_for_check():
    for thread in threading.enumerate():
        if thread.name == "team-check":
            thread.join(5)


def test_tick_checks_in_the_background_only_when_in_a_room(fake, pair, sit, monkeypatch):
    rid, host, guest = pair
    service.confirm(rid, DATES[1], 630)
    sit("민준")
    fake.calls.clear()
    service.tick()
    wait_for_check()
    assert fake.asked() == ["GET /v1/rooms", f"GET /v1/rooms/{rid}"] and len(guest.notes) == 1
    assert service.view()["checkedAt"] and service.summary()["updatedAt"] == service.view()["checkedAt"]

    service.tick()                                         # 방금 확인했다 — 5분 안에는 다시 묻지 않는다
    wait_for_check()
    assert len(fake.calls) == 2
    monkeypatch.setattr(service, "_next", 0.0)
    service.tick()
    wait_for_check()
    assert fake.asked()[2:] == ["GET /v1/rooms"]


def test_tick_trouble_is_written_down_and_cleared(fake, pair, monkeypatch):
    fake.down = True
    service.tick()
    wait_for_check()
    assert "인터넷" in service.view()["error"] and len(service.view()["rooms"]) == 1
    assert service._next > 0                               # 2분 뒤에 다시

    fake.down = False
    monkeypatch.setattr(service, "_next", 0.0)
    service.tick()
    wait_for_check()
    assert service.view()["error"] is None


def test_tick_leaves_a_note_when_the_server_forgot_this_pc(fake, pair, sit):
    """뒤에서 확인하다 서버가 이 PC 를 모른다는 것을 알게 되면 — 화면에 말할 자리가 없으니 알림으로 남긴다. 캘린더는 그대로 둔다."""
    rid, host, _ = pair
    service.confirm(rid, DATES[1], 630)
    fake.users.clear()
    service.tick()
    wait_for_check()
    assert service.view()["rooms"] == [] and service.view()["error"] is None and vault.get() is None
    [note] = host.notes
    assert note["title"] == "팀플 방에 다시 들어가야 합니다" and note["ref"] is None and note["href"] == "/team"
    assert note["body"].endswith("캘린더에 넣은 일정은 그대로 있습니다.") and list(host.events) == [f"team:{rid}"]

    fake.calls.clear()
    service.tick()                                         # 방이 없으니 더 묻지 않는다
    wait_for_check()
    assert fake.calls == [] and len(host.notes) == 1


def test_summary_counts_rooms_waiting_for_me(fake, pair, sit):
    rid, host, guest = pair
    assert service.summary() == {"rooms": 1, "waiting": 1, "next": None, "updatedAt": service.view()["checkedAt"], "calendar": None}
    service.set_slots(rid, {DATES[0]: "1100"})
    assert service.summary()["waiting"] == 0
    service.create({**ROOM, "name": "지난 방", "dates": [day(0)], "from": 0, "to": 30, "length": 30}, host.card())
    assert service.summary()["rooms"] == 2 and service.summary()["waiting"] == 1
