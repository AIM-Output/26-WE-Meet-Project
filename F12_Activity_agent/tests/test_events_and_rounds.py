"""행사 게시판의 '기간'은 신청 마감이 아니다 · 같은 제목을 다시 올린 글 · 못 읽는 게시판 (2026-12-31 배포 전 점검)."""
import json
from datetime import date, datetime, timedelta

from conftest import TODAY, add_notice

from activity import notify, service, store
from activity.extract import title_key
from scholarship.config import BROKEN_RUNS

EVENT = "기간 : 2026.10.19.(월) ~ 2026.10.21.(수)(3일간)\n장소 : 우미컨퍼런스홀\n참여대상 : 전체(모든사람)\n발표자 모집 없이 누구나 들을 수 있습니다."
SEMINAR = "기간 : 2026.10.19.(월) 16:00 ~ 17:00\n장소 : 온라인(Zoom)\n참여대상 : 전체(모든사람)"
LONG = "기간 : 2026.10.12.(월) ~ 2026.11.27.(금)(47일간)\n참여대상 : 전체(모든사람)"


def item(con, profile, nid, today=TODAY):
    return next(i for i in service.evaluate(con, profile, today) if i["id"] == nid)


def test_event_date_is_not_an_application_deadline(profile):
    with store.connect() as con:
        add_notice(con, "events:1", "인문학 국제학술대회", EVENT, source="jnu_events")
        i = item(con, profile, "events:1")
        assert (i["isEvent"], i["status"], i["deadline"], i["daysLeft"]) == (True, "open", "2026-10-19", 9)


def test_saving_an_event_puts_its_first_day_in_the_calendar(profile, cal):
    a, b = (date.today() + timedelta(days=n) for n in (20, 22))
    with store.connect() as con:
        add_notice(con, "events:1", "인문학 국제학술대회", f"기간 : {a:%Y.%m.%d}. ~ {b:%Y.%m.%d}.(3일간)", source="jnu_events",
                   posted=date.today().isoformat())
        service.patch(con, "events:1", {"saved": True}, profile, add_event=cal.add, remove_event=cal.remove)
        ev, = cal.events.values()
        assert (ev["title"], ev["start"], ev["all_day"]) == ("[행사] 인문학 국제학술대회", a.isoformat(), True)
        assert f"{b:%Y.%m.%d}" in ev["memo"] and "신청은 본인이" not in ev["memo"]


def test_event_stays_open_until_its_last_day(profile):
    with store.connect() as con:
        add_notice(con, "events:1", "인문학 국제학술대회", EVENT, source="jnu_events")
        store.put_state(con, "events:1", progress="saved")
        day2 = item(con, profile, "events:1", TODAY + timedelta(days=10))
        assert (day2["status"], day2["deadline"], day2["daysLeft"]) == ("open", "2026-10-21", 1)
        after = item(con, profile, "events:1", TODAY + timedelta(days=12))
        assert (after["status"], after["askApplied"]) == ("expired", False)         # 행사에는 '지원하셨나요?'를 묻지 않는다


def test_event_with_a_time_and_a_long_one(profile):
    with store.connect() as con:
        add_notice(con, "events:2", "로컬리티 세미나", SEMINAR, source="jnu_events")
        add_notice(con, "events:3", "영어 학습 코칭", LONG, source="jnu_events")
        assert item(con, profile, "events:2")["deadline"] == "2026-10-19T16:00"
        assert item(con, profile, "events:3")["deadline"] == "2026-11-27"          # 한 주 넘게 이어지면 끝나는 날


def test_application_period_on_the_event_board_and_plain_period_elsewhere(profile):
    with store.connect() as con:
        add_notice(con, "events:4", "직무박람회 참가자 모집", SEMINAR + "\n신청기간 : 2026. 10. 5. ~ 2026. 10. 14.", source="jnu_events")
        add_notice(con, "www:5", "[모집공고] 캠프 참가자 모집", "기간 : 2026. 10. 12. ~ 2026. 10. 16.")
        a, b = item(con, profile, "events:4"), item(con, profile, "www:5")
        assert (a["isEvent"], a["deadline"]) == (False, "2026-10-14") and b["isEvent"] is False


def test_saved_event_alert_says_event(profile):
    sent = []
    with store.connect() as con:
        store.set_meta(con, "baseline_at", "2026-10-01T00:00:00")
        add_notice(con, "events:1", "인문학 국제학술대회", EVENT, source="jnu_events", first_seen="2026-09-30T00:00:00")
        store.put_state(con, "events:1", progress="saved", progress_at="2026-10-10T10:00:00")
        notify.deliver(con, profile, lambda nid, ref, title, body, href, upsert=False: sent.append((title, body)), datetime(2026, 10, 17, 10))
    assert sent == [("행사 D-2 · 인문학 국제학술대회", "담음 — 신청이 필요한지 원문에서 확인하세요")]


