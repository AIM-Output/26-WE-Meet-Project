"""공지에서 시험 찾기 (F5-R01·R02) — **2026-09-30 실측 공지**와 함정들.

아래 세 개는 실제로 수집된 공지의 본문이다(F6_Eclass_agent/data). 규칙을 고칠 때 이 세 개가 계속
맞는지 먼저 본다 — 시험 날짜를 틀리는 것이 이 기능의 가장 큰 실패다.
"""
import json
import os
import time
from datetime import date

import pytest

from exams import config as C
from exams import notices

from conftest import make_eclass  # noqa: E402

# ── 실측 ① 소프트웨어공학론 중간고사 (2026-09-29 작성) ──
#    날짜가 시험말이 없는 '1. 일정:' 줄에 있고, 범위 줄에도 날짜가 있다.
SE_MIDTERM = """1. 일정: 10월 22일 목요일 오후 3시부터 4시까지
2. 위치: 박물관 시청각실 (위치는 개인적으로 미리 파악해두세요!)
3. 준비물: A4용지 한페이지 컨닝페이퍼 (양면 가능, 출력 가능), 그 외 전자제품 등은 모두 불가
4. 시험 범위: 10월 15일 까지 강의한 내용 전반
5. 문제 유형: 객관식, 주관식, 서술형 등 다양함"""

# ── 실측 ② 산학협력프로젝트 발표 일정 (2026-09-22 작성) ──
#    '발표 일정이 없습니다' 라는 부정문이 먼저 나온다.
CAPSTONE_PRESENT = """[산학협력프로젝트]
9월 23일, 9월 30일은 팀별 활동을 진행하시면 되고 따로 발표 일정이 없습니다.
다음 발표는
10월 7일 예정이며 기획서 발표이후 진행된 사항에 대해서 발표
하시면 되고
발표 주제가 바뀐 팀의 경우 내용에 대해서도 전반적으로 소개해주시면 됩니다.
발표는 5분 내외로 준비하시면 됩니다.
추석 잘 보내시길 바랍니다."""

# ── 실측 ③ 산학협력프로젝트 향후 일정 (2026-09-09 작성) ──
#    한 글에 발표가 둘, 제출 마감('9/15일까지')도 섞여 있다.
CAPSTONE_SCHEDULE = """안녕하세요.
캡스톤디자인 TA 나유경입니다.
사업단 연계 여부 제출 및 향후 일정 안내드립니다.
1. 사업단 연계 여부 제출 안내 (팀장 필수)
각
팀장
님들께서는 아래 예시 양식에 맞춰
9/15일까지
[팀명/사업단 연계 여부]를 조교에게 쪽지로 제출해 주시기 바랍니다.
2. 발표 진행 시간 안내
- 기획서 발표: 4분 이내
- 중간진도 점검 발표: 5분 이내
- 중간/기말 발표: 8분 이내
3. 주차별 수업 일정 안내 (10월 첫째주까지)
- 09월 16일: 기획서 발표 (발표 4분 이내)
- 09월 23일: 팀별 활동 (수업 없음)
- 09월 30일: 팀별 활동 (수업 없음)
- 10월 07일: 중간진도 점검 발표 (발표 5분 이내)"""

# ── 실측 ④ 산학협력프로젝트 향후 발표 일정 (2026-10-28 작성) ──
#    중간·기말이 없는 과목인데 '기말고사 기간 중인 12월 16일에 발표'를 기말고사로 읽었고(사용자가 직접 지웠다),
#    '12월 23일 발표는 … 고려하지 않고 있으며' 도 발표로 읽었다. 제출 줄(12월 2일)은 예전부터 건너뛴다.
CAPSTONE_FINAL = """오늘 중간발표 모두 수고 하셨습니다.
수업 마무리때 최종 발표 일정에 대해서 말씀드렸는데 잘못된 안내가 있어 정정드립니다 혼선을 드려 미안해요
- 진도 점검 : 11월 18일 , 현장 발표 (11팀 부터 역순으로 발표)
- 진도 보고서 제출 : 12월 2일, 이전 진도점검 이후 진행 사항 보고서로 제출 (자유양식) 현장 발표 없음.
- 최종 발표 : 12월 16일, 현장 발표, 식사제공
*12월 23일 발표는 학기 종료 이후라서 고려하지 않고 있으며,
기말고사 기간 중인 12월 16일에 발표를 예정하고 있으니 양해 바랍니다."""

# ── 실측 ⑤ 운영체제 '중간고사 시험지 확인' (2026-11-04 작성) · ⑥ '중간고사 성적 안내' (2026-10-19 작성, 줄임) ──
#    시험이 끝난 뒤의 공지다. ⑤ 는 열람 일시(11/5)를 중간고사 날짜로, ⑥ 은 '월요일'을 그날 시험으로 읽었다.
OS_PAPER_CHECK = """안녕하세요 학생여러분!
시간이 쪼까 늦었지만,
중간고사 시험지 확인을 안내드리고자 합니다
-일시: 11월 5일 목요일 14:00 - 16:00  (내일입니다)
과목 구분없이 오시면 되고,
혹여 사람이 많이 몰릴 경우 추후 다른 일정을 다시 잡아보도록 하겠습니다"""
OS_GRADES = """안녕하세요 학생 여러분!
중간고사 치르시느라 대단히 고생많으셨습니다
아마 월요일이다보니 시험 초반부 이실텐데, 다들 남은 수업도 뽜이팅 이십니다!
1. 수업시간에 안내해드린 바와 같이, 이번주 수요일 수업이 있습니다(진도 나갑니다)!
그리고 아래는 여러분 시험 점수에 대한 통계입니다."""


def found(title, body, posted="2026-09-29"):
    return notices.exams_in(title, body, date.fromisoformat(posted))


# ---------------------------------------------------------------- 실측

def test_real_midterm_notice():
    exams, hints = found("중간고사 장소 및 준비물 공지", SE_MIDTERM)
    assert len(exams) == 1
    e = exams[0]
    assert e["type"] == "midterm"
    assert e["date"] == "2026-10-22"                 # 실제로 목요일이다 (공지의 '목요일'과 맞는다)
    assert date.fromisoformat(e["date"]).weekday() == 3
    assert (e["time"], e["endTime"]) == ("15:00", "16:00")    # '오후 3시부터 4시까지'
    assert e["place"] == "박물관 시청각실"            # 괄호 안 잔소리는 떼어 낸다
    assert e["scopeNote"] == "10월 15일 까지 강의한 내용 전반"
    assert e["confidence"] >= 0.9 and e["status"] == "confirmed"
    assert "10월 22일" in e["quote"]
    assert not hints


