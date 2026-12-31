"""공지를 따라가는 규칙 — 연기·정정·취소·고친 글, 사용자가 적은 칸, 알림 한 번 (F5-R01~R03, 2026-12-31 배포 전 점검).

여기 있는 것은 모두 실제로 틀렸던 것이다: 확정된 시험이 엉뚱한 날짜로 옮겨지거나, 바뀐 날짜가 소리 없이 지나갔다.
"""
from datetime import date, timedelta

import pytest

from exams import api, defaults, service, store

from conftest import TODAY, add_exam, courses, make_eclass  # noqa: E402

SE = "74261"                                             # 소프트웨어공학론 — 화·목 15:00
OS = "74245"                                             # 운영체제 — 월·수 13:00
MIDTERM = ("2026-10-10 09:00", "중간고사 안내", "일시: 10월 22일(목) 15:00 ~ 16:15\n장소: 공7-223\n시험 범위: 3~7주차")
FINAL = ("2026-11-20 09:00", "기말고사 안내", "일시: 12월 17일(목) 15:00 ~ 16:15\n장소: 공7-223\n시험 범위: 9~14주차")
DECEMBER = date(2026, 12, 1)


def sync(con, *posts, today=TODAY, course=SE):
    """그 과목 게시판이 이 글들일 때 공지를 다시 읽는다 → (결과, 보낸 알림들)."""
    make_eclass([(course, *p) for p in posts])
    sent = []
    return service.sync_notices(con, today, notify=sent.append, get_courses=courses), sent


def only(con, course=SE, etype="midterm"):
    rows = [r for r in store.exam_rows(con) if r["course_id"] == course and r["type"] == etype]
    assert len(rows) == 1, [dict(r) for r in rows]
    return rows[0]


# ---------------------------------------------------------------- 확정된 시험일은 확실한 말로만 옮긴다

@pytest.mark.parametrize("title, body", [
    ("기말고사 추가시험 안내", "일시: 12월 22일(화) 15:00\n장소: 공7-111"),
    ("재시험 안내", "기말고사 재시험: 12월 22일(화) 15:00"),
    ("수업 안내", "기말고사 전 마지막 수업은 12월 10일입니다."),
    ("휴강 안내", "12월 8일은 휴강입니다. 기말고사 준비를 잘 하세요."),
    ("기말고사 질의응답", "기말고사 질의응답: 12월 11일(금) 15:00"),
    ("기말고사 범위", "교재 5.1절부터 8.4절까지입니다."),
    ("보강 안내", "기말고사 전 보강 일시: 12월 9일(수) 18:00"),
    ("수업 안내", "기말고사 12월 21일"),                          # 확신이 낮고 '바꾼다'는 말도 없다
])
@pytest.mark.parametrize("together", [True, False])
def test_known_final_stays_when_a_later_post_only_mentions_it(db, title, body, together):
    later = ("2026-12-01 09:00", title, body)
    if not together:
        sync(db, FINAL, today=DECEMBER)
    out, sent = sync(db, FINAL, later, today=DECEMBER)
    row = only(db, etype="final")
    assert (row["date"], row["time"], row["place"], row["status"]) == ("2026-12-17", "15:00", "공7-223", "confirmed")
    assert out["postponed"] == [] and sent == []


def test_a_doubtful_other_date_becomes_a_note(db):
    sync(db, FINAL, today=DECEMBER)
    sync(db, FINAL, ("2026-12-01 09:00", "수업 안내", "기말고사 12월 21일"), today=DECEMBER)
    notes = service.overview(db, courses, today=DECEMBER)["notes"]
    assert [(n["examId"], n["title"]) for n in notes] == [(only(db, etype="final")["id"], "수업 안내")]
    assert "12/21(월)" in notes[0]["why"] and "기말고사" in notes[0]["why"]

    service.patch_exam(db, notes[0]["examId"], form(only(db, etype="final"), date="2026-12-21"), courses, DECEMBER)
    assert service.overview(db, courses, today=DECEMBER)["notes"] == []      # 그 공지를 보고 날짜를 고쳤다 — 다음 수집을 기다리지 않고 사라진다


