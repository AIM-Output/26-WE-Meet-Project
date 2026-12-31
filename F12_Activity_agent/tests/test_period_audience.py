"""신청 마감 · 대상 학년 — F11 과 같은 규칙으로 읽는다. 연말 공지가 '마감'으로 접히거나 지난 공지가 1년 뒤 마감으로 보이던 것 (2026-12-31)."""
from datetime import date

import pytest

from activity import extract, service

TODAY = date(2026, 12, 31)


@pytest.mark.parametrize("title, body, posted, end", [
    # 해를 넘기는 기간 — 연도가 없으면 게시일에 가까운 해
    ("[모집공고] 겨울방학 코딩 캠프 참가자 모집", "□ 신청기간 : 12. 21.(월) ~ 1. 8.(금)", "2026-12-21", "2027-01-08"),
    # 제목의 마감 — 포스터를 OCR 로 읽은 본문은 여는 날만 남는다
    ("[모집공고] 동계 프로그램 참가자 모집(~1.10.(일)까지)", "접수기간 12. 21.(월)", "2026-12-21", "2027-01-10"),
    ("[취업정보] [가나다회사] 신입사원 채용(~1/8(금))", "", "2026-12-28", "2027-01-08"),
    # 제목의 '(1.5.~1.9.)' 는 행사 기간이다
    ("[행사안내] 겨울 캠프(1. 25.~1. 29.) 참가자 모집", "신청기간: 2026. 12. 21. ~ 2027. 1. 8.", "2026-12-21", "2027-01-08"),
    # 계약이 끝나는 날은 신청 마감이 아니다
    ("[취업정보] 현장 관리 직원 모집", "- 근무조건: 1년 단위 계약(최대 준공시까지, 2027. 12. 21.까지)", "2026-12-10", None),
])
def test_deadline(title, body, posted, end):
    info = extract.extract(title, body, posted_at=posted, ocr="포스터" in body)
    assert ((info["period"] or {}).get("end") or "")[:10] == (end or "")


def test_open_and_expired_follow_the_deadline():
    row = {"title": "t", "posted_at": "2026-11-13", "first_seen": "2026-11-13T09:00:00"}
    old = extract.extract("[모집공고] 2차 참가자 모집(~11. 22.(일)까지)", "", posted_at="2026-11-13")
    assert service._status(old, row, TODAY)[0] == "expired"          # 지난 마감을 1년 뒤로 밀지 않는다
    new = extract.extract("[모집공고] 참가자 모집", "신청기간: 12. 21.(월) ~ 1. 15.(금)", posted_at="2026-12-21")
    assert service._status(new, {**row, "posted_at": "2026-12-21"}, TODAY)[::2] == ("open", 15)


def test_audience_note_knows_the_next_term():
    info = extract.extract("2027 서포터즈 모집", "모집대상: 2027학년도 1학기 기준 2~3학년 재학생", posted_at="2026-12-20")
    assert info["grades"] == [2, 3] and info["gradesAhead"]
    assert service._audience_note(info, {"grade": 1}) is None        # 새 학기에 2학년이 된다
    assert service._audience_note(info, {"grade": 4}) == "2·3학년 대상 — 내 4학년"
    now = extract.extract("서포터즈 모집", "모집대상: 본교 2~3학년 재학생", posted_at="2026-12-20")
    assert not now["gradesAhead"] and service._audience_note(now, {"grade": 1})
    # 제출 서류에 적힌 학년은 대상이 아니다
    assert extract.extract("동계 인턴 모집", "- 소속대학 1,2학년 성적증명서 원본 1부")["grades"] is None
