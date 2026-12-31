"""팀플 방 — 만들기 · 들어가기 · 되는 시간 내기 · 확정.

방에 들어가기 전에는 서버에 아무 요청도 하지 않는다. 처음 방을 만들거나 들어갈 때 무엇이 올라가는지 읽고 동의해야 하고,
올라가는 것은 내 이름표(이름 · 학과 · 학번)와 되는 시간(0과 1)뿐이다. '내 일정으로 채우기'는 이 PC 안에서 계산한다(slots.py).

서버가 준 방은 data/team.json 에 사본으로 둔다 — 서버에 닿지 못해도 마지막으로 본 것을 보여 주고, 사본과 견주어 달라진 것
(시간 확정 · 사람들이 낸 시간 · 방이 닫힘)을 알림과 캘린더에 옮긴다(_keep). 확정된 시간은 내 캘린더의 일정이 되고, 방장이 바꾸면
따라 바뀌고 취소하면 지워진다. 방에서 나가거나 방이 닫혀도 이미 넣은 일정은 그대로 둔다 — 약속이 없어진 것인지 알 수 없다.

따로 도는 예약은 없다 — 화면이 1분마다 부르는 /api/status 가 tick 을 부르고, 확인은 뒤에서 한다. 들어 있는 방이 없으면 묻지 않는다.
캘린더 · 알림 · 프로필에는 백엔드가 넘겨준 함수(hooks)로만 닿는다 (univ_us_local/backend/app/team.py).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Optional
from urllib.parse import quote

from . import config as C
from . import server, slots as S, vault
from .server import Failed


@dataclass
class Hooks:
    """이 기능이 앱의 다른 곳에 닿는 길 — 백엔드가 채운다. 비어 있으면 그 일만 빠진다."""
    busy: Callable[[str, str], list[dict]] = lambda start, end: []          # (첫날, 끝날) → 시간을 차지하는 일정 (수업 · 시험 · 내 일정)
    profile: Callable[[], Optional[dict]] = lambda: None                     # 이름표의 학과 · 학번을 처음 채울 때
    notify: Callable[[dict], None] = lambda note: None                       # 알림 센터에 한 줄 {id, ref, title, body, href, upsert}
    put_event: Callable[[str, dict], None] = lambda origin, fields: None     # 캘린더에 넣거나 고친다 {title, start, end, memo}
    drop_event: Callable[[str], None] = lambda origin: None                  # 캘린더에서 뺀다


hooks = Hooks()

_lock = threading.RLock()                                 # team.json 을 읽고 고치는 동안. 서버를 기다리는 동안에는 잡지 않는다
_calendar_lock = threading.Lock()                         # 같은 확정을 캘린더에 두 번 넣지 않게
_register_lock = threading.Lock()                         # 이 PC 를 서버에 처음 등록하는 동안
_working = False
_next = 0.0                                               # time.monotonic() 이 이보다 커야 다시 확인한다


# ---------------------------------------------------------------- 적어 둔 것

def _load() -> dict:
    """{consent, card, rooms: {id: {room, event}}, checkedAt, error} — 없거나 깨졌으면 아직 아무것도 하지 않은 것."""
    try:
        state = json.loads(C.STATE.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = C.STATE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    for wait in (0.05, 0.2, 0.5, None):                   # Windows 는 다른 프로세스가 읽는 순간에는 바꾸지 못한다
        try:
            os.replace(tmp, C.STATE)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _consented(state: dict) -> bool:
    return (state.get("consent") or {}).get("version") == C.CONSENT_VERSION


def _rooms(state: dict) -> dict[str, dict]:
    rooms = state.get("rooms")
    return rooms if isinstance(rooms, dict) else {}


def _line(value: Any, limit: int) -> str:
    """한 줄짜리 글 — 줄바꿈과 겹친 빈칸은 한 칸으로."""
    return " ".join(str(value or "").split())[:limit]


def _card(card: dict) -> dict:
    """이름표 {name, dept, sid} — 이름만 꼭 있으면 된다."""
    out = {"name": _line(card.get("name"), C.NAME_MAX), "dept": _line(card.get("dept"), C.DEPT_MAX), "sid": _line(card.get("sid"), C.SID_MAX)}
    if not out["name"]:
        raise Failed("name", "이름을 적어 주세요", 400)
    return out


def _my_card(state: dict) -> dict:
    """적어 둔 이름표. 처음이면 프로필의 학과와 입학년도로 채워 보여 준다 — 이름은 프로필에 없어 비워 둔다.
    학번은 '22학번'처럼 입학년도만 채운다. 학번 전체를 적을지는 쓰는 사람이 정한다."""
    if isinstance(state.get("card"), dict):
        return state["card"]
    try:
        profile = hooks.profile() or {}
    except Exception:                                     # noqa: BLE001 — 프로필을 못 읽으면 빈칸으로 둔다
        profile = {}
    year = profile.get("admissionYear")
    return {"name": "", "dept": _line(profile.get("department"), C.DEPT_MAX),
            "sid": f"{int(year) % 100:02d}학번" if isinstance(year, int) else ""}


def _remember(card: dict) -> None:
    with _lock:
        state = _load()
        if state.get("card") != card:
            _save({**state, "card": card})


def _me(room: dict) -> dict:
    return next((m for m in room["members"] if m.get("isMe")), {})


# ---------------------------------------------------------------- 서버

_LOST = "서버에 이 PC 의 방이 없습니다. 방을 새로 만들거나 초대 코드로 다시 들어가 주세요"
_LOCKED = "이 PC에 저장한 팀플 연결 정보를 읽지 못했습니다. PC를 다시 켠 뒤에도 그러면 방을 새로 만들거나 초대 코드로 다시 들어가 주세요"


def _key(anew: bool = False) -> Optional[str]:
    """이 PC 의 열쇠 (만든 적이 없으면 None). 있는데 못 읽으면 까닭을 말하고 멈춘다 — 들어 있던 방은 그대로 둔다 (2026-12-31).
    anew 는 방을 만들거나 들어갈 때: 끝내 못 읽어도(다른 PC 로 옮겼다 · Windows 를 다시 깔았다) 새로 시작할 길은 남긴다.
    한 번 못 읽은 것만으로 방을 버리지 않게, 들어 있는 방이 있으면 두 번째부터 None 이다."""
    try:
        return vault.get()
    except vault.Unreadable as e:
        with _lock:
            state = _load()
            if anew and (not _rooms(state) or state.get("error") == _LOCKED):
                return None
            if anew:
                _save({**state, "error": _LOCKED})
        raise Failed("key", _LOCKED) from e


def _lose() -> None:
    """앞의 열쇠로 들어 있던 방을 모두 잃었다 — 사본을 버리고, 잃은 방이 있으면 알림을 남긴다(뒤에서 확인하다 알게 되면
    화면에 까닭을 말할 자리가 없다)."""
    with _lock:
        state = _load()
        lost, trouble = state.pop("rooms", None), state.pop("error", None)
        if lost or trouble:
            _save(state)
    if isinstance(lost, dict) and lost:
        kept = any(entry.get("event") for entry in lost.values())
        _notify({"id": f"team:unlinked:{_stamp()}", "ref": None, "href": "/team", "title": "팀플 방에 다시 들어가야 합니다",
                 "body": f"{_LOST}." + (" 캘린더에 넣은 일정은 그대로 있습니다." if kept else "")})


def _call(method: str, path: str, body: Optional[dict] = None) -> dict:
    """방에 들어간 뒤의 요청. 서버가 이 PC 를 모르면(서버에서 지워졌거나 열쇠를 잃었다) 들어 있던 방도 없는 것이다 —
    방의 사본과 쓸모없어진 열쇠를 버린다. 다음에 방을 만들거나 들어갈 때 새 열쇠로 다시 등록한다(_enter)."""
    key = _key()
    try:
        if key is None:
            raise Failed("unknown_user", "")
        return server.call(method, path, key, body)
    except Failed as e:
        if e.code == "unknown_user":
            _lose()
            if key is not None:
                vault.delete()
            raise Failed("unlinked", _LOST, 409) from None
        if e.status == 400:                               # 화면이 먼저 걸러야 하는 값이다 — 서버의 말은 화면에 맞지 않는다
            raise Failed(e.code, "입력한 값을 다시 확인해 주세요", 400) from None
        raise


def _in_room(room_id: str, method: str, path: str = "", body: Optional[dict] = None) -> dict:
    """방 하나에 대한 요청. 방이 없다는 답이면(닫혔거나 내보내졌다) 사본을 지운다."""
    try:
        return _call(method, f"/v1/rooms/{quote(room_id, safe='')}{path}", body)
    except Failed as e:
        if e.code == "room_not_found":
            _gone(room_id, tell=False)
        raise


def _enter(agree: bool) -> None:
    """방을 만들거나 들어가기 직전 — 동의를 확인하고, 열쇠가 없으면(처음이다) 서버에 이 PC 를 등록한다.
    열쇠는 서버가 받아 준 뒤에야 금고에 둔다 — 등록하지 못한 열쇠가 남으면 그 뒤로는 '이 PC 를 모른다'는 답만 받는다.
    이미 열쇠가 있으면 등록을 다시 부르지 않는다: 등록은 주소(IP)마다 횟수를 세는 요청이라, 강의실에서 여럿이 한꺼번에
    들어올 때 걸리지 않게 처음 한 번으로 끝낸다."""
    with _lock:
        state = _load()
        if not (agree or _consented(state)):
            raise Failed("consent", "먼저 무엇이 서버에 올라가는지 읽고 동의해 주세요", 409)
        if not _consented(state):
            _save({**state, "consent": {"at": _stamp(), "version": C.CONSENT_VERSION}})
    with _register_lock:                                  # 두 요청이 함께 와도 열쇠는 하나만 만든다
        if _key(anew=True) is None:
            key = vault.new()
            server.call("POST", "/v1/users", key)
            try:
                vault.put(key)
            except Exception as e:                        # noqa: BLE001 — 금고가 잠겼거나 거절했거나, 디스크에 쓰지 못한다
                raise Failed("key", "팀플 연결 정보를 이 PC에 저장하지 못했습니다. PC를 다시 켠 뒤에 다시 해 주세요") from e
            _lose()                                       # 못 읽는 열쇠를 새것으로 바꿨으면 앞의 열쇠로 들어 있던 방은 더 볼 수 없다


def _entering(agree: bool, path: str, body: dict) -> dict:
    """방을 만들거나 들어가는 요청. 서버가 이 PC 를 잊었으면(_call 이 그 열쇠를 버린다) 새 열쇠로 등록하고 한 번 더 한다 —
    쓰는 사람은 까닭을 알 필요가 없다. 들어 있던 방은 이미 없는 것이라 잃는 것이 없다."""
    for last in (False, True):
        _enter(agree)
        try:
            return _call("POST", path, body)
        except Failed as e:
            if last or e.code != "unlinked":
                raise
    raise AssertionError("unreachable")


# ---------------------------------------------------------------- 사본 · 캘린더 · 알림

def _moment(confirmed: Optional[dict]) -> Optional[tuple]:
    return (confirmed["date"], confirmed["start"], confirmed["length"]) if confirmed else None


def _mark(room: dict) -> Optional[str]:
    """캘린더에 넣은 일정이 지금의 확정과 같은지 견주는 값 — 방 이름 · 때 · 장소 · 메모."""
    c = room.get("confirmed")
    return json.dumps([room["name"], *_moment(c), c.get("place") or "", c.get("note") or ""], ensure_ascii=False) if c else None


def _event(room: dict) -> dict:
    """확정된 시간 → 내 캘린더의 일정. 방의 시각은 한국 시각이라 이 PC 의 시각으로 옮긴다."""
    c = room["confirmed"]
    start = S.local(c["date"], c["start"])
    memo = [f"장소: {c['place']}" if c.get("place") else "", c.get("note") or "", "팀플 방에서 정한 시간입니다"]
    return {"title": room["name"], "start": start.isoformat(timespec="seconds"),
            "end": (start + timedelta(minutes=c["length"])).isoformat(timespec="seconds"), "memo": "\n".join(x for x in memo if x)}


def _calendar(room_id: str) -> None:
    """확정된 시간을 내 캘린더에 맞춘다. 확정이 달라졌을 때만 손댄다 — 그래서 내가 캘린더에서 지운 일정을 되살리지 않는다.
    넣지 못했으면 적지 않는다. 다음에 방을 볼 때 다시 해 본다."""
    with _calendar_lock:
        entry = _rooms(_load()).get(room_id)
        if not entry or _mark(entry["room"]) == entry.get("event"):
            return
        want, origin = _mark(entry["room"]), f"team:{room_id}"
        try:
            if want:
                hooks.put_event(origin, _event(entry["room"]))
            else:
                hooks.drop_event(origin)
        except Exception:                                 # noqa: BLE001 — 캘린더가 잠겼거나 없다
            traceback.print_exc()
            return
        with _lock:
            state = _load()
            if room_id in _rooms(state):
                state["rooms"][room_id]["event"] = want
                _save(state)


def _notify(note: dict) -> None:
    try:
        hooks.notify(note)
    except Exception:                                     # noqa: BLE001 — 알림을 못 넣어도 방은 그대로다
        traceback.print_exc()


def _news(old: dict, new: dict) -> list[dict]:
    """앞서 본 방과 견주어 알릴 것 — 확정 · 바뀜 · 취소는 누구에게나, 사람들이 시간을 낸 것과 방장이 된 것은 방장에게."""
    rid, name = new["id"], new["name"]
    base = {"ref": rid, "href": f"/team?room={rid}"}
    notes: list[dict] = []
    was, now = old.get("confirmed"), new.get("confirmed")
    if _mark({**old, "name": name}) != _mark(new):       # 방 이름만 바뀐 것은 알리지 않는다
        if now:
            title = ("팀플 시간이 정해졌습니다" if not was else
                     "팀플 시간이 바뀌었습니다" if _moment(was) != _moment(now) else "팀플 장소 · 메모가 바뀌었습니다")
            body = " · ".join(x for x in (name, S.label(*_moment(now)), now.get("place")) if x)
        else:
            title, body = "팀플 시간 확정이 취소되었습니다", f"{name} · 다시 정해지면 알려 드립니다"
        notes.append({**base, "id": f"team:{rid}:when:{new['rev']}", "title": title, "body": body})
    if new.get("isHost"):
        if not old.get("isHost"):
            notes.append({**base, "id": f"team:{rid}:host:{new['rev']}", "title": f"‘{name}’ 방의 방장이 되었습니다",
                          "body": "앞의 방장이 방에서 나갔습니다. 만날 시간은 방장이 확정합니다"})
        given, total = len(S.answered(new)), len(new["members"])
        if given > len(S.answered(old)) and not now:
            everyone = given == total
            notes.append({**base, "id": f"team:{rid}:answers", "upsert": True,
                          "title": f"‘{name}’ 방의 {total}명이 모두 되는 시간을 냈습니다" if everyone else f"‘{name}’ 방에서 {given}명이 되는 시간을 냈습니다",
                          "body": "겹치는 시간을 보고 만날 시간을 확정해 보세요" if everyone else f"아직 {total - given}명이 남았습니다"})
    return notes


def _keep(room: dict, mine: bool = False) -> dict:
    """서버가 준 방을 적어 두고, 앞서 본 것과 달라진 것을 캘린더와 알림에 옮긴다. mine = 내가 방금 한 일이라 알리지 않는다.
    처음 보는 방(방금 들어갔다)도 알리지 않는다. 캘린더는 누가 했든 맞춘다."""
    with _lock:
        state = _load()
        old = _rooms(state).get(room["id"])
        if old and room["rev"] < old["room"]["rev"]:      # 늦게 도착한 옛 답 — 방금 한 일을 되돌려 적지 않는다
            return old["room"]
        notes = [] if mine or not old else _news(old["room"], room)
        state["rooms"] = {**_rooms(state), room["id"]: {"room": room, "event": (old or {}).get("event")}}
        _save(state)
    _calendar(room["id"])
    for note in notes:
        _notify(note)
    return room


def _gone(room_id: str, tell: bool) -> None:
    """방이 더는 없다(닫혔거나 내보내졌거나 내가 나갔다) — 사본을 지운다. 캘린더에 넣은 일정은 그대로 둔다.
    tell 이면 알림을 넣는다. 날짜가 다 지나 저절로 치워진 방은 알리지 않는다."""
    with _lock:
        state = _load()
        entry = _rooms(state).pop(room_id, None)
        if entry is None:
            return
        _save(state)
    room = entry["room"]
    if tell and str(room.get("expiresAt") or "9") > datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"):
        body = "방장이 방을 닫았거나 나를 내보냈습니다." + (" 캘린더에 넣은 일정은 그대로 있습니다." if entry.get("event") else "")
        _notify({"id": f"team:{room_id}:gone", "ref": room_id, "href": "/team", "title": f"‘{room['name']}’ 방이 닫혔습니다", "body": body})


def refresh() -> None:
    """들어 있는 방을 서버와 맞춘다 — 서버에는 목록만 묻고, 달라진(rev) 방만 다시 읽는다. 목록에서 사라진 방은 닫혔거나 내보내진 것이다."""
    listed = {r["id"]: r for r in _call("GET", "/v1/rooms")["rooms"]}
    kept = dict(_rooms(_load()))
    for room_id in kept:
        if room_id not in listed:
            _gone(room_id, tell=True)
    for room_id, brief in listed.items():
        if room_id in kept and kept[room_id]["room"].get("rev") == brief["rev"]:
            _calendar(room_id)                            # 지난번에 캘린더에 넣지 못한 것이 있으면 다시
            continue
        try:
            _keep(_in_room(room_id, "GET")["room"])
        except Failed as e:
            if e.code != "room_not_found":                # 목록을 받은 사이에 닫힌 방이면 넘어간다
                raise
    with _lock:
        state = _load()
        state.pop("error", None)
        _save({**state, "checkedAt": _stamp()})


# ---------------------------------------------------------------- 화면이 받는 모양

def _brief(room: dict) -> dict:
    return {**{k: room.get(k) for k in ("id", "name", "code", "dates", "from", "to", "length", "confirmed", "isHost", "createdAt", "expiresAt")},
            "members": len(room["members"]), "answered": len(S.answered(room)), "mine": bool(_me(room).get("slots"))}


def _clock() -> dict:
    """지금 — 방과 같은 한국 시각으로. 화면이 지난 칸을 가릴 때 쓴다."""
    now = datetime.now(S.KST)
    return {"date": now.date().isoformat(), "minute": now.hour * 60 + now.minute}


def view(live: bool = False) -> dict:
    """팀플 첫 화면. live 면 서버와 한 번 맞춘 뒤에 — 방에 들어간 적이 없으면(열쇠가 없다) 묻지 않는다.
    서버에 닿지 못하면 마지막으로 확인한 사본을 까닭과 함께 준다."""
    trouble = None
    if live:
        try:
            if _key() is not None:
                refresh()
        except Failed as e:
            trouble = e.message
    state = _load()
    rooms = sorted((_brief(e["room"]) for e in _rooms(state).values()), key=lambda r: str(r["createdAt"]), reverse=True)
    return {"consented": _consented(state), "card": _my_card(state), "rooms": rooms, "now": _clock(),
            "checkedAt": state.get("checkedAt"), "error": trouble or state.get("error"),
            "limits": {"dates": C.MAX_DATES, "members": C.MAX_MEMBERS, "rooms": C.MAX_ROOMS, "aheadDays": C.AHEAD_DAYS, "length": C.MAX_LENGTH}}


def _show(room: dict, trouble: Optional[str] = None) -> dict:
    """방 화면 — 방 · 칸마다 되는 사람 수 · 추천 시간. trouble 은 서버에 닿지 못해 사본을 보여 줄 때의 까닭."""
    return {"room": room, "heat": S.heat(room), "best": S.best(room, datetime.now(S.KST)), "now": _clock(), "error": trouble}


def _cached(room_id: str) -> dict:
    entry = _rooms(_load()).get(room_id)
    if not entry:
        raise Failed("room_not_found", "방을 찾을 수 없습니다. 닫혔거나 내보내졌을 수 있습니다", 404)
    return entry["room"]


def summary() -> dict:
    """/api/status 의 team 칸 — 들어 있는 방 · 아직 시간을 내지 않은 방 · 다음에 만날 때. 서버에 묻지 않는다.
    calendar 는 캘린더에 넣은 확정들의 도장이다 — 달라지면 화면이 캘린더를 다시 읽는다(뒤에서 확인하다 넣은 일정이 바로 보이게)."""
    state, now = _load(), datetime.now(S.KST)
    rooms = [e["room"] for e in _rooms(state).values()]
    marks = sorted([room_id, e["event"]] for room_id, e in _rooms(state).items() if e.get("event"))
    stamp = hashlib.sha1(json.dumps(marks, ensure_ascii=False).encode("utf-8")).hexdigest()[:12] if marks else None
    coming = sorted(((S.at(c["date"], c["start"]), r) for r in rooms
                     if (c := r.get("confirmed")) and S.at(c["date"], c["start"] + c["length"]) > now), key=lambda pair: pair[0])
    today = now.date().isoformat()
    waiting = sum(1 for r in rooms if not r.get("confirmed") and not _me(r).get("slots") and r["dates"][-1] >= today)
    upcoming = None
    if coming:
        room = coming[0][1]
        upcoming = {"id": room["id"], "name": room["name"], **{k: room["confirmed"].get(k) for k in ("date", "start", "length", "place")}}
    return {"rooms": len(rooms), "waiting": waiting, "next": upcoming, "updatedAt": state.get("checkedAt"), "calendar": stamp}


# ---------------------------------------------------------------- 방 만들기 · 들어가기

def create(room: dict, card: dict, agree: bool = False) -> dict:
    """방을 만든다 — room = {name, dates, from, to, length}. 만든 사람이 방장이 된다."""
    me = _card(card)
    name = _line(room.get("name"), C.ROOM_NAME_MAX)
    if not name:
        raise Failed("name", "방 이름을 적어 주세요", 400)
    answer = _entering(agree, "/v1/rooms", {"name": name, "dates": sorted(set(room["dates"])), "from": room["from"], "to": room["to"],
                                            "length": room["length"], "me": me})
    _remember(me)
    return _show(_keep(answer["room"], mine=True))


def join(code: str, card: dict, agree: bool = False) -> dict:
    """초대 코드로 들어간다. 이미 들어 있는 방이면 그 방을 그대로 연다."""
    me = _card(card)
    code = "".join(str(code).split()).replace("-", "").upper()
    if len(code) != C.CODE_LENGTH:
        raise Failed("code", f"초대 코드는 {C.CODE_LENGTH}자리입니다", 400)
    answer = _entering(agree, "/v1/rooms/join", {"code": code, "me": me})
    _remember(me)
    return _show(_keep(answer["room"], mine=True))


def room(room_id: str, live: bool = True) -> dict:
    """방 하나. live 면 서버에 달라진 것이 있는지 묻는다(없으면 서버는 짧게 답한다). 닿지 못하면 사본을 까닭과 함께 준다."""
    entry = _rooms(_load()).get(room_id)
    if not entry and _key() is None:
        raise Failed("room_not_found", "방을 찾을 수 없습니다. 닫혔거나 내보내졌을 수 있습니다", 404)
    trouble = None
    if live or not entry:
        try:
            answer = _in_room(room_id, "GET", f"?rev={entry['room']['rev']}" if entry else "")
            if not answer.get("same"):
                entry = {"room": _keep(answer["room"])}
        except Failed as e:
            if not entry or e.code in ("room_not_found", "unlinked"):
                raise
            trouble = e.message
    return _show(entry["room"], trouble)


# ---------------------------------------------------------------- 내 것

def set_slots(room_id: str, slots: Optional[dict]) -> dict:
    """내 되는 시간을 낸다 — {날짜: '0011…'}. None 이면 낸 것을 거둔다."""
    try:
        body = {"slots": None if slots is None else S.clean(_cached(room_id), slots)}
    except ValueError:
        raise Failed("slots", "되는 시간을 다시 칠해 주세요", 400) from None
    return _show(_keep(_in_room(room_id, "PUT", "/me", body)["room"], mine=True))


def set_card(room_id: str, card: dict) -> dict:
    """이 방에서 보일 내 이름표를 고친다. 다음에 방을 만들거나 들어갈 때도 이 이름표를 먼저 보여 준다."""
    me = _card(card)
    _cached(room_id)
    answer = _in_room(room_id, "PUT", "/me", me)
    _remember(me)
    return _show(_keep(answer["room"], mine=True))


def autofill(room_id: str) -> dict:
    """내 캘린더(수업 · 시험 · 내 일정)에서 비어 있는 칸 — {slots, seen}. 서버에 보내지 않는다. 화면이 받아 칠하고, 그 뒤에 낸다."""
    room = _cached(room_id)
    first, last = date.fromisoformat(room["dates"][0]), date.fromisoformat(room["dates"][-1])
    events = hooks.busy((first - timedelta(days=1)).isoformat(), (last + timedelta(days=1)).isoformat())
    marks, seen = S.from_events(room, events, datetime.now())
    return {"slots": marks, "seen": seen}


def leave(room_id: str) -> dict:
    """방에서 나간다 — 서버의 내 이름표와 되는 시간이 바로 지워진다. 방장이면 가장 먼저 들어온 사람이 방장이 된다."""
    try:
        _in_room(room_id, "DELETE", "/me")
    except Failed as e:
        if e.code != "room_not_found":                    # 이미 없는 방이면 나간 것과 같다
            raise
    _gone(room_id, tell=False)
    return view()


def forget() -> dict:
    """서버에서 내 것을 모두 지운다 — 모든 방에서 나가고, 열쇠 · 동의 · 이름표 · 방의 사본까지 지워 처음으로 돌아간다.
    서버에 닿지 못하거나 열쇠를 읽지 못하면 아무것도 바꾸지 않는다 — 지운 척하지 않는다. 캘린더에 넣은 일정은 그대로 둔다."""
    try:
        if _key():
            _call("DELETE", "/v1/rooms")
    except Failed as e:
        if e.code == "key":
            raise Failed("key", "이 PC에 저장한 팀플 연결 정보를 읽지 못해 서버에서 지우지 못했습니다. PC를 다시 켠 뒤에 다시 해 주세요. "
                                "그래도 안 되면 방은 마지막 후보 날짜에서 14일이 지날 때 서버가 저절로 지웁니다") from e
        if e.code != "unlinked":                          # 서버에 이미 없으면 지운 것과 같다
            raise
    vault.delete()
    with _lock:
        C.STATE.unlink(missing_ok=True)
    return view()


# ---------------------------------------------------------------- 방장이 하는 일

def confirm(room_id: str, day: str, start: int, length: Optional[int] = None, place: str = "", note: str = "") -> dict:
    """만날 시간을 확정하거나 바꾼다. 방 사람들의 앱이 저마다 캘린더에 넣는다."""
    body = {"date": day, "start": start, "place": _line(place, C.PLACE_MAX), "note": _line(note, C.NOTE_MAX),
            **({} if length is None else {"length": length})}
    return _show(_keep(_in_room(room_id, "PUT", "/confirmed", body)["room"], mine=True))


def unconfirm(room_id: str) -> dict:
    return _show(_keep(_in_room(room_id, "DELETE", "/confirmed")["room"], mine=True))


def rename(room_id: str, name: Optional[str] = None, length: Optional[int] = None) -> dict:
    """방 이름 · 만날 길이를 고친다. 후보 날짜와 시간대는 고치지 못한다 — 이미 낸 사람의 칸이 어긋난다."""
    body: dict[str, Any] = {} if length is None else {"length": length}
    if name is not None:
        body["name"] = _line(name, C.ROOM_NAME_MAX)
        if not body["name"]:
            raise Failed("name", "방 이름을 적어 주세요", 400)
    return _show(_keep(_in_room(room_id, "PATCH", "", body)["room"], mine=True))


def new_code(room_id: str) -> dict:
    """초대 코드를 새로 만든다 — 앞의 코드로는 더 들어오지 못한다."""
    return _show(_keep(_in_room(room_id, "POST", "/code")["room"], mine=True))


def kick(room_id: str, member_id: str) -> dict:
    """한 사람을 내보낸다. 서버가 초대 코드도 새로 만든다."""
    return _show(_keep(_in_room(room_id, "DELETE", f"/members/{quote(member_id, safe='')}")["room"], mine=True))


def close(room_id: str) -> dict:
    """방을 닫는다 — 서버에서 방과 모든 사람의 이름표 · 되는 시간이 지워진다."""
    _in_room(room_id, "DELETE")
    _gone(room_id, tell=False)
    return view()


# ---------------------------------------------------------------- 뒤에서 확인하기

def tick() -> None:
    """들어 있는 방이 있으면 뒤에서 한 번 확인한다 — 화면이 자주 불러도 5분에 한 번쯤만. 방이 없으면 서버에 묻지 않는다."""
    global _working
    with _lock:
        if _working or time.monotonic() < _next:
            return
        if not _rooms(_load()):
            return
        _working = True
    threading.Thread(target=_work, name="team-check", daemon=True).start()


def _work() -> None:
    global _working, _next
    try:
        refresh()
        _next = time.monotonic() + C.EVERY
    except Exception as e:                                # noqa: BLE001 — 확인하지 못해도 사본은 그대로다. 화면에는 까닭만 적는다
        _next = time.monotonic() + C.RETRY
        with _lock:
            state = _load()
            if not isinstance(e, Failed) and not state.get("error"):
                traceback.print_exc()                     # backend.log 로 간다 — 같은 일이 이어져도 한 번만
            if _rooms(state):
                _save({**state, "error": e.message if isinstance(e, Failed) else "팀플 방을 확인하지 못했습니다. 잠시 뒤에 다시 합니다"})
    finally:
        _working = False
