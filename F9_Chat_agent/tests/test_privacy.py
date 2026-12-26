"""외부 AI 로 보내기 전 개인정보 확인 (F9-R48) — 학번 · 주민등록번호 · 비밀번호처럼 보이는 글을 찾는 규칙.

규칙은 Fiveguys 판에서 그대로 옮겼다 — 그쪽 테스트의 사례를 같이 옮겨 같은 결과가 나오는지 본다. 값은 모두 지어낸 것이다.
"""
import pytest

from chat import privacy


def test_patterns():
    assert privacy.find("주민번호 990101-1234567") == ["주민등록번호"]
    assert privacy.find("비밀번호는 abcd1234 야") == ["비밀번호"]
    assert privacy.find("내 학번은 201234567 이야") == ["학번"]
    assert privacy.find("201234 학번 학생인데 졸업요건 알려줘") == ["학번"]
    assert privacy.find("학번 201234567, 비번: qwer1234") == ["학번", "비밀번호"]
    assert privacy.find("") == [] and privacy.find(None) == []


@pytest.mark.parametrize("text", [
    "도서관 몇 시까지 해? 3,000원 09:00",
    "내일 일정 뭐 있어?",
    "11월 12일 20시에 스터디 등록해 줘",
    "이번 주 마감 3건 중에 제일 급한 게 뭐야",
    "2026-11-06 18:00 회의를 19시로 옮겨줘",
    "졸업까지 몇 학점 남았어? 130학점 중에",
    "암호학 과제 언제까지야",                              # '암호' 뒤에 '학'·'화'가 오면 과목 · 낱말이다
    "데이터 암호화 발표 일정 잡아줘",
])
def test_ordinary_questions_pass(text):
    assert privacy.find(text) == []


@pytest.mark.parametrize("text", ["지난주에 포털 비번 바꿨는데 폰에도 다시 넣어야겠지?",
                                  "비밀번호를 변경했는데 다시 인증해야 하나요?", "포털 암호를 바꾸면?"])
def test_talking_about_changing_a_password_is_not_a_password(text):
    assert not privacy.find(text)


@pytest.mark.parametrize("text", ["비번은 가상문자열", "비밀번호: 변경했는데", "password=example-only",
                                  "비번 바꿨는데 새 비번은 변경1234!", "패스워드는 test-only-123",
                                  "암호=abc", "비번 변경했는데 example123!로 로그인하면 돼?"])
def test_password_values_are_caught(text):
    assert privacy.find(text) == ["비밀번호"]


def test_warning_sentence_names_what_was_found():
    assert privacy.warning(["학번"]) == "학번처럼 보이는 내용이 있어요. 그래도 외부 AI 로 보낼까요?"
    assert privacy.warning(["학번", "비밀번호"]).startswith("학번 · 비밀번호처럼 보이는")