def test_scope_line_date_is_not_the_exam_date():
    """'시험 범위: 10월 15일 까지' 의 날짜를 시험일로 쓰면 안 된다."""
    exams, _ = found("중간고사 공지", "1. 일정: 10월 22일 시험\n4. 시험 범위: 10월 15일 까지 강의한 내용")
    assert [e["date"] for e in exams] == ["2026-10-22"]


def test_real_presentation_notice_skips_negation():
    exams, _ = found("[산학협력프로젝트] 발표 일정 안내", CAPSTONE_PRESENT, posted="2026-09-22")
    assert [e["date"] for e in exams] == ["2026-10-07"]        # 9/23·9/30 은 '발표 일정이 없습니다'
    assert exams[0]["type"] == "presentation"
    assert exams[0]["title"] == "기획서 발표"


def test_real_schedule_notice_finds_two_presentations():
    exams, _ = found("사업단 연계 여부 제출 및 향후 일정 안내", CAPSTONE_SCHEDULE, posted="2026-09-09")
    assert [e["date"] for e in exams] == ["2026-09-16", "2026-10-07"]
    assert {e["type"] for e in exams} == {"presentation"}
    assert [e["title"] for e in exams] == ["기획서 발표", "중간진도 점검 발표"]
    # 제목에 시험말이 없어 유형을 본문에서 알았다 → 신뢰도를 깎고 '확인 필요'로 보낸다 (F5-R02)
    assert all(e["status"] == "review" for e in exams)


def test_submission_deadline_is_not_an_exam():
    """'9/15일까지 제출' 은 과제 마감(F6)이다 — 시험으로 만들지 않는다."""
    exams, _ = found("사업단 연계 여부 제출 및 향후 일정 안내", CAPSTONE_SCHEDULE, posted="2026-09-09")
    assert "2026-09-15" not in [e["date"] for e in exams]


# ---------------------------------------------------------------- 시험이 없는 과목 · 시험 뒤의 공지 (2026-11-28 실측)

NO_EXAMS = frozenset({"midterm", "final"})


def test_real_capstone_notice_in_a_course_without_exams():
    """중간·기말이 없다고 해 둔 과목 — 공지가 '기말고사'를 말해도 그 날짜는 발표다."""
    exams, hints = notices.exams_in("향후 발표 일정 공지", CAPSTONE_FINAL, date(2026, 10, 28), NO_EXAMS)
    assert [(e["date"], e["type"], e["title"]) for e in exams] == [
        ("2026-10-28", "presentation", "중간 발표"),          # '오늘 중간발표 …' (상대 표현 — 확인 필요)
        ("2026-11-18", "presentation", "발표"),
        ("2026-12-16", "presentation", "최종 발표")]
    assert [e["saidType"] for e in exams] == ["", "", ""]     # 12/16 은 '최종 발표' 줄이 있다 — 원래 발표라고 한 날짜
    assert "2026-12-02" not in [e["date"] for e in exams]     # 보고서 제출 — 과제 마감이다
    assert not hints


def test_same_notice_in_a_course_with_a_final():
    """기말고사를 보는 과목이면 예전대로 읽는다 — 바뀐 것은 '고려하지 않고 있으며'(12/23)뿐이다."""
    exams, _ = notices.exams_in("향후 발표 일정 공지", CAPSTONE_FINAL, date(2026, 10, 28))
    got = [(e["date"], e["type"]) for e in exams]
    assert ("2026-12-16", "final") in got and ("2026-12-16", "presentation") in got
    assert "2026-12-23" not in [d for d, _ in got]


def test_far_negation_does_not_swallow_ordinary_lines():
    """부정의 거리를 늘리지 않고 동사를 좁혔다 — '지각하지 않도록' 같은 줄은 그대로 읽는다."""
    exams, _ = found("중간고사 공지", "중간고사는 10월 22일이며 지각하지 않도록 해 주세요")
    assert [e["date"] for e in exams] == ["2026-10-22"]


def test_turned_off_exam_dates_are_all_presentations():
    body = "기말고사는 텀프로젝트 발표로 대체합니다.\n일시: 12월 10일, 12월 17일 수업시간 (팀별 10분)\n장소: 공7-219"
    exams, hints = notices.exams_in("기말고사 안내", body, date(2026, 11, 28), frozenset({"final"}))
    assert [(e["date"], e["type"], e["title"], e["saidType"]) for e in exams] == [
        ("2026-12-10", "presentation", "기말 발표", "final"), ("2026-12-17", "presentation", "기말 발표", "final")]
    assert all(e["place"] == "공7-219" and e["status"] == "confirmed" for e in exams) and not hints
    # 기말고사를 보는 과목이면 예전대로 — 하나만 남기고 확인을 받는다
    exams, hints = notices.exams_in("기말고사 안내", body, date(2026, 11, 28))
    assert [e["type"] for e in exams] == ["final"] and exams[0]["saidType"] == "" and hints


def test_presentation_name_on_the_line_wins_over_the_generic_one():
    exams, _ = notices.exams_in("중간고사 대체 안내", "중간고사 대신 10월 21일에 제안서 발표를 합니다",
                                date(2026, 10, 10), frozenset({"midterm"}))
    assert [(e["type"], e["title"], e["saidType"]) for e in exams] == [("presentation", "제안서 발표", "midterm")]


def test_quiz_and_plain_exam_words_stay_as_they_are():
    """꺼 둔 시험만 발표로 읽는다 — 퀴즈·'시험'이라고만 한 것(실기 시험 등)은 그대로다."""
    exams, _ = notices.exams_in("평가 안내", "11월 12일 퀴즈 봅니다\n실기 시험은 12월 3일입니다", date(2026, 11, 1), NO_EXAMS)
    assert sorted((e["type"], e["date"], e["saidType"]) for e in exams) == [
        ("etc", "2026-12-03", ""), ("quiz", "2026-11-12", "")]


