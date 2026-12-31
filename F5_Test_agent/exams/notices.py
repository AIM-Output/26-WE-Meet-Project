"""e클래스 과목 공지에서 시험 찾기 (F5-R01·R02) — 표준 라이브러리만. F6 수집이 모은 글을 읽기만 한다.

원천: F6_Eclass_agent/data/manifest.json 의 posts(과목 id · 게시판 · 작성일 · .md 경로)와 그 .md(제목 + 본문).
      F6 는 교수·조교가 쓴 글과, 이름에 공지를 적은 게시판('중간고사 (10월 20일)')을 모은다(F6_Eclass_agent/eclass/boards.py).
      게시판을 만든 날은 e클래스가 알려 주지 않아 그 무렵(about)만 아는 것이 있다 → 월·일을 적은 날짜만 쓰고, '내일 퀴즈'처럼 올라온 날을
      알아야 풀리는 말은 날짜로 바꾸지 않는다(About — '날짜를 확인할 공지'로 보인다).
      날짜 정규식은 F3 출결의 휴강 추출(2026-09-29 실측으로 맞춘 것)과 같은 계통이고, 시험에 필요한
      **시각·장소·범위**를 더 읽는다. LLM 을 부르지 않는다.

찾는 방법 — 글 하나에서 '언제'를 고르는 순서 (2026-09-30 실측 공지 18건으로 맞춤)
    1. 시험말(중간고사·기말·퀴즈·발표·시험)**과 날짜가 같은 줄**에 있으면 그 날짜
         '- 09월 16일: 기획서 발표 (발표 4분 이내)'      → 9/16 발표
    2. 줄머리가 **일시·일정·날짜·시험일** 같은 이름표면 그 줄의 날짜 (유형은 제목에서 가져온다)
         제목 '중간고사 장소 및 준비물 공지' + '1. 일정: 10월 22일 목요일 오후 3시부터 4시까지'
                                                        → 10/22 15:00~16:00 중간고사
    3. 제목에 날짜가 있으면 그것
    4. 본문 전체에 날짜가 **딱 하나**면 그것 (신뢰도를 깎는다)
  '범위' 줄 · '제출·마감' 줄 · '작년·지난 학기' 줄의 날짜는 시험일이 아니다 → 날짜 찾기에서 뺀다.
      '4. 시험 범위: 10월 15일 까지 강의한 내용 전반'     → 범위 문구로만 쓴다
  '발표 일정이 없습니다' 처럼 부정하는 줄은 건너뛴다 (중간·기말을 보지 않는다는 말은 아래 2026-12-31 의 6).
  시험을 말하는데 날짜를 못 찾으면 '확인 필요'(hints)로 화면에 링크만 띄운다 — 조용히 버리지 않는다.

신뢰도 (F5-R02) — 1.0 에서 깎는다. `config.REVIEW_BELOW`(0.75) 밑이면 status='review' 로 승인을 받는다.
    제목이 아니라 본문에서 유형을 알았다 −0.15 · 이름표로 찾았다 −0.05 · 제목 날짜 −0.10 · 유일한 날짜 −0.20
    '오늘·다음 주' 같은 상대 표현 −0.20 (요일만 적었으면 −0.30) · 중간·기말인데 날짜 후보가 여럿 −0.25
    추가시험·재시험 −0.30 · 시각 없음 −0.10 · 장소 없음 −0.05 · 범위 없음 −0.05
  근거 원문(evidence)은 항상 남긴다 — 화면에서 '공지 원문 보기'로 이어진다 (F5 9절 '신뢰').

결과는 manifest 나 글(.md)이 바뀔 때만 다시 읽는다(수정 시각·크기로 캐시).

2026-11-28 — 실제 공지 62건을 다시 대조하며 더한 것 (RULES_VERSION 2)
  1. **시험이 없는 과목의 날짜는 발표다** (사용자 요청, F5-R07a). 과목 설정에서 중간고사·기말고사를 꺼 둔 과목은
     공지가 그 시험을 말해도 그 날짜를 **발표**로 잡는다 — `exams_in(..., no_exam={'final'})`.
         캡스톤(중간·기말 없음) '기말고사 기간 중인 12월 16일에 발표를 예정하고 있으니'  → 12/16 발표 (예전: 기말고사)
     중간·기말은 과목마다 하나라 후보가 여럿이면 하나만 남기지만, 발표는 여러 번일 수 있어 **날짜마다 전부** 남긴다.
     어느 시험이라고 했는지는 `saidType` 에 남긴다(화면이 '공지는 기말고사라고 적었습니다'를 보여 준다).
     퀴즈·기타('시험'이라고만 한 것)는 그대로 둔다 — 실기 시험 같은 것을 발표라고 부르지 않으려고.
  2. **시험 뒤의 공지**(성적·점수·시험지 확인·이의 신청)는 제목의 시험 이름을 본문 날짜에 물려주지 않는다.
         제목 '중간고사 시험지 확인' + '-일시: 11월 5일 목요일 14:00 - 16:00'  → 시험이 아니다 (예전: 11/5 중간고사)
     그 줄이 스스로 시험을 말하면('기말고사는 12월 15일') 그것은 그대로 읽는다.
  3. '12월 23일 발표는 학기 종료 이후라서 고려하지 않고 있으며' — 조금 떨어져 있는 부정도 건너뛴다.

2026-12-31 — 배포 전 점검에서 시험일을 틀리게 읽던 것들 (RULES_VERSION 3)
  1. 시각  '오후 3:00' 을 03:00 으로 읽었다 → 오전·오후·AM·PM 을 같이 보고, 말이 없는 1~7시는 오후로 본다('07:30' 은 그대로). '1시간 15분'은 시각이 아니다.
  2. 날짜  '2026. 12. 17. 목요일' 을 못 읽고 '목요일'만 보고 다른 날을 잡았다 → 연도·점·'17일(목)' 까지 읽는다.
           '교재 5.1절부터' 는 5월 1일이 됐다 → 점으로 적은 숫자는 요일·시각·괄호·이름표가 붙어 있을 때만 날짜다.
  3. 다른 일의 날짜  '기말고사 전 마지막 수업은 12월 10일' · '12월 8일은 휴강' · '질의응답: 12월 14일' 이 시험일이 됐다
           → 시험을 스쳐 말한 말은 지우고 읽고(_plain), 바로 앞뒤에 다른 일이 붙은 날짜는 뺀다(_exam_days).
  4. 바뀌기 전 날짜  '10월 22일 → 10월 29일' · '(기존 10월 22일)' 은 새 날짜만 남긴다.
  5. 추가시험·재시험은 일부 학생만 본다 → 그 과목의 중간·기말이 아니라 '기타'로 넣고 확인을 받는다.
  6. '기말고사는 과제로 대체합니다' · '중간고사 취소' → 시험일을 만들지 않고 따로 알린다(off_in). service 가 '확인 필요'로 돌린다.
     일부 학생('확진자는 …') · 그날만('이번 주에는 …') · 다른 시험('추가 시험은 …') 이야기는 취소가 아니다.
  7. 다른 일과 한 줄에 적힌 시험일은 남긴다 — '12월 10일 종강, 12월 17일 기말고사' · '종강일(12월 17일)에 기말고사' ·
     '발표는 12월 3일이고 보고서는 12월 10일까지 제출합니다'(마디로 나눠 제출 쪽만 뺀다 — _no_deadlines).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from . import config as C

# 추출 규칙의 판 — **규칙을 바꾸면 올린다.** service.ensure_sync 가 이 값이 달라졌으면 manifest 가 그대로여도 한 번 다시 읽는다
# (defaults.RULES_VERSION 과 같은 이유 — 규칙을 고쳐도 같은 공지에서는 다시 읽지 않아 옛 결과가 남았다).
#   1: 2026-09-30 첫 규칙   2: 2026-11-28 시험이 없는 과목 → 발표 · 시험 뒤의 공지 · 떨어진 부정
#   3: 2026-12-31 오전·오후 · 연도와 점 · 다른 일의 날짜 · 추가시험 · 과제 대체 · 취소 (머리말)
#   4: 2026-12-31 게시판 이름에 적은 공지 — 올라온 날을 '그 무렵'만 아는 글 (About)
RULES_VERSION = 4

# ── 시험말 → 유형 (앞쪽이 이긴다) ──
_SOME = (r"(?:추가\s*(?:시험|고사)(?!\s*(?:장|실|시\s*간|범\s*위|자\s*료|문\s*제))|(?:(?<![가-힣])|중간|기말)재\s*시험|"
         r"(?:보충|대체)\s*시험|(?:미\s*응시|결시|공결)자?\s*(?:대상\s*)?(?:시험|고사|평가))")       # 일부 학생만 보는 시험
_SOME_RE = re.compile(_SOME)
_TYPE_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("etc", _SOME_RE),
    ("midterm", re.compile(r"중간\s*(?:고사|시험|평가|테스트)")),
    ("final", re.compile(r"기말\s*(?:고사|시험|평가|테스트)")),
    ("quiz", re.compile(r"퀴즈|쪽지\s*시험|소\s*테스트")),
    ("presentation", re.compile(r"발\s*표")),
    ("etc", re.compile(r"시\s*험|고\s*사(?!성어)")),
)
_WORD = (r"(?:중간\s*(?:고사|시험|평가|테스트)|기말\s*(?:고사|시험|평가|테스트)|퀴즈|쪽지\s*시험|"
         r"소\s*테스트|발\s*표|시\s*험|고\s*사(?!성어))")
_WORDS = re.compile(f"{_SOME}|{_WORD}")
_ANY_TYPE = re.compile(rf"{_WORD}|(?i:\bmid-?\s?term|\bquiz|\bexam)")
# 영어로만 말한 시험 — 날짜까지 읽지는 않고 '날짜를 찾지 못했습니다' 쪽지를 남긴다. 성적·풀이 이야기는 뺀다
_ENGLISH: tuple[tuple[str, re.Pattern], ...] = (
    ("midterm", re.compile(r"\bmid-?\s?term\b", re.I)),
    ("final", re.compile(r"\bfinal\s+exam", re.I)),
    ("quiz", re.compile(r"\bquiz(?:zes)?\b", re.I)),
    ("etc", re.compile(r"\bexam(?:ination)?s?\b", re.I)),
)
_ENGLISH_NOT = re.compile(r"\b(?:grad(?:e|es|ing)|scores?|results?|solutions?|answers?|no|not|cancel\w*)\b", re.I)
_TELLS = re.compile(r"안내|공지|일정|예정|실시|진행|치르|치릅|치겠|보겠|봅니다|있습니다|합니다|\b(?:will|held|scheduled?|take)\b", re.I)

# ── 시험말이지만 시험일과 상관없는 것 — 지우고 읽는다 (_plain, 2026-12-31) ──
#   스쳐 말한 것 — '기말고사 전 마지막 수업' · '중간고사 이후 진행한 내용' · '기말고사 질의응답' · '성적 발표'.
#   '10월 22일 중간고사 후 정상 수업' 처럼 날짜가 바로 앞에 붙은 후·뒤·때는 그 날이 시험일이다 → 지우지 않는다(_DAY_BEFORE)
_PASSING = re.compile(
    rf"{_WORD}(?=\s*(?:[(（][^)）\d]*[)）]\s*)?(?:을|를|은|는|이|가|의)?\s*(?:(?P<then>후|뒤|때|끝나)|이후|이전|전(?:에|까지|날|\s)|대비|준비(?!\s*(?:물|사항))|까지|기간(?!\s*중)|"
    r"문제|풀\s*이|질의|질문|자료|파일|영상|반영|비율|이의|시험지|답안|성\s*적|점\s*수|결\s*과))|시험(?=지)|(?:(?<=성적)|(?<=성적 )|(?<=점수)|(?<=점수 ))발\s*표")
_DAY_BEFORE = re.compile(r"\d[^,.\d]{0,15}$")
_NO_SOME = re.compile(rf"{_SOME}[^,.\d]{{0,20}}?(?:없|불가|안\s*[하봅]|(?:하|보|치르)지\s*않)")          # '재시험은 없습니다' — 본시험 줄이다
#   시험을 보지 않는다는 말. '결석한 학생은 과제로 대체' · '기말고사를 보지 않는 학생' 은 시험을 보는 것이고, '발표로 대체' 는 그 날짜가 시험일이다
_SUBST = r"(?:과제|레포트|리포트|보고서|프로젝트)"
_NEAR = (rf"(?:(?!못|경우|확진|결시|취업|교환|분은|결석|미\s*응시|불참|공결|사유|희망|일부|학생|퀴즈|발\s*표|(?:중간|기말)(?!\s*{_SUBST}))[^.])")
_WHO = (r"(?!\s*(?:는|은|을)\s*(?:학생|수강생|사람|분|자|경우|시)|\s*(?:으면|거나|면)"             # '보지 않는 학생은' · '보지 않으면'
        r"|고[^.]{0,20}?(?:경우|학생|사람|분은)"                                                # '치르지 않고 과제만 내는 경우 F 입니다'
        r"|고[^.\d]{0,8}\d(?:(?!까지)[^.]){0,40}?(?:봅니|봄|보겠|치르겠|치릅|치겠))")              # '수업시간에는 보지 않고, 12월 17일 19:00에 봅니다'
_OFF = re.compile(
    r"(?:(?P<a>중간|기말)\s*(?:고사|시험|평가)|(?<![가-힣])시\s*험)(?:\s*[(（][^)）]*[)）])?(?:"
    r"(?:\s*일정)?\s*(?:은|는|을|를|이|가)?\s*취소(?!\s*(?:되지|하지|[·/,]|될|할|하려|시(?!\s*험)|기간|방법))"
    r"|\s*(?:은|는|을|를|이|가)?\s*(?:(?:따로|별도로|이번\s*학기에?는?|(?:대면\s*)?시험을?)\s*)?"
    rf"(?:없(?:습|음|이|고|다|으)|미\s*실시|안\s*(?:봅|봄|보|치)|(?:보|치르|(?:실시|시행|진행)\s*하)지\s*않){_WHO}"
    rf"|{_NEAR}{{0,20}}?{_SUBST}(?:\s*제출)?\S{{0,3}}\s*(?:대체(?!\s*(?:할\s*수|하지\s*않|되지\s*않|불가))|대신(?!\s*(?:\d|[^.]{{0,6}}(?:봅|보고|시험))))"
    rf"|\s*(?:을|를)?\s*(?:대체(?:하는|할)?|대신{_NEAR}{{0,12}}?)\s*{_SUBST}(?!\s*발\s*표))"
    rf"|{_SUBST}\S{{0,3}}\s*(?P<b>중간|기말)\s*(?:고사|시험|평가)\S?\s*(?:대체|대신)")
#   그 말이 학기의 시험을 없앤 것이 아닌 때 — 일부 학생('교환학생은 …') · 그날만('12월 10일에는 …') · 다른 시험('추가 시험은 …')
_OFF_FOR_SOME = re.compile(r"(?:(?:확진|격리|취업|졸업\s*예정|교환|해당|유고|일부|결석|불참|공결|결시)[^,.]{0,8}?(?:은|는|의|에게는|경우)"
                           r"|(?:\d\s*일?\s*(?:[(（][^)）]*[)）])?|시간|주차?|날)\s*(?:에는|에|은|는))\s*$")
_OFF_OTHER_EXAM = re.compile(r"(?:추가|별도|대체|개별|보충|온라인|대면|실습|구두|필기|[가-힣]의)\s*$")
# 부정 — '발표 일정이 없습니다' · '시험 취소' · '시험 없이'
_NEGATE = re.compile(r"(?:시\s*험|고\s*사|퀴즈|발\s*표)[^,.\n]{0,12}?(?:없|(?<!변경을 )(?<!변경 )취소|안\s*[하합]|하지\s*않|철회|미정)")
# 조금 떨어진 부정 — '12월 23일 발표는 학기 종료 이후라서 고려하지 않고 있으며' (2026-10-28 실측).
#   위 식의 거리(12자)를 늘리면 '시험은 10월 22일이며 지각하지 않도록' 같은 줄까지 부정으로 읽는다 → 동사를 좁혀서 따로 둔다
_NEGATE_FAR = re.compile(r"(?:시\s*험|고\s*사|퀴즈|발\s*표)[^,.\n]{0,24}?(?:고려하지\s*않|진행하지\s*않|실시하지\s*않|치르지\s*않)")
# 시험 **뒤**의 공지 — 성적·점수·시험지 확인·이의 신청. 제목이 이러면 본문의 '일시:' 는 시험 일시가 아니다 (2026-11-04 실측:
#   제목 '중간고사 시험지 확인' + '-일시: 11월 5일 목요일 14:00 - 16:00' 을 11/5 중간고사로 읽었다 — 손대지 않은 줄이었다면
#   '중간고사 날짜가 바뀌었습니다' 알림이 나가고, 기말고사 범위를 가르는 날짜(F5-R16)까지 11/5 로 밀렸을 것이다)
_AFTER_EXAM = re.compile(r"성\s*적|점\s*수|채\s*점|이의\s*신청|(?:시험지|답안지?)\s*(?:확인|열람|공개)|정답\s*(?:공개|안내)")
# 줄머리 이름표 — 유형 말이 없어도 이 줄의 날짜는 시험 일시로 본다
_WHEN_LABEL = re.compile(r"(?:일\s*시|일\s*정|날\s*짜|시험\s*일|시험\s*날|고사\s*일|응시\s*일|변경\s*후|기간(?=\s*[:：]))\s*[:：]?")
_CLOCK_LABEL = re.compile(r"^\W*(?:\d+\W+)?(?:시\s*험\s*)?시\s*[간각]\s*[:：\-–]")       # '3. 시험 시간: 10:00 ~ 11:15'
_DATED = re.compile(r"^\W*(?:\d+\W+)?(?:시\s*험\s*)?(?:일\s*시|날\s*짜|일\s*자)\s*[:：]")   # 본문이 '일시: …' 로 하나를 알린다 (exams_in 의 ahead)
_SCOPE_LABEL = re.compile(r"범\s*위")
_SCOPE_PART = re.compile(rf"(?:{_WORD}(?:의|은|는)?\s*)*범\s*위.*$")                        # '기말고사 12/17 10:00, 범위: 8~14주차' — 뒤만 뗀다
_SENTENCE = re.compile(r"(?<=[다요음함됨임])\.\s+")                                       # 한 줄에 몰아 적은 공지 — '…에 봅니다. 시험 범위는 …'
# 제출·마감·신청 줄의 날짜는 시험일이 아니다 (F6 가 맡는 과제 마감이다)
_DEADLINE_LINE = re.compile(r"제\s*출|마\s*감|신\s*청|접\s*수|납\s*부|등\s*록")
_CLAUSE = re.compile(r"[,，;]|\s/\s|(?<=[고며])\s|(?<=[가-힣)）])\.\s")                     # 한 줄의 마디 (_no_deadlines)
# 지난 학기·작년 이야기의 날짜도 시험일이 아니다 ('작년 중간고사는 3월 2일이었습니다')
_PAST_LINE = re.compile(r"작\s*년|지난\s*(?:해|학기|학년도|번)|전\s*년\s*도|예\s*년|이\s*전\s*학기")

# ── 날짜 (F3 notices.py 와 같은 계통) ──
_KO_RANGE = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일(?:\s*\([월화수목금토일]\))?\s*[~\-–]\s*"
                       r"(?:(\d{1,2})\s*월\s*)?(\d{1,2})\s*일")
_KO_DATE = re.compile(r"(?:(20\d{2})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_YMD = re.compile(r"(?<![\d.])(20\d{2}|\d{2})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})(?!\d)")
_UNIT = r"\s*(?:학점|점|%|시간|교시|분(?!반)|명|쪽|주|이상|이하|미만|초과)"
_NUM_DATE = re.compile(rf"(?<!\d)(?<!\d[.:/])(\d{{1,2}})\s*/\s*(\d{{1,2}})(?![\d.:/]|{_UNIT})")
# 점·줄표로 적은 숫자는 절 번호('5.1절') · 평균('15.3')과 모양이 같다 → 날짜라는 표시가 붙어 있을 때만 (_dot_is_date)
_DOT_DATE = re.compile(rf"(?<!\d)(?<!\d[.:/-])(\d{{1,2}})\s*([.\-])\s*(\d{{1,2}})(?!\d|{_UNIT}|\s*(?:절|장(?!소)|강(?!의)|과(?!제|목)|단원))\s*\.?(?!\s*\d*[.~\-]\d)")
_DAY = r"(?:[(（]\s*[월화수목금토일](?:\s*요일)?\s*[)）]|[월화수목금토일]\s*요일)"
_CLOCK = r"(?:오전|오후|아침|저녁|밤|낮)?\s*\d{1,2}\s*(?::\s*\d{2}|시(?!\s*간)(?:\s*(?:\d{1,2}\s*분|반))?)"
_DAY_ONLY = re.compile(r"(?<!\d)(\d{1,2})\s*일\s*[(（]?\s*([월화수목금토일])(?:\s*요일|\s*[)）])")       # 달 없이 '17일(목)'
_DAY_LATER = re.compile(r"(?<![\d월~\-–])\s(\d{1,2})\s*일(?:\s*[(（]\s*([월화수목금토일])(?:\s*요일)?\s*[)）]|(?=\s*(?:에(?!\s*걸쳐)|은|로(?![가-힣]))))")
_REL_DAY = {"오늘": 0, "금일": 0, "내일": 1, "명일": 1, "모레": 2}
_REL = re.compile(r"오늘|금일|내일|명일|모레")
_WEEKDAY = re.compile(r"(매\s*주|격\s*주|이번\s*주|금주|다다음\s*주|다음\s*주|차주)?\s*([월화수목금토일])\s*요일")
_WD = "월화수목금토일"
_POSTED = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T]+(\d{1,2}):(\d{2}))?")

# ── 한 줄에 날짜가 있어도 시험일이 아닌 것 (_exam_days, 2026-12-31) ──
_STUCK = rf"\s*{_DAY}?\s*(?:{_CLOCK}\s*(?:[~\-–]\s*{_CLOCK}\s*)?)?"                     # 날짜에 붙은 요일·시각
_RANGE = re.compile(rf"{_STUCK}\s*(?:[~∼〜\-–—]|부터)\s*")                               # '12월 10일 00:00 ~ (12월 17일)'
_LEADS = re.compile(r"\s*(?:은|는|이|가|(?:일정|일시|날짜|일자|일)?\s*(?:은|는)?\s*[:：(（])\s*")           # 시험말 바로 뒤의 날짜 — '기말고사는 (12월 17일)'
_PART = r"\d[\d~\-–,· ]{0,6}\s*(?:분반|반|조|차시?|팀|장)"
_LIST = re.compile(rf"{_STUCK}\s*(?:에|은|는)?\s*[(（]?\s*(?:{_PART})?\s*[)）]?\s*(?:[,，·/&]|및|와|과|또는|이나|혹은)\s*"
                   rf"(?:{_PART}\s*(?:은|는|[:：])?\s*)?")                                    # '10월 21일, 22일' · '1조 11월 3일, 2조 11월 10일' 처럼 나란히 적은 날짜
_OTHER = r"(?:보강|휴강|종강|개강|질의\s*응답|질문|상담|면담|특강|복습|풀\s*이|설명회|총\s*정리|과제|레포트|리포트|보고서|성적|점수|(?:강의|수업)\s*평가)"
_OTHER_RE = re.compile(_OTHER)
_GATHER = re.compile(rf"{_OTHER}|모임|스터디|튜터|멘토|세미나|워크\s*[숍샵]|행사|모집|신청")            # '기말고사 대비 스터디 안내' 의 '일시: …' 는 시험이 아니다
#   '보강하고 12월 17일에 …' · '종강 후 12월 15일 …' · '강의평가 기간인 …' — 그 일을 말하고 넘어간 뒤의 날짜는 그 일의 날짜가 아니다
_OTHER_BEFORE = re.compile(rf"(?:{_OTHER}(?:(?!{_WORD}|대신|(?:고|며|후|뒤|다음|인)\s)[^,.:：\d]){{0,6}}?(?:일정|일시|날짜|시간|기간|일)?\s*(?:은|는|이|가)?\s*[:：]?"
                           r"|(?:수업|강의)\s*(?:종료)?(?:일정|일)?\s*(?:은|는|이|가|[:：]))\s*[(（]?\s*$")      # '수업시간 10월 22일' 은 시험일일 수 있다
_OTHER_AFTER = re.compile(rf"{_STUCK}\s*(?:[(（][^)）]*[)）]\s*)?(?:은|는|에는|에|의)?\s*(?:(?:수업\S{{0,4}}\s*)?{_OTHER}(?![^,.]{{0,14}}{_WORD}|\s*[,·/&]\s*{_WORD})|"
                          r"수업(?:[이은을]?\s*(?:없(?:습|음|다)|하지\s*않|있(?:습|음)|합니다|진행)|\s*(?:,|$))"
                          r"(?!\S{0,2}\s*[,·/&]?\s*(?:중간|기말)\s*고사\s*(?:실시|봅|시행|진행|$)))")      # '10월 21일 09:00 (1교시) 수업, 진행합니다'
#   그 일과 같은 날에 보는 시험 — '기말고사는 종강일(12월 17일)에' · '종강일 12월 17일에 기말고사를' · '종강은 12월 15일이며 이날 기말고사를'
_SAME_DAY_BEFORE = re.compile(rf"{_WORD}\s*(?:은|는|이|가|을|를)?\s*(?:종강|보강|휴강)\s*(?:일|주|수업|시간)?\s*[(（]\s*$")
_SAME_DAY_AFTER = re.compile(rf"{_STUCK}\s*(?:에는?\s*(?:(?!고\s|며\s)[^,.\d]){{0,14}}?{_WORD}|[(（]\s*{_WORD}|[^.\d]{{0,24}}?(?:이|그)\s*날[^.\d]{{0,14}}?{_WORD})")
_UNTIL = re.compile(rf"\s*{_DAY}?\s*까지")                                               # '12월 10일까지' — 마감이다
_WAS_BEFORE = re.compile(r"(?:기존|당초|원래|본래|종전|변경\s*전)(?:(?!수업|강의|대로|같이|같은|동일|인\s)[^,\d]){0,12}$")      # '원래대로 12월 15일에' 는 지금 날짜다
_WAS_AFTER = re.compile(rf"{_STUCK}\s*(?:(?:에|로|이)?\s*(?:(?:예정|공지|안내)\s*)?(?:이었|였던|이던|했던|했으나|드렸|(?:하|보|치르)려던|되어\s*있던|되었던|됐던|되었으나|됐으나|아니라|아닌)"
                        r"|(?:에는?|은|는)?\s*(?:보|치르|(?:실시|시행|진행)\s*하)지\s*않)")
#   다른 날짜도 적힌 줄에서만 — '12월 15일에 보기로 한 기말고사를 12월 17일에' · '12월 14일부터 18일 사이에 보며, 우리 과목은 12월 15일'
_WAS_PLANNED = re.compile(rf"{_STUCK}\s*(?:에\s*)?(?:(?:보|하|치르|(?:실시|시행|진행)\s*하)기로\s*(?:한|했던|하였던)|(?:부터|[~\-–])\s*(?:\d{{1,2}}\s*월\s*)?\d{{1,2}}\s*일\s*{_DAY}?\s*(?:사이|중에))")
_ARROW = re.compile(r"→|⇒|➔|➡|->|=>|에서\s*$")
_TO_NEW = re.compile(rf"{_STUCK}\s*(?:으)?로(?![가-힣])")
#   날짜가 바뀌었다고 말하는 공지 — 확실하지 않아도 이미 아는 시험일을 옮긴다. 이 말이 없으면 시험을 스쳐 말한 글이다 (service._settle)
_SAYS_MOVED = re.compile(r"변\s*경(?!\s*(?:가능|될\s*수))|연\s*기|정\s*정|수\s*정|미\s*[루뤄룹뤘]|앞\s*당|당\s*겨|옮|바\s*[꾸꿔꿨뀌뀝뀐]")
_SAME = re.compile(r"(?:시간|시각|장소)[^.]{0,12}?(?:동일|같(?:습니다|음|은|이)|그대로|변동\s*없|변경\s*(?:은|이)?\s*없)")

# ── 시각 ──
_CLOCK_WAS = re.compile(rf"{_CLOCK}\s*(?:(?:→|⇒|➔|➡|->|=>)\s*(?={_CLOCK})|에서\s*(?={_CLOCK}\s*(?:으)?로))")      # '16:30에서 15:00로 변경' — 앞의 시각은 예전 것
_HHMM = re.compile(r"(?:(오전|오후|아침|저녁|밤|낮|[AaPp][Mm])\s*)?(?<!\d)([01]?\d|2[0-3])(?::|\s+:\s*)([0-5]\d)(?!\d|\s*[/월])(?:\s*([AaPp][Mm])\b)?")     # '퀴즈2: 11/5' 는 2시 11분이 아니다
_KO_TIME = re.compile(r"(오전|오후|아침|저녁|밤|낮)?\s*(?:(?<![\d:./-])(\d{1,2})\s*[~\-–]\s*)?(오전|오후|저녁|밤|낮)?\s*(\d{1,2})\s*시(?!\s*간)\s*(?:(\d{1,2})\s*분|(반))?")
_PM_WORDS = {"오후", "저녁", "밤", "pm"}
_AM_WORDS = {"오전", "아침", "am"}

# ── 장소 ──
#   이름표 뒤에 **`:` 나 `은/는` 이 있어야** 값으로 본다 — 없으면 '중간고사 장소 및 준비물 공지' 같은 제목에서
#   '및 준비물 공지'를 장소로 읽는다 (2026-09-30 실측 공지에서 실제로 그랬다).
_PLACE_LABEL = re.compile(r"(?:장\s*소|위\s*치|강의실|고사장|시험장|교\s*실)\s*(?:[:：]|은|는)\s*(.+)")
_ROOM = re.compile(r"[가-힣A-Za-z]{0,8}\s?\d{1,2}\s*-\s*\d{3,4}\s*(?:호|강의실)?")
_PAREN = re.compile(r"[(（][^)）]*[)）]")
_PLACE_TAIL = re.compile(r"\s*(?:에서|입니다|이다|이며|임|으로|로)\s*$")

# ── 범위 ──
_WEEK_RANGE = re.compile(r"(\d{1,2})\s*[~\-–]\s*(\d{1,2})\s*주\s*차?")
_WEEK_ONE = re.compile(r"(\d{1,2})\s*주\s*차")

# ── 발표 이름 (실측 공지에서 쓰인 말 — 없으면 유형 이름을 쓴다) ──
_PRESENT_NAMES = ("기획서", "제안서", "중간진도 점검", "중간진도", "진도 점검", "최종", "결과", "중간", "기말", "1차", "2차")

_cache: dict[str, Any] = {"key": None, "value": None, "files": [], "newest": 0}


# ---------------------------------------------------------------- 조각 읽기

def classify(text: str) -> Optional[str]:
    """시험말 → 유형. 없으면 None."""
    for kind, pat in _TYPE_PATTERNS:
        if pat.search(text):
            return kind
    return None


def _plain(line: str) -> str:
    """시험일과 상관없는 시험말을 지운 줄 — 길이는 그대로 둔다(날짜와 시각의 자리를 원문에서 그대로 쓴다)."""
    for pat in (_OFF, _NO_SOME):
        line = pat.sub(lambda m: " " * len(m.group()), line)
    return _PASSING.sub(lambda m: m.group() if m["then"] and _DAY_BEFORE.search(line[:m.start()]) else " " * len(m.group()), line)


def _no_deadlines(line: str) -> str:
    """제출·마감·신청을 말하는 마디를 지운 줄 — '결과 발표는 12월 3일이고 보고서는 12월 10일까지 제출합니다' 에서 발표만 남긴다.
    시험말과 숫자가 함께 남는 마디가 없으면 '' — 통째로 건너뛸 줄이다."""
    if not _DEADLINE_LINE.search(line):
        return line
    cuts = [0, *(m.end() for m in _CLAUSE.finditer(line)), len(line)]
    parts = [line[a:b] for a, b in zip(cuts, cuts[1:])]
    kept = [p for p in parts if not _DEADLINE_LINE.search(p)]
    return " ".join(kept) if any(_WORDS.search(p) and re.search(r"\d", p) for p in kept) else ""


def off_in(title: str, body: str) -> dict[str, str]:
    """이 글이 보지 않는다고 한 중간·기말 {유형: 그 줄} — '중간고사 취소' · '기말고사는 과제로 대체합니다' (2026-12-31).
    '시험은 보지 않습니다' 라고만 했으면 제목이 말한 시험이다. 일부 학생·그날만·추가 시험 이야기는 학기의 시험을 없앤 것이 아니다."""
    out: dict[str, str] = {}
    for line in (title, *body.splitlines()):
        for m in _OFF.finditer(line):
            named, before = m["a"] or m["b"], line[:m.start()]
            if _OFF_FOR_SOME.search(before) or (not named and _OFF_OTHER_EXAM.search(before)):
                continue
            kind = {"중간": "midterm", "기말": "final"}.get(named) or classify(title)
            if kind in C.SINGLETON_TYPES:
                out.setdefault(kind, line.strip()[:200])
    return out


def _names(title: str, body: str) -> Optional[str]:
    """이 글이 알리는 시험의 유형 — 날짜를 못 찾았을 때 그래도 알려 줄 글인가. 제목이 말하거나, 본문이 '중간고사는 대면으로 진행합니다'
    처럼 알리는 말로 적은 것만 — '시험공부 화이팅' · '중간고사 30%' 같은 글까지 띄우면 아무도 안 본다."""
    def kind(line: str) -> Optional[str]:
        return classify(_plain(line)) or next(
            (t for t, pat in _ENGLISH if pat.search(line) and not _ENGLISH_NOT.search(line)), None)

    return kind(title) or next((t for l in body.splitlines() if "%" not in l and _TELLS.search(l) and
                                (t := kind(l)) not in (None, "presentation") and (t != "etc" or _SOME_RE.search(l))), None)


class About(date):
    """언제 올라왔는지 확실하지 않은 글의 '그 무렵' — 적힌 월·일의 해를 고를 때만 쓴다. '내일' · '17일(목)'은 이 날로 풀지 않는다."""


def _mk(m: int, d: int, posted: date, year: Optional[int] = None) -> Optional[date]:
    """연도가 없는 월·일 → 작성일에 가장 가까운 해 (12월에 쓴 '1월 5일'은 다음 해). 연도를 적었으면 그대로."""
    try:
        cands = [date(y, m, d) for y in ([year] if year else (posted.year - 1, posted.year, posted.year + 1))]
    except ValueError:
        return None
    return min(cands, key=lambda x: abs((x - posted).days))


def _dot_is_date(text: str, m: re.Match) -> bool:
    """점·줄표로 적은 월·일이 날짜인가 — '12.17(목)' · '12.17 10:00' · '기말고사(12.17)' · '일시: 12. 17.' (2026-12-31)"""
    rest = text[m.end():]
    if re.match(rf"\s*{_DAY}", rest):
        return True
    return m.group(2) == "." and bool(
        _WHEN_LABEL.search(text[:m.start()]) or re.match(rf"\s*(?:{_CLOCK}|에\s*(?:봅니다|봄|봐|치|실시|시행|진행))", rest)
        or (text[:m.start()].rstrip()[-1:] in tuple("(（") and rest.lstrip()[:1] in tuple(")）")))


def _spans(text: str, posted: date) -> tuple[list[tuple[int, int, date]], int]:
    """한 구절의 날짜들 — (시작, 끝, 날짜)를 적힌 순서대로 + 상대 표현으로 찾았는지(1 '다음 주 목요일' · 2 요일만).
    명시 날짜가 있으면 상대 표현은 보지 않는다."""
    out: list[tuple[int, int, date]] = []
    used = [False] * len(text)
    bad = False                                              # 날짜 모양인데 없는 날 — 옆의 요일로 대신 잡지 않는다

    def take(s: int, e: int, mm: int, dd: int, year: Optional[int] = None) -> None:
        nonlocal bad
        if any(used[s:e]) or not (1 <= mm <= 12 and 1 <= dd <= 31):
            return
        used[s:e] = [True] * (e - s)
        d = _mk(mm, dd, posted, year)
        bad = bad or d is None
        if d:
            out.append((s, e, d))

    for m in _KO_RANGE.finditer(text):                       # '10월 21일~22일' → 앞뒤 둘 다 후보
        mid = text.index("일", m.end(2)) + 1
        take(m.start(), mid, int(m.group(1)), int(m.group(2)))
        take(m.start(3) if m.group(3) else m.start(4), m.end(), int(m.group(3) or m.group(1)), int(m.group(4)))
    for m in _KO_DATE.finditer(text):
        take(m.start(), m.end(), int(m.group(2)), int(m.group(3)), int(m.group(1)) if m.group(1) else None)
    for m in _YMD.finditer(text):
        year = int(m.group(1)) + (0 if len(m.group(1)) == 4 else 2000)
        if len(m.group(1)) == 4 or abs(year - posted.year) <= 1:                 # '26.12.17'
            take(m.start(), m.end(), int(m.group(2)), int(m.group(3)), year)
    for m in _NUM_DATE.finditer(text):
        take(m.start(), m.end(), int(m.group(1)), int(m.group(2)))
    for m in _DOT_DATE.finditer(text):
        if _dot_is_date(text, m):
            take(m.start(), m.end(), int(m.group(1)), int(m.group(3)))
    for m in _DAY_LATER.finditer(text) if out else ():        # '12월 15일이 아닌 17일(목)로' — 달은 바로 앞에서 말한 달이다
        last = max((x for x in out if x[1] <= m.start()), default=None)
        d = _mk(last[2].month, int(m.group(1)), posted, last[2].year) if last and 1 <= int(m.group(1)) <= 31 else None
        if d and (_WD[d.weekday()] == m.group(2) if m.group(2) else d > last[2]):
            take(m.start(1), m.end(), d.month, d.day, d.year)
    if out or bad or isinstance(posted, About):
        return sorted(out), 0
    for m in _DAY_ONLY.finditer(text):                       # '17일(목)' — 요일이 맞는 이번 달이나 다음 달
        bad = True
        first = posted.replace(day=1)
        for month in (first, (first + timedelta(days=31)).replace(day=1)):
            d = _mk(month.month, int(m.group(1)), posted, month.year) if 1 <= int(m.group(1)) <= 31 else None
            if d and d >= posted and _WD[d.weekday()] == m.group(2):
                out.append((m.start(), m.end(), d))
                break
    if bad:
        return sorted(out), 0
    for m in _REL.finditer(text):
        out.append((m.start(), m.end(), posted + timedelta(days=_REL_DAY[m.group(0)])))
    monday, bare = posted - timedelta(days=posted.weekday()), False
    for m in _WEEKDAY.finditer(text):
        wd = _WD.index(m.group(2))
        which = re.sub(r"\s", "", m.group(1) or "")
        if which in ("매주", "격주"):                         # '매주 목요일 퀴즈' — 하루가 아니다
            continue
        weeks = {"이번주": 0, "금주": 0, "다음주": 7, "차주": 7, "다다음주": 14}.get(which)
        bare = bare or weeks is None
        out.append((m.start(), m.end(), monday + timedelta(days=weeks + wd) if weeks is not None
                    else posted + timedelta(days=(wd - posted.weekday()) % 7)))      # 그냥 '목요일' — 작성일 이후 첫 그 요일
    return sorted(out), (2 if bare else 1) if out else 0


def dates_in(text: str, posted: date) -> tuple[list[date], bool]:
    """한 구절의 날짜들 + 상대 표현으로 찾았는지."""
    spans, relative = _spans(text, posted)
    return sorted({d for _, _, d in spans}), bool(relative)


def _exam_days(text: str, spans: list[tuple[int, int, date]]) -> list[dict]:
    """한 줄의 날짜 가운데 시험일일 수 있는 것 — 다른 일의 날짜 · 바뀌기 전 날짜를 뺀다 (2026-12-31, 머리말 3·4).

    [{date, word: 그 날짜의 시험말, near: 그 말이 바로 붙어 있나, clock: (시작, 끝) 시각, range: 기간의 'first'|'last'|'', until: '…까지'}]"""
    n = len(spans)
    ends = [0] + [e for _, e, _ in spans]
    starts = [s for s, _, _ in spans] + [len(text)]
    after = [text[ends[i + 1]:starts[i + 1]] for i in range(n)]
    renamed = {i for i in range(n) if _TO_NEW.match(after[i])} if _SAYS_MOVED.search(text) else set()
    word = [""] * n                                          # '중간고사 10/21, 기말고사 12/16' — 시험말은 가까운 날짜의 것이다
    for m in _WORDS.finditer(text):
        i = sum(s < m.start() for s in starts[:n])
        if i and not word[i - 1] and (i == n or not (_LEADS.fullmatch(text[m.end():starts[i]])
                                                     or re.search(r"[,，;/·]|[고며]\s|다\.", text[ends[i]:m.start()]))):
            i -= 1                                           # '12월 17일 기말고사, …' — 앞의 날짜다
        if i < n:
            word[i] += " " + m.group()
    near = [bool(w) for w in word]
    for i in range(1, n):                                    # '중간고사 10월 21일, 28일 …' — 뒤의 날짜는 앞의 시험말을 물려받는다
        word[i] = word[i] or word[i - 1]
    for i in range(n - 2, -1, -1):                           # '10월 21일 또는 22일 중간고사' — 나란히 적은 앞의 날짜도
        if not word[i] and (_LIST.fullmatch(after[i]) or _RANGE.fullmatch(after[i])):
            word[i] = word[i + 1]
    between = [text[ends[i]:starts[i]] for i in range(n)]
    other = [bool((_OTHER_BEFORE.search(between[i]) and not _SAME_DAY_BEFORE.search(between[i])) or _OTHER_AFTER.match(after[i]))
             and not _SAME_DAY_AFTER.match(after[i]) for i in range(n)]
    for i, j in [*((i, i + 1) for i in range(n - 1)), *((i + 1, i) for i in range(n - 2, -1, -1))]:
        if other[i] and _RANGE.fullmatch(after[min(i, j)]):  # '강의평가 기간: 12월 7일 ~ 12월 18일' — 기간은 둘 다 뺀다
            other[j] = True
    out, left = [], text                                     # left = 뺀 날짜의 시각까지 지운 줄
    for i, (s, _, d) in enumerate(spans):
        if (other[i] or _WAS_BEFORE.search(between[i]) or _WAS_AFTER.match(after[i]) or (i + 1 < n and _ARROW.search(after[i]))
                or (n > 1 and _WAS_PLANNED.match(text[ends[i + 1]:])) or (renamed and i not in renamed) or (not word[i] and any(word))):
            left = left[:s] + " " * (starts[i + 1] - s) + left[starts[i + 1]:]
            continue
        rng = "first" if i + 1 < n and _RANGE.fullmatch(after[i]) else "last" if i and _RANGE.fullmatch(after[i - 1]) else ""
        out.append({"date": d, "word": word[i], "near": near[i], "clock": times_in(after[i]), "range": rng,
                    "until": bool(_UNTIL.match(after[i]))})
    clock = times_in(left)                                   # '오후 3시, 10월 22일' · '10월 21일, 10월 28일 15:00'
    for x in out:
        if not x["clock"][0] and not x["range"]:
            x["clock"] = clock
    return out


def times_in(text: str) -> tuple[str, str]:
    """한 줄의 (시작, 끝) 시각. 못 찾으면 ('', '') — 시각 없이 저장하고 '시각 미정'으로 보여 준다 (F5 8절).

    '오후 3시부터 4시까지' → 15:00 · 16:00 (뒤의 시각은 앞의 오전/오후를 물려받는다)
    오전·오후 표시가 없는 1~7시는 **오후로 본다** (대학 공지에서 '3시'는 15시다). 8시 이상은 그대로.
    '3:00' 도 같다 (2026-12-31 — '오후 3:00' 까지 03:00 으로 읽었다). '07:30' · '15:00' 처럼 24시간으로 적은 것은 그대로.
    """
    text = _CLOCK_WAS.sub(" ", " ".join(text.split()))         # 지운 날짜 자리의 긴 빈칸에서 아래 식이 몇 초씩 멈췄다
    found: list[tuple[int, int, int, Optional[str]]] = []      # (위치, 시, 분, 오전/오후 또는 'exact')
    spans: list[tuple[int, int]] = []

    def meridiem(word: Optional[str]) -> Optional[str]:
        w = (word or "").lower()
        return "pm" if w in _PM_WORDS else "am" if w in _AM_WORDS else None

    for m in _HHMM.finditer(text):
        exact = "exact" if not 1 <= int(m.group(2)) <= (7 if len(m.group(2)) == 1 else 6) else None
        found.append((m.start(), int(m.group(2)), int(m.group(3)), meridiem(m.group(1) or m.group(4)) or exact))
        spans.append((m.start(), m.end()))
    for m in _KO_TIME.finditer(text):
        if any(m.start() < e and s < m.end() for s, e in spans):               # '14:00 시' 같은 겹침
            continue
        if m.group(2):                                         # '10~12시' — 앞의 숫자가 시작이다
            found.append((m.start(2), int(m.group(2)), 0, meridiem(m.group(1))))
        found.append((m.start(4), int(m.group(4)), 30 if m.group(6) else int(m.group(5) or 0),
                      meridiem(m.group(3) or (None if m.group(2) else m.group(1)))))
    if not found:
        return "", ""
    found.sort(key=lambda f: f[0])
    out: list[str] = []
    carried: Optional[str] = None
    for _, h, mi, mer in found[:2]:
        if mer == "exact":
            pass
        else:
            if mer:
                carried = mer
            elif carried:
                mer = carried
            if mer == "pm" and h < 12:
                h += 12
            elif mer == "am" and h == 12:
                h = 0
            elif mer is None and 1 <= h <= 7:
                h += 12                                        # '3시' → 15:00
        if not 0 <= h <= 23 or not 0 <= mi <= 59:
            continue
        out.append(f"{h:02d}:{mi:02d}")
    if len(out) > 1 and out[1] <= out[0] and 0 < int(out[1][:2]) + 12 - int(out[0][:2]) <= 5:
        out[1] = f"{int(out[1][:2]) + 12:02d}{out[1][2:]}"     # '오전 11시부터 1시까지' → 13:00 (다섯 시간이 넘으면 끝 시각이 아니다)
    start = out[0] if out else ""
    end = out[1] if len(out) > 1 and out[1] > out[0] else ""
    return start, end


def place_in(line: str) -> str:
    """장소. 이름표(`위치:`)가 있으면 그 뒤, 없으면 강의실 번호(`공7-223`)."""
    if m := _PLACE_LABEL.search(line):
        value = _PAREN.sub(" ", m.group(1))                    # '박물관 시청각실 (미리 파악해두세요!)' → 앞부분만
        value = _PLACE_TAIL.sub("", value.strip(" .·-—:："))
        return re.split(r"[,，/]| 및 ", value)[0].strip()[:80]
    if m := _ROOM.search(line):
        return re.sub(r"\s+", "", m.group(0))[:80]
    return ""


def scope_in(lines: list[str]) -> tuple[list[int], str]:
    """'범위' 줄 → (주차들, 원문 문구). '3~7주차' 는 3·4·5·6·7 로 펼친다 (F5-R06)."""
    weeks: set[int] = set()
    note = ""
    for line in lines:
        if not _SCOPE_LABEL.search(line):
            continue
        text = line.split("범위", 1)[1].lstrip(" :：는은을") if "범위" in line else line
        text = text.strip(" .·-—")
        if text and not note:
            note = text[:200]
        for m in _WEEK_RANGE.finditer(line):
            a, b = int(m.group(1)), int(m.group(2))
            if 1 <= a <= b <= 20:
                weeks.update(range(a, b + 1))
        for m in _WEEK_ONE.finditer(line):
            w = int(m.group(1))
            if 1 <= w <= 20:
                weeks.add(w)
    return sorted(weeks), note


def _present_title(line: str) -> str:
    for name in _PRESENT_NAMES:
        if re.search(name + r"\s*발\s*표", line):
            return f"{name} 발표"
    return "발표"


def _body(md: str) -> tuple[str, str]:
    """F6 수집기가 쓴 .md → (제목, 본문). 머리 목록(과목·게시판·작성자·링크)과 첨부 목록은 뺀다.
    이어진 빈칸은 하나로 줄인다 — 표를 붙여 넣은 글은 빈칸이 수백 개씩 이어지고, 날짜 식들이 그만큼 느려진다 (2026-12-31)."""
    lines = re.sub(r"[^\S\n]+", " ", md).splitlines()
    title = lines[0].lstrip("# ").strip() if lines else ""
    try:
        i = lines.index("## 본문")
        body = "\n".join(lines[i + 1:])
    except ValueError:
        body = "\n".join(l for l in lines[1:] if not l.startswith("- "))
    return title, body


# ---------------------------------------------------------------- 글 하나

def exams_in(title: str, body: str, posted: date,
             no_exam: frozenset = frozenset()) -> tuple[list[dict], list[str]]:
    """글 하나 → (찾은 시험들, 확인이 필요한 이유들). 날짜를 못 찾아도 시험을 말하면 이유를 남긴다.

    no_exam = 이 과목이 **보지 않는다고 해 둔** 시험 유형({'midterm'} · {'final'} · 둘 다, 과목별 시험 설정).
    공지가 그 시험을 말하면 그 날짜는 발표로 잡고, 무슨 시험이라고 했는지는 `saidType` 에 남긴다 (머리말 2026-11-28 의 1).
    줄은 시험일과 상관없는 시험말을 지우고 읽는다(_plain — 머리말 2026-12-31 의 3·6). 근거로 남기는 글은 원문 그대로다."""
    lines = [l for l in (title, *(" ".join(s.split()) for l in body.splitlines() for s in _SENTENCE.split(l))) if l]
    plain = [" ".join(_SCOPE_PART.sub("", _plain(l)).split()) for l in lines]
    turn = frozenset(no_exam) & C.SINGLETON_TYPES
    off = off_in(title, body)

    def kind_of(said: Optional[str]) -> Optional[str]:
        return "presentation" if said in turn else said

    def cand(x: dict, line: str, said: Optional[str], via: str, relative: int) -> dict:
        return {**x, "line": line, "type": kind_of(said), "said": said if said in turn else "",
                "via": via, "relative": relative, "ahead": ahead and via != "keyword"}

    def dated(line: str) -> str:
        """날짜를 읽을 줄 — 부정('발표 일정이 없습니다') · 제출 마감 · 지난 학기는 ''. (범위는 _SCOPE_PART 가 떼어 냈다)"""
        return "" if _NEGATE.search(line) or _NEGATE_FAR.search(line) or _PAST_LINE.search(line) else _no_deadlines(line)

    def named(text: str) -> Optional[str]:
        """시험말의 유형 — 제목이 '중간고사 안내'면 본문의 '시험은 10월 22일' 도 중간고사다 (2026-12-31 — '기타' 시험이 따로 생겼다)."""
        t = classify(text)
        return said_doc if t == "etc" and said_doc in ("midterm", "final", "quiz") and not _SOME_RE.search(text) else t

    # 시험 뒤의 공지(성적·시험지 확인…)는 제목의 시험 이름을 본문 날짜에 물려주지 않는다 — 스스로 시험을 말하는 줄만 읽는다
    after = bool(_AFTER_EXAM.search(title))
    said_doc = None if after else classify(_plain(title))
    # '기말고사 대비 안내' · '기말고사 자료 및 일정' — 제목은 시험을 스쳐 말했지만 본문이 '일시: …' 로 하나를 알리면 그 시험이다(확인을 받는다)
    ahead = bool(not after and not said_doc and not _GATHER.search(title) and any(_DATED.match(l) for l in lines[1:]))
    said_doc = classify(title) if ahead else said_doc
    said_body = said_doc or (None if after else next((t for l in plain if (t := classify(l))), None))
    doc_type = kind_of(said_doc)
    scope_weeks, scope_note = scope_in(lines)

    cands: list[dict] = []
    for i, (line, text) in enumerate(zip(lines, plain)):
        if after and i == 0 and title:
            continue                                            # '10/28 중간발표 점수 공지' — 제목의 날짜는 지난 시험이다
        text = dated(text)
        if not text:
            continue
        line_type = named(text)
        labelled = bool(_WHEN_LABEL.search(text) or _CLOCK_LABEL.search(text))
        if not line_type and not labelled:
            continue
        spans, relative = _spans(text, posted)
        if after and relative:
            continue                                            # '아마 월요일이다보니 시험 초반부 이실텐데' — 날짜가 아니다
        for x in _exam_days(text, spans):
            cands.append(cand(x, line, named(x["word"]) or line_type or said_body, "keyword" if line_type else "label", relative))

    if not cands and said_body:
        spans, relative = _spans(_plain(title), posted)
        for x in _exam_days(_plain(title), spans)[:1]:
            cands.append(cand(x, title, said_body, "title", relative))
    if not cands and said_body:
        seen: list[tuple[dict, str]] = []
        for line, text in zip(lines, map(dated, plain)):
            spans, relative = _spans(text, posted)
            seen += [(x, line) for x in _exam_days(text, spans) if not relative]
        if len({x["date"] for x, _ in seen}) == 1:
            x, line = seen[0]
            cands.append(cand(x, line, said_body, "sole", 0))

    def is_exam_day(c: dict) -> bool:
        if (c["said"] or c["type"]) in off and c["via"] != "keyword":
            return False                                        # 보지 않는다고 한 시험 — 남은 날짜는 과제 마감이다
        if c["type"] in ("quiz", "etc"):
            return c["range"] != "first"                        # 며칠 열어 두는 퀴즈는 마지막 날 하나로
        return bool(c["range"]) or not c["until"]               # '기말고사 … 12월 10일까지' 는 마감이다

    cands = [c for c in cands if c["type"] and is_exam_day(c) and
             C.EXAM_MIN_DAYS_AHEAD <= (c["date"] - posted).days <= C.EXAM_MAX_DAYS_AHEAD]
    if not cands:
        hints = []
        if not after and not off and not _NEGATE.search(title) and _names(title, body):
            hints.append("시험·발표를 말하는 공지인데 날짜를 찾지 못했습니다")
        return [], hints

    # 중간·기말은 과목마다 하나다 → 후보가 여럿이면 가장 그럴듯한 하나만 남기고 신뢰도를 깎는다
    out: list[dict] = []
    hints: list[str] = []
    by_type: dict[str, list[dict]] = {}
    for c in cands:
        by_type.setdefault(c["type"], []).append(c)
    for kind, group in by_type.items():
        many = len({c["date"] for c in group}) > 1
        picks = [_best(group)] if kind in C.SINGLETON_TYPES and many else _dedup(group)
        if kind in C.SINGLETON_TYPES and many:
            hints.append(f"{C.type_label(kind)} 날짜 후보가 여럿입니다 — "
                         + ", ".join(sorted({c['date'].isoformat() for c in group})))
        for c in picks:
            out.append(_build(c, kind, many, doc_type, scope_weeks, scope_note, lines, posted))
    # 날짜가 바뀌었다고 말하는 글인가 · '시간과 장소는 그대로' 인가 — 이미 아는 시험을 옮길 때 본다 (service._settle)
    moved = bool(_SAYS_MOVED.search(title)) and bool(said_doc or not re.search(rf"{_OTHER}|수업|강의", title))
    same = any(_SAME.search(l) for l in lines)
    for x in out:
        x.update(moved=moved or bool(_SAYS_MOVED.search(x["quote"])), same=same)
    out.sort(key=lambda x: (x["date"], x["type"]))
    return out, hints


_VIA_ORDER = {"keyword": 0, "label": 1, "title": 2, "sole": 3}


def _best(group: list[dict]) -> dict:
    """후보가 여럿일 때 하나 — 찾은 방법이 확실한 것, 시험말이 바로 붙은 것, 같으면 이른 날짜."""
    return sorted(group, key=lambda c: (_VIA_ORDER[c["via"]], not c["near"], c["date"]))[0]


def _rank(c: dict) -> tuple:
    """같은 날짜의 후보 중 무엇을 남길까 — 원래 그 유형을 말한 줄이 먼저(발표로 바꿔 잡은 줄보다), 그다음 찾은 방법."""
    return bool(c.get("said")), _VIA_ORDER[c["via"]]


def _dedup(group: list[dict]) -> list[dict]:
    seen: dict[date, dict] = {}
    for c in group:
        cur = seen.get(c["date"])
        if cur is None or _rank(c) < _rank(cur):
            seen[c["date"]] = c
    return [seen[d] for d in sorted(seen)]


# 시험이 없는 과목에서 그 시험 자리에 하는 발표의 이름 — 줄에서 발표 이름('최종 발표')을 못 찾았을 때
_PRESENT_FOR = {"midterm": "중간 발표", "final": "기말 발표"}


def _build(c: dict, kind: str, many: bool, doc_type: Optional[str], scope_weeks: list[int],
           scope_note: str, lines: list[str], posted: date) -> dict:
    start, end = c["clock"]
    place = place_in(c["line"])
    if not place:                                              # 시각·장소는 다른 줄에 따로 있는 경우가 많다
        for line in lines:
            if _PLACE_LABEL.search(line) and (p := place_in(line)):
                place = p
                break
    said = c.get("said") or ""                                 # 공지가 말한 유형 — 발표로 바꿔 잡았을 때만
    if not start and not c["range"]:
        nxt = lines.index(c["line"]) + 1                       # '일시: 10월 19일 월요일' 다음 줄의 '09:20 - 10:40'
        if nxt < len(lines) and re.match(rf"\W*{_CLOCK}", lines[nxt]):
            start, end = times_in(lines[nxt])
        for line in lines if not start else []:
            days, relative = dates_in(line, posted)
            if (days and not relative and c["date"] not in days) or (_OTHER_RE.search(line) and not classify(_plain(line))):
                continue                                       # 다른 날의 시각 · 질의응답의 시각 (2026-12-31)
            if _WHEN_LABEL.search(line) or _CLOCK_LABEL.search(line) or classify(line) in (kind, said):
                start, end = times_in(line)
                if start:
                    break
    some = next((m for t in (c["word"], c["line"], lines[0]) if (m := _SOME_RE.search(t))), None) if kind == "etc" else None

    conf = 1.0
    if c["ahead"]:
        conf -= 0.25                                           # '기말고사 대비 안내' 의 '일시: …' — 시험일이 맞는지 묻는다
    if doc_type != kind:
        conf -= 0.15                                           # 제목이 아니라 본문에서 유형을 알았다
    conf -= {"keyword": 0.0, "label": 0.05, "title": 0.10, "sole": 0.20}[c["via"]]
    conf -= {0: 0.0, 1: 0.20, 2: 0.30}[c["relative"]]
    if many and kind in C.SINGLETON_TYPES:
        conf -= 0.25
    if some:
        conf -= 0.30                                           # 추가시험·재시험 — 나도 보는 시험인지는 사용자가 안다
    if not start:
        conf -= 0.10
    if not place:
        conf -= 0.05
    if not scope_weeks and not scope_note:
        conf -= 0.05
    conf = round(max(0.2, min(1.0, conf)), 2)

    title = C.type_label(kind)
    if kind == "presentation":
        title = _present_title(c["line"])
        if title == "발표" and said:
            title = _PRESENT_FOR.get(said, title)              # '기말고사: 12월 17일' → 기말 발표
    if some:
        title = re.sub(r"\s+", "", some.group())               # '추가시험' · '재시험' — '기타' 로는 무슨 시험인지 모른다
    return {
        "type": kind,
        "saidType": said,
        "title": title,
        "date": c["date"].isoformat(),
        "time": start, "endTime": end, "place": place,
        "scopeWeeks": scope_weeks, "scopeNote": scope_note,
        "confidence": conf,
        "status": "confirmed" if conf >= C.REVIEW_BELOW else "review",
        "quote": c["line"][:200],
        "via": c["via"],
    }


# ---------------------------------------------------------------- 전체

def _written(key: str, date_text: str, path: str, about: str = "") -> tuple[Optional[date], str]:
    """(작성일, 글의 순서) — 같은 날 올라온 원래 공지와 정정은 시각, 그다음 글 번호로 가른다 (2026-12-31).
    작성일: manifest 의 date 는 ':\\r\\n\\t\\t\\t\\t2026-09-6 21:30' 처럼 오고 **0 이 없는 날짜**도 있다. 없으면 그 무렵(about)."""
    m = _POSTED.search(date_text)
    kind = date if m or not about else About
    m = m or _POSTED.search(about) or _POSTED.search(Path(path).name)
    try:
        day = kind(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    except ValueError:
        day = None
    if not day:
        return None, ""
    number = key.rsplit(":", 1)[-1]
    return day, f"{day.isoformat()} {int(m.group(4) or 0):02d}:{m.group(5) or '00'} {number if number.isdigit() else 0:0>12}"


def _newest(paths: list[Path]) -> int:
    """글(.md) 가운데 가장 나중에 쓰인 때 — manifest 는 그대로인데 글만 다시 쓰인 것도 알아채게."""
    out = 0
    for p in paths:
        try:
            out = max(out, p.stat().st_mtime_ns)
        except OSError:
            continue
    return out


def load(manifest: Optional[Path] = None, root: Optional[Path] = None,
         today: Optional[date] = None, no_exam: Optional[dict] = None) -> dict:
    """{available, stamp, posts, read: {글 key: 제목+본문 지문}, text: {글 key: 제목+본문 — 빈칸은 하나로},
     byCourse: {과목 id: {'exams': [...], 'hints': [...], 'off': [...]}}}

    글은 **올라온 순서대로** 읽는다(order) — manifest 는 e클래스 목록 순서라 최신이 먼저다.
    off = 보지 않는다고 한 시험들(off_in) — 같은 글이 그 시험의 날짜를 말하면 그 날짜가 이긴다.
    no_exam = {과목 id: 보지 않는다고 해 둔 시험 유형들} — 그 과목의 공지가 그 시험을 말하면 발표로 읽는다 (exams_in)."""
    manifest = Path(manifest or C.ECLASS_MANIFEST)
    root = Path(root or C.ECLASS_ROOT)
    today = today or date.today()
    off = {str(k): frozenset(v) for k, v in (no_exam or {}).items() if v}
    try:
        st = manifest.stat()
    except OSError:
        return {"available": False, "stamp": None, "posts": 0, "byCourse": {}}
    key = (str(manifest), st.st_mtime_ns, st.st_size, today.isoformat(),
           tuple(sorted((k, tuple(sorted(v))) for k, v in off.items())))
    if _cache["key"] == key and _cache["newest"] == _newest(_cache["files"]):
        return _cache["value"]
    try:
        posts = (json.loads(manifest.read_text(encoding="utf-8")) or {}).get("posts") or {}
    except (OSError, ValueError):
        return {"available": False, "stamp": None, "posts": 0, "byCourse": {}}

    by: dict[str, dict] = {}
    count = 0
    read: dict[str, str] = {}
    texts: dict[str, str] = {}
    files = [root / str(p.get("path") or "").replace("\\", "/") for p in posts.values()]
    newest = _newest(files)
    rows = [(*_written(str(k), str(p.get("date") or ""), str(p.get("path") or ""), str(p.get("about") or "")), str(k), p, path)
            for (k, p), path in zip(posts.items(), files)]
    for posted, order, pkey, p, path in sorted((r for r in rows if r[0]), key=lambda r: r[1]):
        cid = str(p.get("course_id") or "")
        if not cid or (today - posted).days > C.NOTICE_LOOKBACK_DAYS:
            continue
        title = str(p.get("title") or "")
        body = ""
        try:
            title, body = _body(path.read_text(encoding="utf-8"))
            read[pkey] = hashlib.sha1(f"{title}\n{body}".encode()).hexdigest()[:16]
            texts[pkey] = " ".join(f"{title}\n{body}".split())
        except (OSError, ValueError):
            pass                                               # 본문 파일이 없으면 제목만으로 본다
        if not _ANY_TYPE.search(title + "\n" + body):
            continue
        count += 1
        no = off.get(cid, frozenset())
        found, hints = exams_in(title, body, posted, no)
        slot = by.setdefault(cid, {"exams": [], "hints": [], "off": []})
        src = {"noticeKey": pkey, "noticeUrl": str(p.get("url") or ""), "postedAt": posted.isoformat(), "about": isinstance(posted, About),
               "board": str(p.get("activity") or ""), "noticeTitle": title,
               "course": str(p.get("course") or ""), "order": order}
        for kind, quote in off_in(title, body).items():
            if kind not in no and kind not in {e["type"] for e in found}:
                slot["off"].append({**src, "type": kind, "quote": quote})
        for why in hints:                                      # missing = 날짜를 못 찾은 시험 (후보가 여럿인 것은 확인 필요로 이미 떠 있다)
            slot["hints"].append({**src, "why": why, "missing": "" if found else _names(title, body)})
        for e in found:
            slot["exams"].append({**e, **src, "courseId": cid,
                                  "evidence": [{"quote": e.pop("quote"), "url": src["noticeUrl"]}]})
    # 마이크로초까지 — 같은 밀리초 안에 두 번 쓰이면 도장이 같아 화면이 다시 부르지 않았다
    value = {"available": True, "posts": count, "read": read, "text": texts,
             "stamp": datetime.fromtimestamp(max(st.st_mtime_ns, newest) / 1e9).isoformat(timespec="microseconds"),
             "byCourse": by}
    _cache.update(key=key, value=value, files=files, newest=newest)
    return value


__all__ = ["load", "exams_in", "off_in", "classify", "dates_in", "times_in", "place_in", "scope_in"]
