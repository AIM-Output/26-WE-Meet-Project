"""무엇을 어떤 글로 올리고 언제 울리나 — 마감에서 나온 시각은 한국 시각(kst), 나머지는 이 PC 의 시각(utc)으로 적는다."""
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from phone import config as C
from phone.notices import build
from phone.picks import PICKS

SINCE = datetime(2026, 12, 1, 12, 0)
ALL = dict.fromkeys(PICKS, SINCE)                     # 전부 골라 둔 것


def utc(*when, zone=None) -> str:
    return datetime(*when, tzinfo=zone).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def kst(*when) -> str:
    return utc(*when, zone=timezone(timedelta(hours=9)))


def row(nid, came, fire=None, kind="deadline", title="제목", body="내용", read=None, missed=0):
    came = came.isoformat()
    return {"id": nid, "kind": kind, "title": title, "body": body, "fire_at": fire.isoformat() if fire else came,
            "delivered_at": came, "read_at": read, "missed": missed}


def plan(nid, at, kind="deadline", until=None, title="제목", body="내용"):
    return {"id": nid, "kind": kind, "title": title, "body": body, "at": at, "until": until}


def one(center=(), planned=(), since=ALL):
    items = build(list(center), list(planned), since)
    assert len(items) == 1
    return items[0]


def test_deadline_rings_at_its_time_and_stops_at_the_deadline():
    at, due = datetime(2026, 12, 30, 9), datetime(2026, 12, 30, 18)
    assert one(planned=[plan("dl:1:d0:1", at, until=due)]) == {
        "id": "dl:1:d0:1", "pick": "assignments", "kind": "deadline", "title": "제목", "body": "내용",
        "at": kst(2026, 12, 30, 9), "ring": kst(2026, 12, 30, 9), "until": kst(2026, 12, 30, 18)}
    assert one(planned=[plan("dl:1:d3:1", at, until=datetime(2027, 1, 2))])["until"] == kst(2026, 12, 30, 21)      # 12시간까지


def test_a_pc_on_another_clock_still_rings_at_korean_time():
    """마감은 한국 시각이다 — 다른 나라에 가 있거나 시간대를 잘못 맞춘 PC 에서도 휴대폰은 그 시각에 울린다. 새 소식은 PC 가 겪은 시각 그대로 (2026-12-31)."""
    here = Path(__file__).resolve().parent
    code = ("from test_notices import *\n"
            "nine = datetime(2026, 12, 30, 9)\n"
            "for nid in ('dl:1:d0:1', 'rem:ac:1:d3:1', 'sch:dl:www:1:d3', 'opp:dl:www:2:d3'):\n"
            "    early, came = one(planned=[plan(nid, nine, until=nine + timedelta(hours=9))]), one([row(nid, nine, nine)])\n"
            "    print(early['ring'], early['until'], came['at'], came['ring'])\n"
            "print(one([row('ec-post:1', datetime(2026, 12, 30, 14), kind='eclass')])['ring'])\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=here, capture_output=True, text=True, timeout=60,
                         env={**os.environ, "TZ": "PST8", "PYTHONPATH": f"{here.parent}{os.pathsep}{here}"})
    nine, six = kst(2026, 12, 30, 9), kst(2026, 12, 30, 18)
    assert out.stdout.splitlines() == [f"{nine} {six} {nine} {nine}"] * 4 + ["2026-12-30T22:00:00Z"], out.stderr


def test_same_ring_before_and_after_the_pc_wakes_up():
    """PC 가 꺼진 사이 휴대폰이 먼저 울린 것 — 나중에 PC 에 들어와도 울릴 시각이 같아야 두 번 울리지 않는다."""
    nine = datetime(2026, 12, 30, 9)
    late = datetime(2026, 12, 30, 15, 24, 7)
    for nid in ("dl:1:d1:202612300900", "rem:ac:1:d3:202612300900", "sch:dl:www:1:2027-01-02:d3", "opp:dl:www:2:2027-01-02:d3"):
        fire = late if nid.startswith(("sch", "opp")) else nine
        assert one([row(nid, late, fire, missed=1)])["ring"] == one(planned=[plan(nid, nine)])["ring"] == kst(2026, 12, 30, 9), nid
    # 브리핑 — 미리 만든 것은 예정보다 10분 뒤. 8시 40분에 켜서 새로 만들었으면 이미 울린 것이다
    eight = datetime(2026, 12, 30, 8)
    early = one(planned=[plan("briefing:2026-12-30", eight, "briefing")])
    assert early["ring"] == early["at"] == utc(2026, 12, 30, 8, 10)
    assert one([row("briefing:2026-12-30", datetime(2026, 12, 30, 8, 40), eight, "briefing")])["ring"] == early["ring"]


def test_briefing_made_on_time_goes_right_away_and_a_missed_one_stays_silent():
    eight = datetime(2026, 12, 30, 8)
    made = row("briefing:2026-12-30", datetime(2026, 12, 30, 8, 0, 30), eight, "briefing", title="진짜")
    both = one([made], [plan("briefing:2026-12-30", eight, "briefing", title="미리 만든 것")])
    assert (both["title"], both["ring"]) == ("진짜", utc(2026, 12, 30, 8, 0, 30))
    missed = row("briefing:2026-12-30", datetime(2026, 12, 30, 10, 24), eight, "briefing", missed=1)
    assert one([missed])["ring"] is None