def test_real_notices_after_the_exam_are_not_exams():
    """실측 — '중간고사 시험지 확인'의 열람 일시(11/5)를 중간고사로, '성적 안내'의 '월요일'을 그날 시험으로 읽었다."""
    assert found("중간고사 시험지 확인", OS_PAPER_CHECK, posted="2026-11-04") == ([], [])
    assert found("중간고사 성적 안내", OS_GRADES, posted="2026-10-19") == ([], [])
    assert found("10/28일 중간발표 팀별 점수 공지", "중간 발표 팀 별 점수 공유합니다.", posted="2026-11-19") == ([], [])
    assert found("중간고사 이의신청 요령", "방문 가능 시간: 10시~18시.", posted="2026-10-28") == ([], [])


def test_notice_after_the_exam_still_reads_a_line_that_names_an_exam():
    exams, _ = found("중간고사 성적 및 기말고사 안내",
                     "중간고사 성적은 과제란에서 확인하세요.\n기말고사는 12월 15일 오후 3시에 봅니다.", posted="2026-11-10")
    assert [(e["type"], e["date"], e["time"]) for e in exams] == [("final", "2026-12-15", "15:00")]


# ---------------------------------------------------------------- 유형 · 시각 · 범위

@pytest.mark.parametrize("text,kind", [
    ("중간고사 안내", "midterm"),
    ("중간시험 일정", "midterm"),
    ("기말고사 공지", "final"),
    ("2주차 퀴즈 안내", "quiz"),
    ("쪽지시험 봅니다", "quiz"),
    ("발표 순서", "presentation"),
    ("시험 안내", "etc"),
    ("강의실 변경 안내", None),
])
def test_classify(text, kind):
    assert notices.classify(text) == kind


@pytest.mark.parametrize("line,expected", [
    ("일시: 오후 3시부터 4시까지", ("15:00", "16:00")),
    ("일시: 오전 10시 30분", ("10:30", "")),
    ("일시: 14:00 ~ 15:50", ("14:00", "15:50")),
    ("일시: 3시", ("15:00", "")),                    # 대학 공지의 '3시'는 오후다
    ("일시: 9시", ("09:00", "")),                    # 8시 이상은 그대로 (아침 수업)
    ("일시: 오후 12시", ("12:00", "")),
    ("일시: 오전 12시", ("00:00", "")),
    ("일시: 10월 22일 목요일", ("", "")),
])
def test_times_in(line, expected):
    assert notices.times_in(line) == expected


@pytest.mark.parametrize("line,expected", [
    ("2. 위치: 박물관 시청각실 (미리 파악해두세요)", "박물관 시청각실"),
    ("장소: 공7-223", "공7-223"),
    ("장소는 인문대 2호관 101호입니다", "인문대 2호관 101호"),
    ("중간고사 장소 및 준비물 공지", ""),             # 이름표 뒤에 ':' 나 '은/는' 이 없으면 값이 아니다
    ("시험은 공7-223 에서 봅니다", "공7-223"),
])
def test_place_in(line, expected):
    assert notices.place_in(line) == expected


def test_scope_weeks_expand():
    exams, _ = found("중간고사 안내", "일시: 10월 22일\n범위: 3~7주차 강의자료 전체")
    assert exams[0]["scopeWeeks"] == [3, 4, 5, 6, 7]
    assert "3~7주차" in exams[0]["scopeNote"]


def test_no_time_is_saved_without_time():
    """날짜만 있고 시각이 없으면 시각 없이 저장한다 (F5 8절)."""
    exams, _ = found("기말고사 안내", "기말고사는 12월 18일에 봅니다")
    assert exams[0]["date"] == "2026-12-18"
    assert exams[0]["time"] == ""
    assert exams[0]["confidence"] < 1.0              # 시각이 없으면 신뢰도를 깎는다


def test_relative_date_lowers_confidence():
    exams, _ = found("퀴즈 공지", "다음 주 화요일 퀴즈 봅니다", posted="2026-10-13")
    assert exams[0]["date"] == "2026-10-20"          # 작성일(화)의 다음 주 화요일
    assert exams[0]["status"] == "review"


def test_two_dates_for_midterm_picks_one_and_warns():
    """중간고사는 과목마다 하나다 — 후보가 여럿이면 하나만 남기고 확인을 받는다."""
    exams, hints = found("중간고사 공지", "중간고사 10월 22일\n예비일 중간고사 10월 29일")
    assert len(exams) == 1
    assert exams[0]["status"] == "review"
    assert hints and "후보가 여럿" in hints[0]


def test_exam_word_without_date_becomes_hint():
    """시험을 말하는데 날짜가 없으면 조용히 버리지 않고 '확인 필요'로 남긴다."""
    exams, hints = found("중간고사 준비물 안내", "컨닝페이퍼 1장만 가져오세요.")
    assert exams == []
    assert hints and "날짜를 찾지 못했습니다" in hints[0]


def test_far_dates_are_dropped():
    exams, _ = found("중간고사 공지", "작년 중간고사는 3월 2일이었습니다\n올해는 10월 22일입니다")
    assert [e["date"] for e in exams] == ["2026-10-22"]


# ---------------------------------------------------------------- 전체 읽기

def test_load_reads_manifest(db):
    make_eclass([
        ("74261", "2026-09-29 17:12", "중간고사 장소 및 준비물 공지", SE_MIDTERM),
        ("74245", "2026-09-6 21:30", "강의실 변경 안내", "공7-123 으로 바뀌었습니다"),
    ])
    out = notices.load(today=date(2026, 9, 30))
    assert out["available"] and out["posts"] == 1    # 시험말이 없는 글은 읽지도 않는다
    assert "74245" not in out["byCourse"]
    e = out["byCourse"]["74261"]["exams"][0]
    assert e["date"] == "2026-10-22" and e["courseId"] == "74261"
    assert e["evidence"][0]["url"].startswith("https://sel.jnu.ac.kr/")
    assert e["postedAt"] == "2026-09-29"


def test_load_handles_single_digit_dates(db):
    """manifest 의 작성일은 '2026-09-6' 처럼 **0 이 빠진 날짜**로 온다."""
    make_eclass([("74261", "2026-09-6 21:30", "퀴즈 공지", "9월 9일 퀴즈 봅니다")])
    out = notices.load(today=date(2026, 9, 30))
    assert out["byCourse"]["74261"]["exams"][0]["postedAt"] == "2026-09-06"


