"""학년·학적·지역 — 신청 자격을 말하는 줄에서만 읽는다. 각주·서류·주소에서 읽은 말로 학생에게 '비해당'을 보이던 것 (2026-12-31).

놓치는 것이 잘못 알리는 것보다 나쁘다 — 애매하면 비해당이 아니라 확인 필요다."""
from datetime import date

import pytest

from scholarship import extract as X, match, regions

TODAY = date(2026, 12, 31)


def verdict(body, profile, title="[장학안내] 테스트 장학생 선발 안내", posted="2026-12-20", **mine):
    req = X.extract(title, body, default_year=2026, posted_at=posted)
    req["confidence"] = 0.8                                   # 조건을 덜 뽑아 생기는 '보류'와 섞이지 않게
    d = match.decide(req, {**profile, **mine}, {"postedAt": posted}, TODAY)
    return d["verdict"], {r["field"]: r for r in d["reasons"]}


@pytest.mark.parametrize("line", [
    "5) 성적 산출이 없는 경우 - 입학 후 바로 휴학(1학년 1학기 휴학)한 학부신입생의 경우",
    "- 소속대학 1,2학년 성적증명서 원본 1부",
    "1학년 | 2학년 | 3학년 | 4학년 이상 | 1인당 지급액",
    "라. SW교양은 1학년만 신청 불가",
    "Q: 1학년 학생은 지원이 불가능한가요?",
    "담당학급 : 300만원 2,3학년 12명 이내",
    "(2학년에 선발된 학생의 경우 2학년, 3학년만 수혜 가능)",
    "(전문대학에 한해 3학년 지원자가 없을 경우 2학년 1학기 등록예정자 추천가능)",
    "- 성적우수: 학년제한없음, 성적향상: 2~3학년",
    "대상: 재학생 (단, 4학년 2학기 재학생은 신청 불가)",
    "* 졸업예정자를 제외하고 정규 8학기(4학년 2학기) 학생도 잔여학점에 따라 파견 가능함",
])
def test_years_in_passing_are_not_a_limit(line):
    assert X.grades(line)[0] is None


@pytest.mark.parametrize("line, want", [
    ("전국 고등학교 1~2학년, 대학교 1~3학년 재학생", [1, 2, 3]),
    ("• 일반대 3학년 이상 또는 전문대 2학년 이상 재학생", [3, 4]),
    ("- 4학년 이상 재학생 ※ 휴학생, 졸업생 신청 불가", [4]),
    ("나. 대학생(1·2·3학년) ▷ 전문대학·4년제 대학 재학생", [1, 2, 3]),
    ("4년 제  3·4학 년, 3년 제  2·3학 년", [3, 4]),
    ("신규학기에 2,3,4\n학년 진학 예정인 대학생", [2, 3, 4]),
    # '제외·불가·까지'가 있어도 학년에 붙은 말이 아니면 조건이다
    ("지원자격: 본교 2~4학년 재학생(휴학생 제외)", [2, 3, 4]),
    ("신청대상: 학부 1~3학년 재학생, 휴학생은 신청 불가", [1, 2, 3]),
    ("신청자격: 2026. 12. 28.까지 3학년 이상 재학생", [3, 4]),
])
def test_years_read_from_the_line_that_says_who(line, want):
    assert X.grades(line, 2026)[0] == want


def test_next_term_year(profile):
    """'2027년 기준 2~3학년' 을 12월에 — 지금 1학년은 새 학기에 2학년이 된다."""
    body = "지원대상: 국내 4년제 대학교의 2027년 기준 2~3학년 재학생"
    assert verdict(body, profile, grade=1)[0] == "needs_review"
    assert verdict(body, profile, grade=2)[1]["grades"]["status"] == "pass"
    v, r = verdict(body, profile, grade=3)
    assert v == "needs_review" and "4학년이 되면 해당하지 않습니다" in r["grades"]["message"]
    assert verdict(body, profile, grade=4)[0] == "ineligible"
    # 새 학기라는 말이 없으면 지금 학년으로
    assert verdict("지원대상: 본교 2~3학년 재학생", profile, grade=1)[0] == "ineligible"


def test_semester_after_this_one(profile):
    body = "1.2. 2027년 3월(1학기) 기준, 3학년 1학기 진학 예정자"
    assert X.semesters(body)[0] == 4                          # '1학기 진학 예정'을 0학기로 읽던 것
    assert X.semesters("국내 대학 1학년 1학기 진학 예정자")[0] is None
    r = verdict(body, profile, grade=2, semestersCompleted=3)[1]["minSemesters"]
    assert r["status"] == "unknown" and "이번 학기를 마치면" in r["message"]