@pytest.mark.parametrize("body", [
    "중간고사는 10월 29일로 연기합니다.",
    "중간고사 날짜를 10월 29일로 변경합니다.",
    "중간고사를 일주일 미뤄 10월 29일(목)에 봅니다.",
])
def test_an_informal_postponement_moves_the_exam_but_asks(db, body):
    sync(db, MIDTERM)
    out, sent = sync(db, MIDTERM, ("2026-10-13 09:00", "공지", body))
    row = only(db)
    assert (row["date"], row["status"]) == ("2026-10-29", "review")
    assert [(p["from"], p["to"]) for p in out["postponed"]] == [("2026-10-22", "2026-10-29")]
    assert len(sent) == 1 and "바뀌었습니다" in sent[0]["title"] and "확인" in sent[0]["body"]
    assert "10월 29일" in store.jload(row["evidence"], [])[0]["quote"]      # '확인 필요' 카드는 날짜를 바꾼 말을 보여 준다


# ---------------------------------------------------------------- 같은 날짜를 다시 말한 공지

def test_a_reminder_does_not_erase_time_place_and_scope(db):
    sync(db, MIDTERM)
    before = dict(only(db))
    out, sent = sync(db, MIDTERM, ("2026-10-13 09:00", "중간고사 안내", "중간고사는 10월 22일입니다. 신분증을 가져오세요."))
    row = only(db)
    keep = ("date", "time", "end_time", "place", "scope_weeks", "status")
    assert {k: row[k] for k in keep} == {k: before[k] for k in keep}
    assert row["time"] == "15:00" and row["place"] == "공7-223" and sent == []


def test_a_reminder_can_change_only_the_room(db):
    sync(db, MIDTERM)
    sync(db, MIDTERM, ("2026-10-13 09:00", "중간고사 장소 변경", "중간고사 10월 22일(목)\n장소: 공7-111"))
    row = only(db)
    assert (row["date"], row["time"], row["end_time"], row["place"]) == ("2026-10-22", "15:00", "16:15", "공7-111")


# ---------------------------------------------------------------- 같은 날의 원래 공지와 정정 · 순서

FIRST = ("2026-10-12 09:00", "중간고사 안내", "일시: 10월 22일(목) 15:00")
FIXED = ("2026-10-12 14:00", "중간고사 일정 정정", "일시: 10월 29일(목) 15:00")


@pytest.mark.parametrize("posts", [(FIRST, FIXED), (FIXED, FIRST)])
def test_the_last_word_of_the_day_wins_in_any_stored_order(db, posts):
    """manifest 는 e클래스 목록 순서(최신이 먼저)라 원래 공지가 나중에 읽혀 정정을 되돌렸다."""
    out, sent = sync(db, *posts)
    assert only(db)["date"] == "2026-10-29" and sent == []       # 처음 넣는 시험이다 — 바뀐 것이 아니다
    for _ in range(2):
        out, sent = sync(db, *posts)
        assert (only(db)["date"], out["updated"], sent) == ("2026-10-29", 0, [])


def test_original_then_correction_is_one_alert(db):
    sync(db, ("2026-10-10 09:00", "중간고사 안내", "일시: 10월 20일(화) 15:00"))
    out, sent = sync(db, FIXED, FIRST, ("2026-10-10 09:00", "중간고사 안내", "일시: 10월 20일(화) 15:00"))
    assert only(db)["date"] == "2026-10-29"
    assert [(p["from"], p["to"]) for p in out["postponed"]] == [("2026-10-20", "2026-10-29")] and len(sent) == 1


def test_an_edited_post_is_read_again(db):
    """교수가 올린 글을 고쳤다 (F6 가 글을 다시 받아 온다)."""
    sync(db, MIDTERM)
    out, sent = sync(db, ("2026-10-10 09:00", "중간고사 안내", "일시: 10월 29일(목) 15:00 ~ 16:15\n장소: 공7-223"))
    assert only(db)["date"] == "2026-10-29" and len(sent) == 1


def test_an_edited_date_beats_a_reminder_posted_in_between(db):
    reminder = ("2026-10-12 09:00", "중간고사 안내", "중간고사 10월 22일(목) 15:00")
    sync(db, MIDTERM, reminder)
    _, sent = sync(db, ("2026-10-10 09:00", "중간고사 안내", "일시: 10월 29일(목) 15:00 ~ 16:15\n장소: 공7-223"), reminder)
    assert only(db)["date"] == "2026-10-29" and len(sent) == 1
    _, sent = sync(db, ("2026-10-10 09:00", "중간고사 안내", "일시: 10월 29일(목) 15:00 ~ 16:15\n장소: 공7-223"), reminder)
    assert only(db)["date"] == "2026-10-29" and sent == []


def test_a_postponement_stays_after_its_post_is_gone(db):
    informal = ("2026-10-13 09:00", "공지", "중간고사는 10월 29일로 연기합니다.")
    sync(db, MIDTERM, informal)
    make_eclass([(SE, *MIDTERM)])                                # 연기를 알린 글을 교수가 지웠다
    sent = []
    service.sync_notices(db, TODAY, notify=sent.append, get_courses=courses)
    assert only(db)["date"] == "2026-10-29" and sent == []
    assert notes(db) == []