def test_load_reads_with_course_settings(db):
    """같은 공지라도 과목 설정이 다르면 다시 읽는다 — 꺼 둔 시험은 발표로."""
    make_eclass([("74261", "2026-11-27 10:00", "기말고사 안내", "기말고사 일정: 12월 15일 화요일 오후 3시")])
    today = date(2026, 11, 28)
    assert notices.load(today=today)["byCourse"]["74261"]["exams"][0]["type"] == "final"
    e = notices.load(today=today, no_exam={"74261": {"final"}})["byCourse"]["74261"]["exams"][0]
    assert (e["type"], e["saidType"], e["title"]) == ("presentation", "final", "기말 발표")
    assert notices.load(today=today, no_exam={"74245": {"final"}})["byCourse"]["74261"]["exams"][0]["type"] == "final"


def test_load_without_manifest(db):
    from exams import config as C
    C.ECLASS_MANIFEST.unlink()
    notices._cache.update(key=None, value=None)
    out = notices.load(today=date(2026, 9, 30))
    assert out["available"] is False and out["byCourse"] == {}


# ---------------------------------------------------------------- 배포 전 점검에서 틀리게 읽던 것 (2026-12-31)
#   공지는 과목마다 교수·조교가 저마다의 모양으로 적는다 — 아래 표는 흔한 모양을 모은 것이다.

@pytest.mark.parametrize("line,expected", [
    ("일시: 12월 17일(목) 오후 3:00 ~ 4:15", ("15:00", "16:15")),          # 03:00 으로 읽었다
    ("일시: 12월 17일(목) 오후 2:30", ("14:30", "")),
    ("일시: 12월 17일(목) 저녁 7:00", ("19:00", "")),
    ("일시: 12월 17일(목) 6:00 PM", ("18:00", "")),
    ("일시: 12월 17일(목) PM 6:00", ("18:00", "")),
    ("일시: 12월 17일(목) 7:30 PM - 9:00 PM", ("19:30", "21:00")),
    ("일시: 12월 17일(목) 3:00 ~ 4:15", ("15:00", "16:15")),               # 말이 없는 1~6시대는 오후다 ('3시' 와 같다)
    ("일시: 12월 17일(목) 03:00 ~ 04:15", ("15:00", "16:15")),
    ("일시: 12월 17일(목) 오전 9:00 ~ 1:00", ("09:00", "13:00")),
    ("일시: 12월 17일(목) 오전 11시부터 1시까지", ("11:00", "13:00")),
    ("일시: 12월 17일(목) 낮 12:00 ~ 1:15", ("12:00", "13:15")),
    ("일시: 12월 17일(목) 오후 2시 반", ("14:30", "")),
    ("일시: 12월 17일(목) 10~12시", ("10:00", "12:00")),
    ("일시: 12월 17일(목) 오후 3~4시", ("15:00", "16:00")),
    ("시험은 수업시간 (1시간 15분) 동안 봅니다", ("", "")),                 # 걸리는 시간이지 시각이 아니다
    ("15:00 시작 (10:00 까지 짐 정리)", ("15:00", "")),                    # 끝 시각이 아니다
    # 그대로여야 하는 것
    ("일시: 12월 17일(목) 13:30", ("13:30", "")),
    ("일시: 12월 17일(목) 09:00", ("09:00", "")),
    ("일시: 12월 17일(목) 07:30", ("07:30", "")),
    ("일시: 12월 17일(목) 18:00 ~ 19:30", ("18:00", "19:30")),
    ("응시: 12월 17일(목) 00:00 ~ 23:59", ("00:00", "23:59")),
])
def test_times_as_professors_write_them(line, expected):
    assert notices.times_in(line) == expected


@pytest.mark.parametrize("text", [
    "일시: 2026. 12. 17. 목요일 10:00",                      # '목요일'만 보고 다음 목요일(12/3)을 잡았다
    "일시: 2026.12.17(목) 10:00",
    "일시: 2026-12-17 목요일 10:00",
    "일시: 2026/12/17 목요일 10:00",
    "일시: 2026년 12월 17일(목) 10:00",
    "일시: 26.12.17(목) 10:00",
    "일시: 12. 17. 목요일 10:00",
    "일시: 12.17.(목) 10:00",
    "일시: 12-17 목요일 10:00",
    "일시:12/17(목) 10:00",
    "일시: 12. 17. 10:00",
    "일시: 17일(목) 10:00",
    "기말고사 12.17 10:00",
    "기말고사(12.17) 10:00 시작",
])
def test_dates_as_professors_write_them(text):
    exams, _ = found("기말고사 안내", text, posted="2026-12-01")
    assert [(e["type"], e["date"], e["time"]) for e in exams] == [("final", "2026-12-17", "10:00")]


def test_dotted_date_in_a_title_and_before_the_verb():
    for title, body in (("기말고사(12.17) 안내", "공7-223 에서 봅니다."), ("기말고사 안내", "기말고사는 12.17에 봅니다")):
        exams, _ = found(title, body, posted="2026-12-01")
        assert [(e["type"], e["date"]) for e in exams] == [("final", "2026-12-17")], title


@pytest.mark.parametrize("line", [
    "교재 5.1절부터 8.4절까지 공부하세요", "교재 5.1 ~ 8.4", "Chapter 9.1 ~ 11.3", "3.2절 위주로 출제",
    "중간고사 평균 5.3 / 표준편차 2.1", "학점은 4.5 만점입니다", "5.1 일반화", "3.2 수학적 귀납법", "2/3 이상 출석한 학생만",
])
def test_section_numbers_and_scores_are_not_dates(line):
    """'교재 5.1절부터' 를 5월 1일 시험으로 읽었다 — 학기가 바뀌면 그 날짜가 범위 안에 든다."""
    assert notices.dates_in(line, date(2026, 4, 20)) == ([], False)
    assert found("기말고사 안내", "기말고사 출제: " + line, posted="2026-04-20")[0] == []


def test_a_past_year_in_the_date_is_not_moved_to_this_year():
    assert found("기말고사 기출", "기말고사 2025. 12. 16. 화요일 문제입니다", posted="2026-12-01")[0] == []