def test_news_rings_when_it_arrives_but_not_at_night():
    ring = lambda *when: one([row("ec-post:1", datetime(*when), kind="eclass")])["ring"]    # noqa: E731
    assert ring(2026, 12, 30, 14, 5) == utc(2026, 12, 30, 14, 5)
    assert ring(2026, 12, 30, 21, 59) == utc(2026, 12, 30, 21, 59)
    assert ring(2026, 12, 30, 22, 0) == ring(2026, 12, 31, 4, 3) == ring(2026, 12, 31, 7, 59) == utc(2026, 12, 31, 8)
    assert ring(2026, 12, 31, 8, 0) == utc(2026, 12, 31, 8)
    night = one([row("ec-post:1", datetime(2026, 12, 31, 4, 3), kind="eclass")])
    assert night["at"] == utc(2026, 12, 31, 4, 3)                                 # 목록에는 온 시각 그대로


def test_bundle_rings_again_when_it_grows():
    first = one([row("dl-new:2026-12-30", datetime(2026, 12, 30, 10))])
    assert one([row("dl-new:2026-12-30", datetime(2026, 12, 30, 14))])["ring"] != first["ring"]


def test_silent_when_read_or_from_before_the_phone():
    came = datetime(2026, 12, 30, 14)
    assert one([row("ec-post:1", came, read="2026-12-30T14:01:00")])["ring"] is None
    before = one([row("ec-post:1", SINCE - timedelta(minutes=1))])
    assert before["ring"] is None and before["until"] is None and before["at"]


def test_only_what_is_picked():
    came = datetime(2026, 12, 30, 14)
    center = [row(f"{kind}:1", came, kind=kind) for kinds in PICKS.values() for kind in kinds] + [row("x:1", came, kind="처음 보는 종류")]
    planned = [plan("dl:1", came), plan("rem:1", came, "academic"), plan("briefing:2026-12-31", came, "briefing")]
    assert {i["pick"] for i in build(center, planned, ALL)} == set(PICKS) - {"graduation"}
    got = build(center, planned, {"assignments": SINCE, "graduation": SINCE})
    assert {i["id"] for i in got} == {"deadline:1", "change:1", "system:1", "dl:1"}
    assert build(center, planned, {}) == []


def test_picking_later_does_not_ring_what_already_came():
    """쓰던 중에 새로 고른 종류 — 이미 와 있던 것은 목록에만 넣는다. 먼저 고른 종류는 그대로 울린다."""
    came = datetime(2026, 12, 30, 14)
    items = build([row("dl:1:d0:1", came), row("exam:1", came, kind="exam")], [], {"assignments": SINCE, "exams": came + timedelta(hours=1)})
    assert {i["id"]: bool(i["ring"]) for i in items} == {"dl:1:d0:1": True, "exam:1": False}


def test_scholarship_verdict_stays_on_the_pc():
    came = datetime(2026, 12, 30, 14)
    got = one([row("sch:new:www:1", came, kind="scholarship", title="[해당] [교외] 보훈 장학생 선발", body="학생과 · D-5 · 제외 사유 확인")])
    assert (got["title"], got["body"]) == ("새 장학 · [교외] 보훈 장학생 선발", "D-5 · 조건에 맞는지는 PC에서 볼 수 있습니다")
    got = one([row("sch:new:www:1", came, kind="scholarship", title="[확인 필요] 장학생 선발", body="정보 입력 필요")])
    assert (got["title"], got["body"]) == ("새 장학 · 장학생 선발", "조건에 맞는지는 PC에서 볼 수 있습니다")
    bundle = one([row("sch:new:2026-12-30T14:00:00", came, kind="scholarship", title="새 장학 공지 7건", body="해당 2 · 확인 필요 5")])
    assert (bundle["title"], bundle["body"]) == ("새 장학 공지 7건", "해당 2 · 확인 필요 5")


def test_error_text_stays_on_the_pc():
    """오류 원문에는 PC 폴더 경로가 섞일 수 있다 — 윈도우 계정 이름은 흔히 본명이다."""
    came = datetime(2026, 12, 30, 14)
    raw = "FileNotFoundError: C:\\Users\\홍길동\\AppData\\Local\\UnivUs\\data · 마지막 성공 2026-12-04 12:02"
    got = one([row("dl-sys:streak:2026-12-30T08:00:00", came, kind="system", title="e클래스 수집이 3회 연속 실패했습니다", body=raw)])
    assert (got["title"], got["body"]) == ("e클래스 수집이 3회 연속 실패했습니다", "PC에서 수집 원천을 확인해 주세요 · 마지막 성공 2026-12-04 12:02")
    assert one([row("dl-sys:streak:x", came, kind="system", body="원인 불명")])["body"] == "PC에서 수집 원천을 확인해 주세요"


def test_long_text_and_long_lists_fit_what_the_server_takes():
    came = datetime(2026, 12, 30, 14)
    got = one([row("ec-post:1", came, title="가 \n" * 200, body="나" * 900)])
    assert len(got["title"]) == C.TITLE_MAX and got["title"].endswith("…") and "\n" not in got["title"]
    assert len(got["body"]) == C.BODY_MAX
    center = [row(f"ec-post:{n}", came - timedelta(minutes=n)) for n in range(700)]
    planned = [plan(f"dl:{n}:d1:1", came + timedelta(hours=n)) for n in range(700)]
    items = build(center, planned, ALL)
    assert len(items) == C.MAX_ITEMS
    ids = {i["id"] for i in items}
    assert "ec-post:0" in ids and "ec-post:699" not in ids and "dl:0:d1:1" in ids and "dl:699:d1:1" not in ids      # 가까운 것부터
    assert build([row("x" * 201, came)], [], ALL) == []


def test_order_does_not_depend_on_the_input():
    came = datetime(2026, 12, 30, 14)
    center = [row(f"ec-post:{n}", came) for n in range(5)]
    assert build(center, [], ALL) == build(center[::-1], [], ALL)