def test_fixing_a_typo_does_not_bring_the_old_date_back(db):
    moved = ("2026-10-12 09:00", "중간고사 연기 안내", "일시: 10월 29일(목) 15:00")
    sync(db, MIDTERM, moved)
    _, sent = sync(db, (*MIDTERM[:2], MIDTERM[2] + "\n신분증을 가져오세요."), moved)
    assert only(db)["date"] == "2026-10-29" and sent == []


# ---------------------------------------------------------------- 사용자가 적은 칸 (F5-R03)

POSTPONED = ("2026-10-13 09:00", "중간고사 연기 안내", "일시: 10월 29일(목) 15:00 ~ 16:15")


def test_confirming_does_not_freeze_the_date(db):
    """'맞아요'는 공지가 맞다는 말이지 고친 것이 아니다 — 연기 공지를 알림도 없이 버렸다."""
    informal = ("2026-10-10 09:00", "수업 안내", "중간고사 10월 22일")
    sync(db, informal)
    eid = only(db)["id"]
    out = service.patch_exam(db, eid, {"status": "confirmed"}, courses, TODAY)
    assert (out["status"], out["edited"]) == ("confirmed", False)
    sync(db, informal)
    assert only(db)["status"] == "confirmed"                     # 다시 읽어도 맞다고 한 것은 그대로다
    _, sent = sync(db, informal, POSTPONED)
    assert (only(db)["date"], only(db)["status"]) == ("2026-10-29", "confirmed") and len(sent) == 1


def form(e, **changed):
    """화면의 수정 창은 고치지 않은 칸까지 다 보낸다 (ExamForm)."""
    return {"type": e["type"], "date": e["date"], "time": e["time"], "place": e["place"],
            "scopeWeeks": store.jload(e["scope_weeks"], []), "scopeNote": e["scope_note"], **changed}


@pytest.mark.parametrize("changed, column, value", [
    ({"place": "정보마루 301"}, "place", "정보마루 301"),
    ({"scopeWeeks": [3, 4], "scopeNote": "4장까지"}, "scope_weeks", "[3, 4]"),
])
def test_typing_the_room_or_scope_does_not_freeze_the_date(db, changed, column, value):
    sync(db, FIRST)
    row = only(db)
    out = service.patch_exam(db, row["id"], form(row, **changed), courses, TODAY)
    assert out["edited"] is True
    sync(db, FIRST, ("2026-10-13 09:00", "중간고사 안내", "일시: 10월 22일(목) 15:00\n장소: 공7-111\n시험 범위: 1~2주차"))
    assert only(db)[column] == value                             # 적은 칸은 공지가 덮지 않는다
    _, sent = sync(db, FIRST, POSTPONED)
    assert (only(db)["date"], only(db)[column]) == ("2026-10-29", value) and len(sent) == 1


def test_a_room_typed_for_a_guessed_date_leaves_it_a_guess(db, semester):
    service.overview(db, courses, today=TODAY)
    row = only(db)
    out = service.patch_exam(db, row["id"], form(row, place="정보마루 301"), courses, TODAY)
    assert (out["isAuto"], out["place"]) == (True, "정보마루 301")
    sync(db, ("2026-10-13 09:00", "중간고사 안내", "일시: 10월 26일(월) 10:00"))
    assert (only(db)["date"], only(db)["place"]) == ("2026-10-26", "정보마루 301")


def test_saving_a_guessed_date_unchanged_makes_it_mine(db, semester):
    service.overview(db, courses, today=TODAY)
    row = only(db)
    assert service.patch_exam(db, row["id"], form(row), courses, TODAY)["source"] == "manual"


def test_a_date_typed_by_the_student_is_kept_and_the_difference_shown(db):
    sync(db, FIRST)
    eid = only(db)["id"]
    assert service.patch_exam(db, eid, {"date": "2026-10-24"}, courses, TODAY)["offer"] is None
    _, sent = sync(db, FIRST)
    assert sent == [] and service.overview(db, courses, today=TODAY)["exams"][0]["offer"] is None      # 알고 고친 날짜는 묻지 않는다

    out, sent = sync(db, FIRST, POSTPONED)
    e = service.overview(db, courses, today=TODAY)["exams"][0]
    assert (e["date"], out["updated"]) == ("2026-10-24", 0)
    assert e["offer"]["text"] == "공지에는 10월 29일(목)로 되어 있습니다" and e["offer"]["noticeUrl"]
    assert len(sent) == 1 and "10/29" in sent[0]["body"] and "10/24" in sent[0]["body"]
    _, sent = sync(db, FIRST, POSTPONED)
    assert sent == []                                            # 같은 날짜로는 한 번만 알린다