def test_weekday_words():
    monday = date(2026, 12, 7)
    assert notices.dates_in("다다음 주 수요일", monday) == ([date(2026, 12, 23)], True)
    assert notices.dates_in("매주 목요일", monday) == ([], False)
    assert notices.dates_in("31일(화)", monday) == ([], False)            # 맞는 날이 없으면 옆의 요일로 대신 잡지 않는다
    exams, _ = found("퀴즈 안내", "퀴즈는 목요일 15:00 공7-223", posted="2026-12-07")
    assert exams[0]["status"] == "review"                                  # 요일만으로는 어느 주인지 모른다


FINAL = "\n기말고사는 12월 17일(목) 10:00 공7-223 에서 봅니다."


@pytest.mark.parametrize("line", [
    "기말고사 전 마지막 수업은 12월 10일(목)입니다.",
    "마지막 수업은 12월 10일이며 기말고사 준비 자료를 나눠 드립니다.",
    "12월 8일은 휴강입니다.",
    "기말고사 대비 보강 일시: 12월 8일(화) 18:00",
    "기말고사 문제풀이: 12월 10일(목)",
    "질의응답: 12월 11일(금) 15:00",
    "기말고사 질의응답 일정: 12월 11일(금) 15:00",
    "기말고사 이후 성적 확인: 12월 22일",
    "12월 15일(화)은 수업 없음",
])
def test_other_days_near_the_exam_are_not_the_exam(line):
    """시험을 스쳐 말한 줄의 날짜 — 그 줄만 있으면 시험이 아니고, 시험 줄이 같이 있으면 그 날짜만 남는다."""
    assert found("기말고사 관련 안내", line, posted="2026-12-01")[0] == []
    exams, hints = found("기말고사 관련 안내", line + FINAL, posted="2026-12-01")
    assert [(e["type"], e["date"], e["time"]) for e in exams] == [("final", "2026-12-17", "10:00")] and not hints


def test_each_date_belongs_to_the_word_next_to_it():
    exams, _ = found("시험 일정", "중간고사 10/22(목) 15:00, 기말고사 12/17(목) 10:00", posted="2026-09-29")
    assert [(e["type"], e["date"], e["time"]) for e in exams] == [
        ("midterm", "2026-10-22", "15:00"), ("final", "2026-12-17", "10:00")]
    exams, _ = found("학기말 안내", "12월 10일 마지막 수업, 12월 17일 기말고사, 12월 22일 종강", posted="2026-12-01")
    assert [(e["type"], e["date"]) for e in exams] == [("final", "2026-12-17")]
    exams, _ = found("안내", "10월 22일(목) 중간고사 후 정상 수업합니다", posted="2026-10-13")
    assert [(e["type"], e["date"]) for e in exams] == [("midterm", "2026-10-22")]


@pytest.mark.parametrize("body", [
    "중간고사 날짜를 10월 22일 → 10월 29일로 변경합니다.",
    "중간고사: 10월 22일에서 10월 29일로 연기되었습니다.",
    "10월 22일 예정이었던 중간고사를 10월 29일(목)에 봅니다.",
    "중간고사가 10월 29일(기존 10월 22일)로 바뀌었습니다.",
    "변경 전: 10월 22일(목) 15:00\n변경 후: 10월 29일(목) 15:00",
    "중간고사는 일주일 미뤄 10월 29일(목)에 봅니다.",
])
def test_changed_date_keeps_only_the_new_one(body):
    exams, hints = found("중간고사 일정 변경 안내", body, posted="2026-10-13")
    assert [(e["type"], e["date"], e["moved"]) for e in exams] == [("midterm", "2026-10-29", True)] and not hints


def test_extra_exam_is_not_the_final():
    """추가시험·재시험은 일부 학생만 본다 — 기말고사를 그 날로 옮기지 않고 따로, 확인을 받아 넣는다."""
    exams, _ = found("기말고사 추가시험(재시험) 안내", "일시: 12월 22일(화) 10:00\n장소: 공7-223", posted="2026-12-18")
    assert [(e["type"], e["title"], e["date"], e["status"]) for e in exams] == [("etc", "추가시험", "2026-12-22", "review")]
    # '재시험은 없습니다' 가 붙은 줄은 본시험 줄이다
    exams, _ = found("기말고사 안내", "기말고사는 12월 17일(목) 10:00 이며 재시험은 없습니다", posted="2026-12-01")
    assert [(e["type"], e["date"]) for e in exams] == [("final", "2026-12-17")]


@pytest.mark.parametrize("title,body,kinds", [
    ("기말고사 안내", "기말고사는 과제로 대체합니다.\n12월 18일(금) 23:59까지 올려 주세요.", {"final"}),
    ("기말고사 대체 과제 안내", "제출 기한: 12월 18일(금)", {"final"}),
    ("기말고사 안내", "이번 학기는 과제로 기말고사를 대체합니다. 기한은 12월 18일입니다.", {"final"}),
    ("기말고사 안내", "시험은 보지 않습니다. 대신 12월 18일까지 보고서를 내세요.", {"final"}),
    ("중간고사 취소 안내", "중간고사는 보지 않습니다. 과제로 대체합니다.", {"midterm"}),
    ("중간고사 일정이 취소되었습니다", "", {"midterm"}),
    ("평가 안내", "중간고사는 없습니다.", {"midterm"}),
])
def test_a_cancelled_or_replaced_exam_has_no_date(title, body, kinds):
    exams, hints = found(title, body, posted="2026-12-01")
    assert exams == [] and hints == []                      # 과제 마감일(12/18)을 시험일로 읽지 않는다
    assert set(notices.off_in(title, body)) == kinds


@pytest.mark.parametrize("title,body", [
    ("기말고사 안내", "기말고사는 텀프로젝트 발표로 대체합니다.\n일시: 12월 10일"),              # 발표는 그 날짜에 한다
    ("기말고사 안내", "기말고사: 12월 17일(목) 10:00. 결석한 학생은 과제로 대체합니다."),
    ("기말고사 안내", "기말고사는 12월 17일이며, 퀴즈는 과제로 대체합니다."),
    ("기말고사 안내", "기말고사를 보지 않는 학생은 F 처리됩니다. 12월 17일(목) 10:00"),
    ("기말고사 안내", "기말고사 일정은 아직 정해지지 않았습니다."),
])
def test_what_is_not_a_cancelled_exam(title, body):
    assert notices.off_in(title, body) == {}