def test_student_on_leave(profile):
    leave = {"enrollmentStatus": "휴학"}
    # 복학생을 받는 공지 — 숨기지 않는다
    v, r = verdict("1. 신청대상: 신입생, 재학생*, 복학생, 재입학생", profile, **leave)
    assert v == "needs_review" and "복학" in r["enrollment"]["message"]
    # 아직 시작하지 않은 학기의 공지
    assert verdict("신청자격: 국내 대학의 재학생\n신청 제외자: 휴학생, 졸업생", profile,
                   "[장학안내] 2027학년도 1학기 국가근로장학금 신청 안내", **leave)[0] == "needs_review"
    # 휴학생도 받는다고 적었다
    assert verdict("(대상) 4년제 대학교 재학생 및 휴학생", profile, **leave)[1]["enrollment"]["status"] == "pass"
    # 자격 줄이 아닌 데서 나온 '재학생'
    assert verdict("* 단과대학별 재학생 비율에 따라 인원배정", profile, **leave)[1]["enrollment"]["status"] == "unknown"
    # 이번 학기 재학생만 받는 공지는 그대로 비해당
    assert verdict("지원대상: 본교 학부 재학생", profile, **leave)[0] == "ineligible"


@pytest.mark.parametrize("body, takes", [
    # '제외·불가'는 휴학생에게 하는 말일 때만 휴학생을 막는다
    ("신청대상: 재학생(휴학생 포함, 졸업예정자 제외)", True),
    ("- 휴학생도 신청 가능(수료생 제외)", True),
    ("지원자격: 재학생·휴학생 모두 가능하나 졸업생 제외", True),
    ("신청자격: 재학 또는 휴학 중인 자", True),
    ("신청대상: 재학생(휴학생은 신청 불가)", False),
    ("신청대상: 재학생\n- 휴학생 포함하지 않음", False),
    # 제외 대상 목록의 '휴학 중인 자' 를 받아 준다는 말로 읽지 않는다
    ("선발 제외 대상\n- 휴학 중인 자", None),
    ("신청 불가: 휴학 중인 자", None),
])
def test_who_is_kept_out(body, takes):
    got = X.enrollment(body)[0]
    assert (None if got is None else "휴학" in got) is takes
    assert "수료" not in (got or [])


def test_postal_address_is_not_a_region_limit():
    for ln in ("• 서류접수 주소: 서울시 종로구 청계천로 11 한국빌딩 18층 학술과 (우. 03187)",
               "□ 주소: (13557) 경기도 성남시 분당구 정자일로 191(정자동 22)"):
        assert regions.detect("[외국정부초청장학] 장학생 선발 안내", ln) is None
    assert regions.detect("[장학안내] 장학생 선발", "공고일 현재 경기도 성남시에 주소를 두고 거주하는 자")["provinces"] == ["경기"]


def test_bonus_and_one_track_income(profile):
    # 가점은 신청 조건이 아니다 — 가점표에 다시 적은 줄도
    bonus = "* (가점) 한국장학재단 소득구간 3구간 이하 학생\n한국장학재단 소득구간 3구간 이하"
    assert X.extract("[교환학생] 장학생 선발공고 안내", bonus)["incomeMax"] is None
    # 유형 하나만의 조건 — 다른 유형으로 될 수 있다
    v, r = verdict("다. 2유형: 한국장학재단 학자금 지원구간이 3구간 이하인 자", profile, incomeBracket=8)
    assert v == "needs_review" and "유형마다" in r["incomeMax"]["message"]
    assert verdict("소득요건: 학자금 지원구간 3구간 이하", profile, incomeBracket=8)[0] == "ineligible"


def test_gpa_on_our_scale():
    """4.5 만점과 4.3 만점을 같이 적은 줄 — 전남대는 4.5 만점이다."""
    for ln in ("평점 3.2/4.5, 3.0/4.3이상인 자", "성적이 백분위 87점 이상 또는 평점 평균 3.2/4.5 (3.0/4.3) 이상인 자"):
        assert X.gpa(ln)[0]["value"] == 3.2 and X.gpa(ln)[0]["scale"] == 4.5
    keep = "12학점 이상 이수, 평점 3.5/4.5, 3.3/4.3 이상 유지\n지원자격: 평점 3.2/4.5 이상"      # 뽑힌 뒤에 지킬 성적이 아니라 신청 자격
    assert X.gpa(keep)[0]["value"] == 3.2