def test_taking_the_notice_date_follows_the_notice_again(db):
    sync(db, FIRST)
    eid = only(db)["id"]
    service.patch_exam(db, eid, {"date": "2026-10-24", "place": "정보마루 301"}, courses, TODAY)
    sync(db, FIRST, POSTPONED)
    out = service.patch_exam(db, eid, {"offer": "take"}, courses, TODAY)
    assert (out["date"], out["time"], out["endTime"], out["place"]) == ("2026-10-29", "15:00", "16:15", "정보마루 301")
    assert (out["source"], out["status"], out["offer"]) == ("notice", "confirmed", None)
    again = ("2026-10-14 09:00", "중간고사 재연기 안내", "일시: 11월 5일(목) 15:00")
    _, sent = sync(db, FIRST, POSTPONED, again)
    assert (only(db)["date"], only(db)["place"]) == ("2026-11-05", "정보마루 301") and len(sent) == 1


def test_keeping_my_date_asks_again_only_when_the_notice_changes_again(db):
    e = add_exam(db, when="2026-10-24")                          # 공지보다 먼저 직접 넣은 시험
    sync(db, POSTPONED)
    assert service.overview(db, courses, today=TODAY)["exams"][0]["offer"]
    out = service.patch_exam(db, e["id"], {"offer": "keep"}, courses, TODAY)
    assert (out["date"], out["source"], out["offer"]) == ("2026-10-24", "manual", None)
    _, sent = sync(db, POSTPONED)
    assert sent == [] and service.overview(db, courses, today=TODAY)["exams"][0]["offer"] is None
    _, sent = sync(db, POSTPONED, ("2026-10-14 09:00", "중간고사 재연기 안내", "일시: 11월 5일(목) 15:00"))
    assert len(sent) == 1 and service.overview(db, courses, today=TODAY)["exams"][0]["offer"]["date"] == "2026-11-05"


def test_offer_answers_are_checked(db):
    e = add_exam(db)
    with pytest.raises(service.Conflict):
        service.patch_exam(db, e["id"], {"offer": "take"}, courses, TODAY)
    for bad in ({"offer": "아무거나"}, {"offer": "take", "date": "2026-10-30"}):
        with pytest.raises(service.Invalid):
            service.patch_exam(db, e["id"], bad, courses, TODAY)


def legacy(con, exam_id, **values):
    """적은 칸을 기억하지 않던 때(2026-12-31 전)의 손댄 줄 — edited 만 서 있다."""
    store.update_exam(con, exam_id, {"edited": 1, "own": "", "offer": "", "status": "confirmed", **values})
    con.commit()


def test_rows_confirmed_before_the_update_catch_up(db):
    sync(db, FIRST)
    legacy(db, only(db)["id"], place="정보마루 301")
    _, sent = sync(db, FIRST, POSTPONED)
    assert (only(db)["date"], only(db)["place"]) == ("2026-10-29", "정보마루 301") and len(sent) == 1


def test_dates_typed_before_the_update_are_kept_and_only_newer_notices_ask(db):
    sync(db, FIRST)
    legacy(db, only(db)["id"], date="2026-10-24")
    _, sent = sync(db, FIRST)
    assert (only(db)["date"], sent) == ("2026-10-24", [])         # 업데이트한 첫날 알던 것으로 알림이 쏟아지지 않는다
    _, sent = sync(db, FIRST, POSTPONED)
    assert only(db)["date"] == "2026-10-24" and len(sent) == 1


# ---------------------------------------------------------------- 옮겨진 시험의 수업 시간

def test_class_time_follows_the_new_day(db, semester):
    """월요일 13:00~14:50 수업 시간으로 채운 시각이 수요일(13:00~13:50)로 옮긴 뒤에도 남았다."""
    fill = lambda: defaults.ensure(db, TODAY, courses, force=True)      # noqa: E731 — 시각을 수업 시간으로 채운다
    monday = ("2026-10-10 09:00", "중간고사 안내", "일시: 10월 19일(월)")
    sync(db, monday, course=OS)
    fill()
    assert (only(db, OS)["time"], only(db, OS)["end_time"], only(db, OS)["time_auto"]) == ("13:00", "14:50", 1)
    sync(db, monday, ("2026-10-13 09:00", "중간고사 연기 안내", "일시: 10월 28일(수)"), course=OS)
    fill()
    row = only(db, OS)
    assert (row["date"], row["time"], row["end_time"]) == ("2026-10-28", "13:00", "13:50")
    sync(db, monday, ("2026-10-13 09:00", "중간고사 연기 안내", "일시: 10월 28일(수) 13:00 ~ 13:50"), course=OS)
    assert only(db, OS)["time_auto"] == 0                         # 공지가 시각을 말했다 — '수업 시간'이 아니다