WHEN = "일시: 12월 17일(목) 15:00 ~ 16:15\n장소: 공7-223\n"


@pytest.mark.parametrize("line", [
    "부득이하게 시험에 응시하지 못하는 경우 과제로 대체합니다.",                       # 일부 학생
    "코로나 확진자는 시험을 과제로 대체할 수 있습니다.",
    "교환학생은 기말고사를 보고서로 대체합니다.",
    "취업자는 기말고사를 레포트로 대체합니다.",
    "졸업예정자는 기말고사를 보고서로 대체할 수 있습니다.",
    "시험을 치르지 않고 과제만 내는 경우 F 입니다.",
    "기말고사 결시자는 추가 시험이 없습니다.",                                        # 다른 시험
    "추가 시험은 없습니다.",
    "온라인 시험은 없습니다.",
    "기말고사는 취소되지 않습니다.",                                                  # 아니라는 말
    "기말고사는 과제로 대체할 수 없습니다.",
    "시험 취소 시 문자로 알려드립니다.",
    "이번 주에는 시험을 보지 않습니다.",                                              # 그날만
])
def test_the_exam_stays_when_only_some_students_or_days_are_excused(line):
    """이런 말 한 줄 때문에 확정된 시험이 '시험이 없다는 공지가 있습니다' 로 바뀌면 안 된다 (2026-12-31 재검토)."""
    exams, _ = found("기말고사 안내", WHEN + line, posted="2026-12-01")
    assert [(e["type"], e["date"], e["time"]) for e in exams if e["type"] == "final"] == [("final", "2026-12-17", "15:00")]
    assert notices.off_in("기말고사 안내", WHEN + line) == {}


@pytest.mark.parametrize("body", [
    "정규 수업시간에는 시험을 보지 않고, 12월 17일(목) 19:00에 봅니다.",
    "12월 10일(목)에는 시험을 보지 않습니다.\n변경 일시: 12월 17일(목) 15:00",
    "기말고사는 12월 10일(목)에 보지 않고 12월 17일(목)에 봅니다.",
    "기말고사는 과제 대신 12월 17일(목) 수업시간에 봅니다.",
    "레포트 대신 12월 17일(목)에 기말고사를 봅니다.",
])
def test_not_on_that_day_but_on_this_day(body):
    exams, _ = found("기말고사 안내", body, posted="2026-12-01")
    assert [(e["type"], e["date"]) for e in exams] == [("final", "2026-12-17")] and notices.off_in("기말고사 안내", body) == {}


@pytest.mark.parametrize("body", [
    "기말고사는 기말 프로젝트 보고서로 대신합니다.",
    "기말고사는 보지 않고 12월 17일까지 과제를 제출합니다.",
    "기말고사는 보지 않고 12월 17일에 발표를 합니다.",
    "본 수업은 기말고사를 치르지 않고 팀 프로젝트로 평가합니다.",
])
def test_the_whole_exam_is_gone(body):
    exams, _ = found("기말고사 안내", body, posted="2026-12-01")
    assert set(notices.off_in("기말고사 안내", body)) == {"final"} and [e for e in exams if e["type"] == "final"] == []


@pytest.mark.parametrize("body", [
    # 종강·보강·휴강과 한 줄에 적힌 시험일 — 그 일의 날짜로 보고 버렸다
    "12월 10일(목) 종강하고 12월 17일(목) 기말고사 봅니다.",
    "12월 10일(목)에 보강 후 17일에 기말고사를 봅니다.",
    "다음 주는 휴강이고 12월 17일(목) 기말고사입니다.",
    "12월 17일(목) 종강, 기말고사",
    "12월 17일(목) 수업 없음, 기말고사 실시",
    "종강은 12월 17일(목)이며 이날 기말고사를 봅니다.",
    "종강일: 12월 17일(목) (기말고사)",
    "기말고사는 종강일(12월 17일)에 봅니다.",
    "12월 17일(목)은 보강주간이며 이 날 수업시간에 기말고사를 봅니다.",
    "기말고사는 강의평가 기간인 12월 17일(목)에 봅니다.",
    "12월 17일(목) 기말고사 / 12월 21일(월) 성적 확인 및 이의신청",
    # 다시 알리거나 바꾼 공지
    "기말고사는 원래대로 12월 17일(목)에 봅니다.",
    "기존 공지대로 12월 17일(목) 기말고사를 실시합니다.",
    "12월 15일에 보기로 한 기말고사를 12월 17일에 봅니다.",
    "기말고사 날짜를 12월 15일이 아닌 17일(목)로 변경합니다.",
    # 기간과 날짜
    "기말고사는 12월 14일부터 18일 사이에 보며, 우리 과목은 12월 17일(목)입니다.",
    "기말고사 기간은 12월 14일(월)~18일(금)이고, 본 과목 시험은 17일(목)입니다.",
])
def test_the_exam_date_among_other_days(body):
    exams, hints = found("기말고사 안내", body, posted="2026-12-01")
    assert [(e["type"], e["date"]) for e in exams] == [("final", "2026-12-17")] and not hints


@pytest.mark.parametrize("title,ask", [
    ("기말고사 대비 안내", True), ("기말고사 준비 안내", True), ("기말고사 문제 유형 안내", True), ("기말고사 자료 및 일정", True),
    ("기말고사 안내", False),
])
def test_a_title_that_only_mentions_the_exam_with_a_date_line(title, ask):
    """'기말고사 대비 안내' 의 '일시: …' 는 대개 시험일이다 — 넣되 맞는지 묻는다."""
    exams, _ = found(title, WHEN, posted="2026-12-01")
    assert [(e["type"], e["date"], e["time"], e["status"]) for e in exams] == [
        ("final", "2026-12-17", "15:00", "review" if ask else "confirmed")]


@pytest.mark.parametrize("title", ["기말고사 대비 스터디 모임 안내", "기말고사 대비 튜터링 안내", "기말고사 대비 특강", "기말고사 전 질의응답 안내"])
def test_a_meeting_before_the_exam_is_not_the_exam(title):
    assert found(title, "일시: 12월 10일(목) 18:00\n장소: 도서관", posted="2026-12-01")[0] == []