def test_event_that_has_begun_is_not_announced_again(profile):
    """첫날이 지나면 마감 칸이 끝나는 날로 바뀐다 — 그날을 두고 '행사 D-3' 이 한 번 더 가지 않게 (휴대폰에 맡기는 알림도)."""
    start = TODAY + timedelta(days=2)
    body = f"기간 : {start:%Y.%m.%d}. ~ {start + timedelta(days=4):%Y.%m.%d}.(5일간)\n참여대상 : 전체(모든사람)"
    sent = []
    with store.connect() as con:
        add_notice(con, "events:1", "인문학 국제학술대회", body, source="jnu_events")
        store.set_meta(con, "baseline_at", "2099-01-01T00:00:00")
        store.put_state(con, "events:1", progress="saved")
        for n in range(8):
            at = datetime.combine(TODAY + timedelta(days=n), datetime.min.time()).replace(hour=10)
            notify.deliver(con, profile, lambda nid, ref, title, *a, **k: sent.append((n, title)), at)
            if n >= 3:
                assert notify.planned(con, profile, at, at + timedelta(days=10)) == []
    assert sent == [(0, "행사 D-2 · 인문학 국제학술대회")]


def test_event_moved_to_another_day_moves_the_calendar(profile, cal):
    moved = []
    with store.connect() as con:
        add_notice(con, "events:1", "인문학 국제학술대회", EVENT, source="jnu_events")
        service.patch(con, "events:1", {"saved": True}, profile, add_event=cal.add, remove_event=cal.remove)
        add_notice(con, "events:1", "인문학 국제학술대회", EVENT.replace("10.19.(월)", "10.26.(월)").replace("10.21.(수)", "10.28.(수)"), source="jnu_events")
        store.follow_deadlines(con, lambda _id, was, now: moved.append((was, now)))
    assert moved == [("2026-10-19", "2026-10-26")]


def add(con, nid, posted, end, title="[취업정보]AI 토크토크 참가자 모집", **kw):
    add_notice(con, nid, title, f"신청기간 : 2026. 10. 1. ~ 2026. {end}.", posted=posted, first_seen=f"{posted}T09:00:00", **kw)
    store.group(con, title_key(title))


def test_reposted_notice_with_a_new_deadline_replaces_the_closed_one(profile):
    """예전에는 다시 올린 글이 이미 마감된 앞글 뒤에 숨어 목록에도 알림에도 나오지 않았다."""
    with store.connect() as con:
        add(con, "www:1", "2026-10-01", "10. 5")
        add(con, "www:2", "2026-10-08", "10. 20")
        ids = {i["id"]: i["status"] for i in service.evaluate(con, profile, TODAY)}
    assert ids == {"www:2": "open"}


def test_not_interested_also_clears_the_calendar(profile, cal):
    with store.connect() as con:
        add_notice(con, "www:1", "[공모전] AI 공모전 참가자 모집", "신청기간 : 2026. 10. 1. ~ 2026. 10. 20.")
        service.patch(con, "www:1", {"saved": True}, profile, add_event=cal.add, remove_event=cal.remove)
        assert cal.events
        service.patch(con, "www:1", {"progress": "skipped"}, profile, add_event=cal.add, remove_event=cal.remove)
        assert not cal.events and store.state(con, "www:1")["calendar_id"] is None


def test_broken_board_is_shown_and_told_once(profile):
    sent = []
    push = lambda nid, ref, title, body, href, upsert=False: sent.append((nid, title, href))   # noqa: E731
    with store.connect() as con:
        store.set_meta(con, "baseline_at", "2026-10-01T00:00:00")
        for key in ("jnu_notice", "lec"):
            store.put_source(con, key, last_run_at="2026-10-10T06:00:00")
        for _ in range(BROKEN_RUNS):
            store.count_failures(con, {"jnu_notice": {"ok": True}, "lec": {"ok": False, "status": "error"}})
        assert [b["key"] for b in service.overview(con, profile, TODAY)["broken"]] == ["lec"]
        for _ in range(2):
            notify.deliver(con, profile, push, datetime(2026, 10, 10, 10))
    assert len(sent) == 1 and sent[0][0].startswith("opp:src:") and sent[0][2] == "/opportunities?tab=sources"


def test_tile_numbers_are_kept_until_something_changes(profile, monkeypatch):
    calls = []
    real = service._status_summary
    monkeypatch.setattr(service, "_status_summary", lambda *a: calls.append(1) or real(*a))
    with store.connect() as con:
        add_notice(con, "www:1", "[공모전] AI 공모전 참가자 모집", "신청기간 : 2026. 10. 1. ~ 2026. 10. 20.")
        service.status_summary(con, profile, TODAY)
        assert service.status_summary(con, profile, TODAY)["match"] == 1 and len(calls) == 1
        other = {**profile, "interests": {"tags": [], "keywords": ["사진"], "exclude": []}}
        assert service.status_summary(con, other, TODAY)["match"] == 0
        service.patch(con, "www:1", {"saved": True}, profile)
        assert service.status_summary(con, profile, TODAY)["saved"] == 1


def test_stored_event_flag_survives_a_rebuild(profile):
    with store.connect() as con:
        add_notice(con, "events:1", "인문학 국제학술대회", EVENT, source="jnu_events")
        con.execute("UPDATE notices SET extract_ver = 0, info = ?", (json.dumps({"title": "x"}),))
        service.refresh(con)
        assert item(con, profile, "events:1")["isEvent"] is True