# ---------------------------------------------------------------- 보지 않는다는 공지

CANCELLED = ("2026-10-13 09:00", "중간고사 취소 안내", "중간고사는 보지 않습니다. 10월 30일까지 과제로 대체합니다.")


def test_a_cancelled_exam_is_asked_about_not_deleted(db):
    sync(db, MIDTERM)
    out, sent = sync(db, MIDTERM, CANCELLED)
    e = service.overview(db, courses, today=TODAY)["exams"][0]
    assert (e["date"], e["time"], e["needsReview"], e["calledOff"]) == ("2026-10-22", "15:00", True, True)
    assert "보지 않습니다" in e["evidence"][0]["quote"] or "취소" in e["evidence"][0]["quote"]
    assert len(sent) == 1 and "보지 않을 수도" in sent[0]["title"]

    service.patch_exam(db, e["id"], {"status": "confirmed"}, courses, TODAY)       # 그대로 본다고 했다 → 다시 묻지 않는다
    _, sent = sync(db, MIDTERM, CANCELLED)
    assert (only(db)["status"], sent) == ("confirmed", [])


def test_a_cancelled_exam_that_was_only_a_guess(db, semester):
    service.overview(db, courses, today=TODAY)
    assert only(db)["source"] == "auto"
    _, sent = sync(db, CANCELLED)
    row = only(db)
    assert (row["source"], row["status"], row["date"]) == ("auto", "review", "2026-10-20") and len(sent) == 1
    service.overview(db, courses, today=TODAY)
    assert only(db)["status"] == "review"


def test_a_guess_made_after_the_cancellation_starts_as_a_question(db, semester):
    """기말고사는 중간고사가 끝난 뒤에 잡힌다 — 그 전에 '과제로 대체'가 올라와 있을 수 있다."""
    sync(db, ("2026-10-13 09:00", "기말고사 안내", "기말고사는 과제로 대체합니다. 12월 18일까지 제출하세요."))
    later = date(2026, 11, 2)
    service.overview(db, courses, today=later)
    row = only(db, etype="final")
    assert (row["source"], row["status"]) == ("auto", "review")
    assert row["date"] != "2026-12-18"                            # 과제 마감일이 시험일이 되지 않는다
    assert service.exam_view(row, service.course_map(courses), later)["calledOff"] is True


@pytest.mark.parametrize("source", ["notice", "manual", "auto"])
def test_a_cancelled_exam_does_not_come_back_once_deleted(db, semester, source):
    """'시험이 없으면 지우세요' 라고 해 놓고, 직접 넣은 시험을 지우면 그 자리에 임의 일정이 곧바로 다시 잡혔다."""
    posts = [MIDTERM] if source == "notice" else []
    if source == "manual":
        add_exam(db, when="2026-10-22")
    elif source == "auto":
        service.overview(db, courses, today=TODAY)
    sync(db, *posts, CANCELLED)
    e = service.exam_view(only(db), service.course_map(courses), TODAY)
    assert (e["source"], e["calledOff"]) == (source, True)
    service.delete_exam(db, e["id"])
    sync(db, *posts, CANCELLED)
    left = service.overview(db, courses, today=TODAY)
    assert [x for x in left["exams"] if x["courseId"] == SE and x["type"] == "midterm"] == []


def test_the_exam_is_back_when_a_later_notice_gives_its_date(db):
    sync(db, MIDTERM, CANCELLED)
    assert only(db)["status"] == "review"
    sync(db, MIDTERM, CANCELLED, ("2026-10-14 09:00", "중간고사 안내", "일시: 10월 22일(목) 15:00 ~ 16:15\n장소: 공7-223"))
    assert only(db)["status"] == "confirmed"


# ---------------------------------------------------------------- 예전 규칙이 잘못 넣은 시험

def false_exam(con, **values):
    """예전 규칙이 '교재 5.1절' 을 읽어 넣은 줄 — 지금 규칙으로 그 글에는 시험일이 없다."""
    row = {"id": service.exam_id(SE, "final", ""), "course_id": SE, "type": "final", "title": "기말고사", "date": "2027-05-01",
           "source": "notice", "notice_key": "1000:0", "added_at": store.now(), "seen_at": store.now(), **values}
    store.upsert_exam(con, row)
    con.commit()
    return row["id"]