@pytest.mark.parametrize("title,body,want", [
    ("발표 일정", "1조 11월 3일, 2조 11월 10일, 3조 11월 17일 발표합니다.", ["2026-11-03", "2026-11-10", "2026-11-17"]),
    ("퀴즈 공지", "9/24 1장, 10/8 2장, 11/5 3장 퀴즈를 봅니다.", ["2026-09-24", "2026-10-08", "2026-11-05"]),
    ("조별 발표 안내", "1~3조는 11월 3일, 4~6조는 11월 5일에 발표합니다.", ["2026-11-03", "2026-11-05"]),
])
def test_every_date_in_a_list_by_group_or_chapter(title, body, want):
    exams, _ = found(title, body, posted="2026-09-14")
    assert [e["date"] for e in exams] == want


def test_two_classes_with_two_days_are_asked_about():
    """분반마다 다른 날 — 어느 쪽인지 모르니 하나만 확정하지 않는다."""
    exams, hints = found("기말고사 안내", "1분반 12월 15일(화), 2분반 12월 17일(목) 기말고사", posted="2026-12-01")
    assert [(e["type"], e["status"]) for e in exams] == [("final", "review")] and hints


def test_a_deadline_in_the_same_line_does_not_hide_the_presentation():
    exams, _ = found("프로젝트 발표", "프로젝트 결과 발표는 12월 3일(목)이고 보고서는 12월 10일까지 제출합니다.", posted="2026-11-20")
    assert [(e["type"], e["date"]) for e in exams] == [("presentation", "2026-12-03")]
    assert found("발표 신청", "발표 신청은 12월 3일, 4일, 5일 중에 하세요", posted="2026-11-20")[0] == []


@pytest.mark.parametrize("body", ["12월 17일(목) 기말고사 시간을 16:30에서 15:00로 변경합니다.",
                                  "12월 17일(목) 기말고사 시작 시간이 16:30 → 15:00로 변경되었습니다."])
def test_a_changed_clock_keeps_the_new_one(body):
    exams, _ = found("기말고사 시간 변경", body, posted="2026-12-01")
    assert [(e["type"], e["date"], e["time"]) for e in exams] == [("final", "2026-12-17", "15:00")]


def test_a_plain_exam_word_is_the_exam_in_the_title():
    """'중간고사 안내 / 시험은 10월 22일' — '기타' 시험이 따로 생기고 중간고사는 임의 일정으로 남아 있었다."""
    exams, _ = found("중간고사 안내", "시험 일시: 10월 22일(목)\n시험 시간: 15:00 ~ 16:15\n장소: 공7-223", posted="2026-10-13")
    assert [(e["type"], e["date"], e["time"], e["endTime"], e["status"]) for e in exams] == [
        ("midterm", "2026-10-22", "15:00", "16:15", "confirmed")]


def test_quiz_open_for_days_is_one_quiz():
    exams, _ = found("4주차 퀴즈 안내", "응시 기간: 12월 10일(목) 00:00 ~ 12월 17일(목) 23:59", posted="2026-12-07")
    assert [(e["type"], e["date"], e["time"], e["endTime"]) for e in exams] == [("quiz", "2026-12-17", "23:59", "")]


@pytest.mark.parametrize("title,body,n", [
    ("Final exam information", "The final exam will be held on December 17 at 10:00.", 1),
    ("Midterm", "Please bring your student ID.", 1),
    ("Quiz 3", "Quiz 3 covers chapters 4-6.", 1),
    ("Midterm grades", "Midterm grades are posted.", 0),
    ("Homework 3 solutions", "Solutions to homework 3. No quiz this week.", 0),
    ("강의계획서 안내", "평가 비율: 중간고사 30%, 기말고사 30%, 과제 40%", 0),
    ("4주차 강의자료", "기말고사 준비에 활용하세요.", 0),
])
def test_which_notices_without_a_date_leave_a_note(title, body, n):
    exams, hints = found(title, body, posted="2026-12-01")
    assert exams == [] and len(hints) == n


M, P = "2026-10-13", "2026-12-01"


@pytest.mark.parametrize("title,body,posted,want", [
    # 한 줄에 몰아 적은 공지 — 범위·제출 이야기가 같은 줄에 있다고 시험일까지 버렸다
    ("공지", "기말고사는 12월 17일 목요일 10시 30분에 인문대 1호관 101호에서 실시합니다. 시험범위는 8주차부터입니다. "
           "과제 제출은 12월 20일까지입니다.", P, [("final", "2026-12-17", "10:30", "")]),
    ("기말고사 안내", "기말고사: 12/17(목) 10:00 ~ 11:15, 범위 8장~14장", P, [("final", "2026-12-17", "10:00", "11:15")]),
    ("공지", "10월 15일 수업한 내용까지가 중간고사 시험 범위입니다", M, []),
    # 날짜와 시각이 다른 줄
    ("기말고사 안내", "시험일자: 12/17(목)\n시험시간: 10:30~11:45\n시험장소: 공6-101", P, [("final", "2026-12-17", "10:30", "11:45")]),
    ("중간고사 공지", "*일시: 2026년 10월 19일 월요일\n09:20 - 10:40 (1h 20m)\n- 일시: 10월 21일 수요일 09:00 - 09:50 (1교시) 수업, 진행합니다!",
     M, [("midterm", "2026-10-19", "09:20", "10:40")]),      # 2026-10-14 실측 — 수업 시각(09:00)을 시험 시각으로 넣었다
    # 어느 날짜가 시험인가
    ("기말고사 안내", "기말고사 12월 17일(목) 10시, 12월 22일(화) 성적 공개", P, [("final", "2026-12-17", "10:00", "")]),
    ("기말고사 안내", "기말고사는 12월 15일이 아니라 12월 17일입니다.", P, [("final", "2026-12-17", "", "")]),
    ("기말고사 안내", "강의평가 기간: 12월 7일 ~ 12월 18일", P, []),
    ("공지", "12월 8일 휴강합니다 기말고사는 12월 17일(목) 10:00 입니다", P, [("final", "2026-12-17", "10:00", "")]),
    ("공지", "12월 17일(목) 보강기간 수업시간에 기말고사를 봅니다", P, [("final", "2026-12-17", "", "")]),
    ("공지", "중간고사로 인해 10월 22일 휴강합니다", M, []),
    ("기말고사 안내", "기말고사 문제는 12월 10일 수업에서 풀이합니다.", P, []),
    ("퀴즈 안내", "퀴즈2: 11/5(목) 수업 시작 후 10분", M, [("quiz", "2026-11-05", "", "")]),       # '2: 11' 은 시각이 아니다
    ("시험 안내", "1차 시험 10월 8일, 2차 시험 11월 12일", "2026-09-07", [("etc", "2026-10-08", "", ""), ("etc", "2026-11-12", "", "")]),
    ("발표 안내", "12/1 1~5조 발표, 12/3 6~10조 발표", P, [("presentation", "2026-12-01", "", ""), ("presentation", "2026-12-03", "", "")]),
])
def test_whole_notices(title, body, posted, want):
    exams, _ = found(title, body, posted=posted)
    assert [(e["type"], e["date"], e["time"], e["endTime"]) for e in exams] == want


def test_a_page_of_pasted_table_is_read_quickly(db):
    """표를 붙여 넣은 글은 빈칸·시험말이 수천 개씩 이어진다 — 날짜 식이 거기서 멈추면 앱 전체가 멈춘다."""
    make_eclass([("74245", "2026-12-01 09:00", "기말고사 안내",
                  "기말고사 12월 17일" + " " * 20000 + "x\n" + "중간고사 " * 1500 + "\n" + "12월 17일 " * 800 + "\n" + "오전 " * 3000)])
    t = time.perf_counter()
    assert notices.load(today=date(2026, 12, 2))["byCourse"]["74245"]["exams"]
    assert time.perf_counter() - t < 5


@pytest.mark.parametrize("cell", ["12월 17일(목) 종강 ", "기말고사 대비 ", "과제 제출하고 ", "시험을 보지 않고 ", "기말고사 ("])
def test_repeated_words_are_read_quickly(cell):
    """지운 말 자리에 남은 긴 빈칸에서 시각 식이 멈췄다 — 1,500자에 8초가 걸렸다 (2026-12-31)."""
    t = time.perf_counter()
    found("기말고사 안내", cell * 200 + "기말고사 12월 17일(목) 15:00", posted="2026-12-01")
    assert time.perf_counter() - t < 1


def test_load_reads_oldest_first_and_notices_an_edited_post(db):
    """manifest 는 최신 글이 먼저다 — 정정이 원래 공지를 이기려면 올라온 순서(작성 시각 → 글 번호)를 알아야 한다."""
    make_eclass([("74245", "2026-10-13 15:00", "중간고사 정정", "중간고사는 10월 29일로 변경합니다."),
                 ("74245", "2026-10-13 09:00", "중간고사 안내", "중간고사는 10월 22일입니다.")])
    first = notices.load(today=date(2026, 10, 14))
    assert [e["date"] for e in first["byCourse"]["74245"]["exams"]] == ["2026-10-22", "2026-10-29"]
    assert notices.load(today=date(2026, 10, 14)) is first                 # 그대로면 다시 읽지 않는다
    post = json.loads(C.ECLASS_MANIFEST.read_text(encoding="utf-8"))["posts"]["1000:1"]      # 폴더를 뒤지면 앞 테스트가 남긴 글이 잡힌다
    path = C.ECLASS_ROOT / post["path"].replace("\\", "/")                                   # (맥은 폴더 안의 순서가 이름순이 아니다)
    path.write_text(path.read_text(encoding="utf-8").replace("10월 22일", "10월 21일"), encoding="utf-8")
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    again = notices.load(today=date(2026, 10, 14))
    assert [e["date"] for e in again["byCourse"]["74245"]["exams"]] == ["2026-10-21", "2026-10-29"]
    assert again["stamp"] != first["stamp"]
    assert sum(again["read"][k] != first["read"][k] for k in again["read"]) == 1


# ---------------------------------------------------------------- 게시판 이름에 적은 공지 (F6-R74~R76, 2026-12-31) — 올라온 날은 그 무렵만 안다

def test_notices_in_the_names_of_boards(db):
    """실제 과목의 게시판 이름 그대로 — 시험 날짜는 하나뿐이고, 휴강 · 동영상 수업 · 성적은 시험이 아니다."""
    make_eclass([("74259", about, name, "") for about, name in (
        ("~2026-09-08", "강의실 변경 알림 (융대 301호로 변경됨)"), ("~2026-09-08", "1, 2 주차 수업은 동영상 수업으로 대체"),
        ("~2026-09-08", "15일 부터는 정상 대면 수업 진행함"), ("~2026-10-17", "중간고사 (10월 20일)"), ("~2026-11-05", "중간고사 성적"),
        ("~2026-11-05", "11월 5일 휴강 안내 (수업 없음)"), ("~2026-12-08", "12월 3일 휴강 (보강주 수업 진행)"),
        ("~2026-12-08", "12월 8일 수업은 동영상으로 진행합니다. 수업에 나오지 마세요."), ("~2026-12-20", "기말 성적 (100점으로 환산됨)"))])
    slot = notices.load(today=date(2026, 12, 22))["byCourse"]["74259"]
    assert [(e["type"], e["date"], e["postedAt"], e["about"]) for e in slot["exams"]] == [("midterm", "2026-10-20", "2026-10-17", True)]
    assert slot["hints"] == []


@pytest.mark.parametrize("name", ["내일 퀴즈", "다음 주 목요일 중간고사", "중간고사 22일(목)", "퀴즈 이번 주 금요일"])
def test_a_relative_day_is_not_guessed_without_the_posting_day(db, name):
    make_eclass([("74245", "~2026-10-12", name, "")])
    slot = notices.load(today=date(2026, 10, 13))["byCourse"]["74245"]
    assert slot["exams"] == [] and [h["about"] for h in slot["hints"]] == [True]
    make_eclass([("74245", "2026-10-12 09:00", name, "")])                     # 올라온 날을 알면 그대로 푼다
    assert len(notices.load(today=date(2026, 10, 13))["byCourse"]["74245"]["exams"]) == 1