SCOPE_POST = ("2026-11-20 09:00", "기말고사 범위", "교재 5.1절부터 8.4절까지입니다.")


def test_a_false_exam_is_removed_quietly(db):
    false_exam(db)
    _, sent = sync(db, SCOPE_POST, today=DECEMBER)
    assert store.exam_rows(db, include_removed=True) == [] and sent == []


LAST_CLASS = ("2026-11-20 09:00", "수업 안내", "기말고사 전 마지막 수업은 12월 10일(목)입니다.")


def test_an_exam_whose_line_is_still_there_is_asked_about_not_deleted(db):
    """읽는 규칙만 달라졌고 공지는 그대로다 — 맞게 확정해 둔 시험이 말없이 사라지면 안 된다 (2026-12-31 재검토)."""
    eid = false_exam(db, date="2026-12-10", status="confirmed", posted_at="2026-11-20T09:00:00",
                     evidence=store.jdump([{"quote": LAST_CLASS[2], "url": "u"}]))
    for updated in (1, 0):                                      # 처음 한 번만 — 다음 수집부터는 그대로다
        out, sent = sync(db, LAST_CLASS, today=DECEMBER)
        assert (store.exam(db, eid)["status"], out["updated"], sent) == ("review", updated, [])
    service.patch_exam(db, eid, {"status": "confirmed"}, courses, DECEMBER)
    sync(db, LAST_CLASS, today=DECEMBER)
    assert store.exam(db, eid)["status"] == "confirmed"         # 맞다고 했으면 다시 묻지 않는다


def test_an_exam_whose_line_was_taken_out_is_removed(db):
    false_exam(db, date="2026-12-10", posted_at="2026-11-20T09:00:00", evidence=store.jdump([{"quote": LAST_CLASS[2], "url": "u"}]))
    sync(db, (*LAST_CLASS[:2], "강의실이 공7-223 으로 바뀌었습니다. 기말고사 날짜는 따로 알립니다."), today=DECEMBER)
    assert store.exam_rows(db, include_removed=True) == []


def test_a_long_cancellation_is_asked_once(db):
    """200자에서 자른 자리가 빈칸이면 적어 둔 근거와 글자가 달라 수집할 때마다 '시험이 없다는 공지' 알림이 다시 갔다."""
    line = "기말고사는 과제로 대체합니다. " + "가" * 181
    line = line + " " * (200 - len(line)) + "나머지 안내입니다"
    long = ("2026-12-01 09:00", "기말고사 안내", line)
    assert line[199] == " " and len(line) > 200
    sync(db, FINAL, today=DECEMBER)
    sent = [sync(db, FINAL, long, today=DECEMBER)[1] for _ in range(3)]
    assert [len(x) for x in sent] == [1, 0, 0]


@pytest.mark.parametrize("touched", [{"edited": 1}, {"own": '["status"]'}, {"scope_all": 1}, {"ready_at": "2026-11-21T09:00:00"},
                                     {"date": "2026-11-01"}, {"notice_key": "1000:9"}])
def test_a_touched_past_or_unread_exam_is_not_removed(db, touched):
    eid = false_exam(db, **touched)
    sync(db, SCOPE_POST, today=DECEMBER)
    assert store.exam(db, eid) is not None


def test_an_exam_with_a_study_plan_is_not_removed(db):
    eid = false_exam(db, date="2026-12-17")
    service.create_plan(db, eid, {"totalPages": 30}, DECEMBER, courses)
    sync(db, SCOPE_POST, today=DECEMBER)
    assert store.exam(db, eid) is not None


# ---------------------------------------------------------------- 알림은 한 번, 잃지 않고

def test_a_change_first_read_by_the_page_still_alerts(db):
    """화면 목록이 먼저 공지를 읽으면 알림을 보낼 곳이 없어 바뀐 날짜가 소리 없이 지나갔다."""
    sync(db, FIRST)
    make_eclass([(SE, *FIRST), (SE, *POSTPONED)])
    assert service.overview(db, courses, today=TODAY)["exams"][0]["date"] == "2026-10-29"
    sent = []
    service.status_summary(db, courses, today=TODAY, notify=sent.append)
    assert [a["title"] for a in sent] == ["소프트웨어공학론 중간고사 날짜가 바뀌었습니다"]
    service.status_summary(db, courses, today=TODAY, notify=sent.append)
    assert len(sent) == 1


def test_the_briefing_and_the_calendar_read_what_was_collected_overnight(db, monkeypatch):
    """앱을 켜면 대시보드가 상태보다 브리핑·캘린더를 먼저 부른다. 새벽 수집이 받아 둔 공지를 아직 읽지 않은 때라
    그날 브리핑(한 번 만들면 하루 종일 그대로다)에 새 시험이 빠지고 옮겨진 시험은 옛 날짜로 나왔다."""
    class Morning(date):
        @classmethod
        def today(cls):
            return cls(2026, 10, 13)

    monkeypatch.setattr(service, "date", Morning)
    monkeypatch.setattr(defaults, "date", Morning)
    quiz = ("2026-10-12 21:00", "퀴즈 안내", "퀴즈: 10월 14일(수) 15:00")
    make_eclass([(SE, *quiz)])
    assert [e["start"][:10] for e in api.calendar_events(get_courses=courses)] == ["2026-10-14"]
    make_eclass([(SE, *quiz), (SE, *MIDTERM), (SE, "2026-10-12 22:00", "중간고사 일정 변경 안내", "일시: 10월 15일(목) 15:00")])
    assert [(x["type"], x["date"]) for x in api.today_block(courses)["soon"]] == [("quiz", "2026-10-14"), ("midterm", "2026-10-15")]


def test_no_alert_about_an_exam_that_is_over(db):
    sync(db, FIRST, today=date(2026, 11, 10))
    _, sent = sync(db, FIRST, POSTPONED, today=date(2026, 11, 10))
    assert only(db)["date"] == "2026-10-29" and sent == []


# ---------------------------------------------------------------- 날짜를 잡지 못한 공지 (F5-R02)

def notes(con, today=TODAY):
    return service.overview(con, courses, today=today)["notes"]


def test_a_notice_without_a_date_is_shown_until_closed(db):
    sync(db, ("2026-10-12 09:00", "Midterm Exam", "The midterm will be held during class time."))
    n, = notes(db)
    assert (n["course"], n["title"], n["type"], n["typeLabel"]) == ("소프트웨어공학론", "Midterm Exam", "midterm", "중간고사")
    assert n["url"] and "날짜를 찾지 못했습니다" in n["why"]
    service.dismiss_note(db, n["key"])
    assert notes(db) == []
    sync(db, ("2026-10-12 09:00", "Midterm Exam", "The midterm will be held in room 223."))
    assert len(notes(db)) == 1                                    # 교수가 글을 고쳤다 — 다시 볼 일이다
    with pytest.raises(service.Invalid):
        service.dismiss_note(db, None)


def test_a_note_goes_away_when_the_exam_is_known_or_old(db, semester):
    post = ("2026-10-12 09:00", "중간고사 안내", "중간고사 일정은 추후 공지합니다.")
    sync(db, post)
    defaults.ensure(db, TODAY, courses, force=True)
    guess = only(db)
    assert guess["source"] == "auto" and guess["date"] > TODAY.isoformat()
    assert len(notes(db)) == 1                                    # 임의 일정은 아는 날짜가 아니다
    assert notes(db, date.fromisoformat(guess["date"]) + timedelta(days=1)) == []       # 그 날도 지났으면 끝난 시험이다
    sync(db, post, POSTPONED)
    assert notes(db) == []


def test_an_old_note_goes_away_by_itself(db):
    sync(db, ("2026-10-12 09:00", "중간고사 안내", "중간고사 일정은 추후 공지합니다."))
    assert len(notes(db, date(2026, 11, 11))) == 1 and notes(db, date(2026, 11, 12)) == []


# ---------------------------------------------------------------- 다시 만든 계획 · 곧 볼 시험

def test_replanning_does_not_double_the_finished_pages(db):
    """'다시 만들기' 두 번이면 끝낸 15쪽이 공부 캘린더에 45쪽으로 보였다."""
    e = add_exam(db)
    plan = lambda: service.create_plan(db, e["id"], {"totalPages": 120, "reviewDays": 2, "pageMinutes": 2.5}, TODAY, courses)["plan"]["planId"]  # noqa: E731
    service.patch_day(db, plan(), TODAY.isoformat(), {"done": True}, TODAY, courses)
    plan(), plan()
    day = next(d for d in service.study_calendar(db, "2026-10-01", "2026-10-31", courses, TODAY)["days"] if d["date"] == TODAY.isoformat())
    assert (day["totalPages"], len(day["blocks"])) == (15, 1)


def test_every_exam_within_three_days_is_listed_with_how_sure_it_is(db):
    add_exam(db, when="2026-10-13", etype="quiz")
    add_exam(db, when="2026-10-14", etype="etc")
    store.update_exam(db, add_exam(db, when="2026-10-14", course=OS)["id"], {"source": "auto"})
    store.update_exam(db, add_exam(db, when="2026-10-16")["id"], {"status": "review"})
    add_exam(db, when="2026-10-17", etype="presentation")
    today = service.today_block(db, TODAY, service.course_map(courses))
    assert [(x["dday"], x["typeLabel"], x["unsure"]) for x in today["soon"]] == [
        (0, "퀴즈", ""), (1, "중간고사", "예상"), (1, "기타", ""), (3, "중간고사", "확인 필요")]
    assert today["nextExam"] == today["soon"][0]


# ---------------------------------------------------------------- 화면이 부르는 길 (진짜 오늘부터 센다)

@pytest.fixture()
def web(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from exams import api
    app = FastAPI()
    app.include_router(api.build_router(courses))
    return TestClient(app)


def board(web, *posts):
    """오늘 올라온 글 [(시각, 제목, 본문)] 로 공지를 다시 읽고 시험 목록을 받는다."""
    make_eclass([(SE, f"{date.today()} {hour}", title, body) for hour, title, body in posts])
    assert web.post("/api/exams/sync").status_code == 200
    return web.get("/api/exams").json()


def test_a_note_is_closed_from_the_screen(web):
    (note,) = board(web, ("09:00", "기말고사 안내", "기말고사 날짜는 추후 공지합니다."))["notes"]
    assert (note["course"], note["typeLabel"], note["title"]) == ("소프트웨어공학론", "기말고사", "기말고사 안내")
    assert web.post("/api/exams/notes/dismiss", json={"key": note["key"]}).json()["dismissed"] == note["key"]
    assert web.get("/api/exams").json()["notes"] == []
    refused = web.post("/api/exams/notes/dismiss", json={})
    assert refused.status_code == 422 and "새로 고쳐" in refused.json()["detail"]


def test_a_note_says_that_its_day_is_a_guess(web):
    """게시판 이름에 적은 공지는 올라온 날을 짐작한 것이다 — 화면이 '무렵'을 붙인다 (2026-12-31)."""
    assert board(web, ("09:00", "기말고사 안내", "기말고사 날짜는 추후 공지합니다."))["notes"][0]["about"] is False
    make_eclass([(SE, f"~{date.today()}", "기말고사 일정은 추후 안내합니다", "")])
    assert web.post("/api/exams/sync").status_code == 200
    (note,) = web.get("/api/exams").json()["notes"]
    assert note["about"] is True and note["postedAt"] == date.today().isoformat()


def test_the_date_in_the_notice_is_taken_from_the_screen(web):
    mine, first, last = (date.today() + timedelta(days=n) for n in (15, 20, 27))
    told = ("08:00", "기말고사 안내", f"일시: {first.month}월 {first.day}일 15:00\n장소: 공7-223")
    (exam,) = board(web, told)["exams"]
    path = f"/api/exams/{exam['id']}"
    assert exam["date"] == first.isoformat() and exam["offer"] is None
    assert web.patch(path, json={"date": mine.isoformat()}).json()["exam"]["offer"] is None      # 그 공지는 이미 아는 것이다
    (exam,) = board(web, told, ("09:00", "기말고사 일정 변경", f"일시: {last.month}월 {last.day}일 16:00"))["exams"]
    assert exam["date"] == mine.isoformat() and exam["offer"]["text"].startswith(f"공지에는 {last.month}월 {last.day}일(")
    assert web.patch(path, json={"offer": "maybe"}).status_code == 422
    taken = web.patch(path, json={"offer": "take"}).json()["exam"]
    assert (taken["date"], taken["time"], taken["offer"]) == (last.isoformat(), "16:00", None)
    again = web.patch(path, json={"offer": "take"})
    assert again.status_code == 409 and "새로 고쳐" in again.json()["detail"]


# ---------------------------------------------------------------- 예전 DB

def test_an_old_database_opens_with_its_exams(db):
    """2026-12-31 전의 표 — 새 칸과 표 없이도 열리고 시험이 그대로 있다."""
    sync(db, FIRST)
    for col in ("own", "offer"):
        db.execute(f"ALTER TABLE exams DROP COLUMN {col}")
    db.execute("DROP TABLE notice_posts")
    db.commit()
    store._initialized.clear()                                    # 새 버전이 처음 여는 것처럼
    with store.connect() as con:
        assert only(con)["date"] == "2026-10-22"
        _, sent = sync(con, FIRST, POSTPONED)
        assert only(con)["date"] == "2026-10-29" and len(sent) == 1
