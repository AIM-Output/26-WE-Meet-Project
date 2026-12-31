"""e클래스 과목 공지에서 휴강·종강 찾기 — 표준 라이브러리만. F6 e클래스 수집이 모은 글을 읽기만 한다.

원천: F6_Eclass_agent/data/manifest.json 의 posts(과목 id · 게시판 · 작성일 · .md 경로)와 그 .md(제목 + 본문).
      F6 는 교수·조교가 쓴 글과, 이름에 공지를 적은 게시판('11월 5일 휴강 안내')을 모은다(F6_Eclass_agent/eclass/boards.py).
      게시판을 만든 날은 e클래스가 알려 주지 않아 그 무렵(about)만 아는 것이 있다 → '내일 휴강'처럼 올라온 날을 알아야 풀리는 말은
      날짜로 바꾸지 않고 '확인 필요'로 남긴다(About).

① 휴강 (2026-09-29 수정 ③) — '휴강'이라는 말 하나하나에 붙은 날짜를 찾는다 (2026-09-28 실제 공지 4건으로 맞춤)
    '9월 17일 목요일 휴강'              → 9/17
    '오늘 수업 휴강(9/16)'              → 9/16 (날짜가 있으면 그것, '오늘'은 작성일)
    '금일 수업은 휴강하겠습니다'         → 작성일
    '다음 주 화요일 휴강' · '이번 주 휴강' → 작성일 기준 그 요일 / 그 주 전체
    '9월 16일~18일 휴강'                → 기간 (14일까지)
    '10월 26일 / 28일 휴강' · '이번주 13, 15일은 휴강' → 10/26·10/28 · 그 주의 13·15일 (2026-11-27 점검 — 일만 이어 쓴 날)
    '09월 23일: 팀별 활동 (수업 없음)'   → 9/23 ('휴강' 말 없이 수업이 없다고 한 날, 날짜가 있을 때만 · 대면/온라인 바꿈은 아님)
    '10월 26일 휴강하고, 11월 2일에 보강' → 10/26 만. 한 문장에 날짜가 여럿이면 '휴강'에 붙은 것만 쓴다 — 보강하는 날 · 과제 마감 ·
      '10월 28일 정상 수업' · 시험 날은 휴강이 아니다 (2026-12-31 — 예전엔 줄에 든 날짜를 모두 휴강으로 봤다)
    '10월 5일 휴강에 대한 보강을 10월 31일에' · '휴강한 수업은 10월 26일에 보강' → 지난 휴강 이야기: 바로 앞에 붙은 날(10/5)만
    '휴강이 아닙니다' · '휴강 없이 정상 수업' · '10월 28일 휴강은 취소되었습니다' → 휴강이 아니고, 앞선 공지가 건 그날의 휴강도
      무른다. 날짜 없이 '휴강은 취소되었습니다'면 바로 앞 휴강 공지의 남은 날을 무른다 (2026-12-31, load)
  '휴강'에 붙은 날짜가 없으면 같은 줄의 앞 문장이나 제목의 날짜를 쓴다. 그래도 없으면 '확인 필요'(hints)로 화면에 링크만 띄운다.
  찾은 날짜가 그 과목의 수업일이 아니면 sessions.build 가 버린다(수업일에만 휴강을 건다).

② 종강 (2026-11-27 추가) — 학사일정보다 일찍 끝나는 과목. **마지막 수업 날**을 찾고, 그 뒤 회차는 모두 휴강이 된다
   (sessions.build · service.early_end). 구절(문장)마다 날짜 표현을 자리표 ⟨n⟩ 으로 바꾼 뒤 '날짜 ↔ 종강 말' 짝을 찾는다.
    '12월 9일(수) 수업을 끝으로 종강합니다' · '12/9 종강'      → 12/9
    '종강일: 12월 9일' · '종강은 12/9' · '종강이 12월 16일로 연기' → 12/9 · 12/16
    '12월 15일 기말고사를 끝으로 종강'                        → 12/15
    '기말고사를 끝으로 종강합니다' + 다른 줄 '기말고사: 12월 15일' → 12/15 (같은 글의 기말 날짜)
    '12월 9일이 마지막 수업입니다' · '마지막 수업은 12월 9일'     → 12/9
    '수업은 12월 9일까지 진행합니다'                          → 12/9
    '기말고사(12/15) 이후 수업은 없습니다'                     → 12/15
    '12월 14일부터 수업이 없습니다' · '…부터 남은 수업은 모두 휴강' → 12/13 (그날부터 없음)
    '오늘 수업으로 종강' · '이번 주 수업을 끝으로' · '14주차 수업을 끝으로 종강' → 작성일 · 그 주 일요일 · 학기 14주차 일요일
    '종강했습니다' · '남은 수업은 모두 휴강합니다'(날짜 없이)       → 작성일
    '조기 종강은 취소되었습니다' · '종강하지 않습니다'            → 앞선 종강 공지를 무른다(cancel)
  건너뛰는 것: 종강파티·종강총회 · '지난 마지막 수업에서 말씀드린' · '종강 후 성적 공개는 12월 28일'(종강 뒤에 딸린 날짜) ·
              '이후 대면 수업은 없습니다'(대면·온라인 이야기) · '12월 9일부터 2주간 수업이 없습니다'(잠깐 쉬는 것)
  제목에 '종강'이 있는데 날짜를 못 찾으면 '확인 필요'(hints, kind=end)로 링크만 띄운다.
  학기 범위 · 주차 → 날짜 · 여러 공지 중 무엇을 쓸지 · '너무 이른 종강' 확인은 학기를 아는 service.early_end 가 한다.

결과는 manifest 가 바뀔 때만 다시 읽는다(수정 시각·크기로 캐시).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from . import config as C

_CANCEL = re.compile(r"휴\s*강")
_YEAR = r"(?:(?<!\d)(?:20)?\d{2}\s*년\s*)?"                     # '2026년 10월 26일'의 해 — 날짜에 넣지 않으면 '휴강일: 2026년 ⟨날짜⟩'에서 끊긴다
# 휴강을 읽을 때는 '10월 26일부터 28일까지'도 기간이다. 종강을 읽을 때는 아니다 — '비대면 수업은 11월 23일부터 12월 11일까지'의 첫날이
# 마지막 수업 날이 되어 그 뒤가 모두 휴강이 됐다 (2026-12-31)
_KO_RANGE, _KO_SINCE = (re.compile(_YEAR + r"(\d{1,2})\s*월\s*(\d{1,2})\s*일(?:\s*\([월화수목금토일]\))?\s*" + between
                                   + r"\s*(?:(\d{1,2})\s*월\s*)?(\d{1,2})\s*일(?!\s*간)") for between in (r"[~\-–]", r"(?:[~\-–]|부터)"))
_KO_DATE = re.compile(_YEAR + r"(\d{1,2})\s*월\s*(\d{1,2})\s*일")
# '10월 26일 / 28일' · '9월 16일, 17일' · '12월 8일(화)과 10일(목)' — 뒤에 일만 이어 쓴 날은 앞의 달 (2026-11-27 점검:
# 운영체제·컴퓨터네트워크 공지 '10월 26일 / 28일 수업은 제 출장으로 인해 휴강입니다'에서 28일을 놓쳤다)
_KO_LIST = re.compile(_YEAR + r"(\d{1,2})\s*월\s*(\d{1,2})\s*일(?:\s*\([월화수목금토일]\))?"
                      r"((?:\s*(?:[/,·]|과|와|및|그리고)\s*(?:\d{1,2}\s*월\s*)?\d{1,2}\s*일(?:\s*\([월화수목금토일]\))?)+)")
_LIST_DAY = re.compile(r"(?:(\d{1,2})\s*월\s*)?(\d{1,2})\s*일")
# '이번주 13, 15일은 휴강' — 주를 말하고 일만 적은 날 (2026-11-27 점검: 오픈소스소프트웨어 공지. 예전엔 그 주 전체로 잡았다)
_WEEK_DAYS = re.compile(r"(이번\s*주|금주|다음\s*주|차주)\s*((?:\d{1,2}\s*일?\s*(?:\([월화수목금토일]\))?\s*(?:[,/·]|과|와|및)\s*)*\d{1,2})"
                        r"\s*일")
# '09월 23일: 팀별 활동 (수업 없음)' — '휴강'이라는 말 없이 수업이 없다고 한 날 (2026-11-27 점검: 산학협력프로젝트 공지).
# 대면·온라인 바꿈('대면 수업 없음 — 녹화 강의로 대체')과 '…부터/이후 수업 없음'(종강, ②)은 뺀다
_NO_CLASS = re.compile(r"(?<![가-힣])수업\s*(?:이|은|는)?\s*없(?:음|습니다|어요|다|으며|고)")
_NO_CLASS_SKIP = re.compile(r"대면|온라인|오프라인|실시간|녹화|동영상|원격|대체|이후|부터|없이")
_NUM_RANGE = re.compile(r"(?<![\d.:])(\d{1,2})\s*[/.]\s*(\d{1,2})\s*[~\-–]\s*(\d{1,2})\s*[/.]\s*(\d{1,2})(?![\d:])")
_NUM_DATE = re.compile(r"(?<![\d.:/])(\d{1,2})\s*[/.]\s*(\d{1,2})(?![\d.:/]|\s*(?:학점|점|%|시간|교시))")
# 연도까지 적은 날 '2026-10-26' · '2026.10.26' · '2026. 10. 26.' 과 점으로 끝나는 날 '10. 26.(월)' (2026-12-31 — 예전엔 못 읽어
# '확인 필요'만 떴다). 뒤의 것은 '2. 1. 과제' 같은 번호와 헷갈리지 않게 요일이나 수업·휴강이 바로 이어질 때만
_FULL_DATE = re.compile(r"(?<![\d.:/\-])(20\d{2})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})(?!\d)\.?")
# 공문서처럼 해를 두 자리로 적은 날 — 요일이 붙었을 때만 ('26. 10. 26.(월) — 세 숫자를 다른 뜻으로 적은 것과 가르려고)
_SHORT_YEAR = re.compile(r"(?<![\d.:/\-])['’‘]?(2\d)\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})(?!\d)\.?(?=\s*\(\s*[월화수목금토일]\s*\))")
# '10월 21일은 중간고사, 26일은 휴강' · '10월 26일~30일 정상 수업 (단, 28일 휴강)' — 앞에서 말한 달의 다른 날. 휴강을 읽을 때만 달을 붙인다
_BARE_DAY = re.compile(r"(\d{1,2})\s*(?:월\s*\d{1,2}\s*일|/\s*\d{1,2}(?!\d))|(?<![\d월.:/~\-])(?<![\d월]\s)(?<!\d,)(?<!\d,\s)\d{1,2}\s*일"
                       r"(?=\s*(?:\(\s*[월화수목금토일]|[월화수목금토일]\s*요일|은|는|에|수업|강의|휴\s*강))")
_DOT_DATE = re.compile(r"(?<![\d.:/])(\d{1,2})\s*\.\s*(\d{1,2})\s*\.\s*(?=\(\s*[월화수목금토일]\s*\)|[월화수목금토일]\s*요일|수업|강의|휴\s*강)")
_REL_DAY = {"오늘": 0, "금일": 0, "내일": 1, "명일": 1, "모레": 2}
_REL = re.compile(r"오늘|금일|내일|명일|모레")
_WEEKDAY = re.compile(r"(이번\s*주|금주|다음\s*주|차주)?\s*([월화수목금토일])\s*요일")
_WEEK = re.compile(r"(이번\s*주|금주|다음\s*주|차주)(?!\s*[월화수목금토일]\s*요일)")
_WEEKNUM = re.compile(r"(?<!\d)(\d{1,2})\s*주\s*차")
_WD = "월화수목금토일"
_POSTED = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?")

# ── ① 휴강 — '휴강'이라는 말과 날짜 잇기 (2026-12-31) ──
# 날짜를 데려가는 말: 휴강 · 정상 수업(그날은 휴강이 아니다) · 수업 없음. 문장을 이 말들에서 끊고, 저마다 제 앞의 날짜를 갖는다
_ANCHOR = re.compile(r"휴\s*강|정상\s*(?:적으로|적인)?\s*(?:수업|강의|진행|운영)(?![^,.\n]{0,8}(?:어려|못|불가|힘들|않|안\s*[되될됩]|수\s*(?:가\s*)?없))|" + _NO_CLASS.pattern)
# '휴강' 바로 뒤에 오는 말로 뜻을 가른다 — 휴강이 아니다 · 지난 휴강 이야기 · 아직 모른다
_SAY_NOT = re.compile(r"\s*(?:공지|안내|예정)?\s*(?:을|를|은|는|이|가)?\s*(하지\s*않|안\s*[하합]|없|아니|아닌|아닙|아님|취소|철회)")
_SAY_PAST = re.compile(r"\s*(?:한(?!다)|했던|하였던|된(?!다)|됐던|되었던|예정이었)|(\s*(?:분(?=[\s에은을의:,)]|$)|에\s*(?:대한|따른)|을\s*대신"
                       r"|으로\s*인한|\s*(?:수업\s*)?보\s*강))")
_SAY_MAYBE = re.compile(r"\s*(?:여부|가능성|할\s*(?:지|수(?:도|\s*있))|(?:을|를|은|는|이|가)?\s*(?:취소|철회)\s*(?:시(?![가-힣])|되면|될|하면|할))")
# '휴강 취소는 없습니다' · '휴강은 취소되지 않습니다' — 예정대로 휴강이다 ('취소되었으니 착오 없으시기 바랍니다'는 취소가 맞다)
_STANDS = re.compile(r"\s*(?:은|는|이|가)?\s*(?:되지|하지|된\s*것[은이]?|계획[은이]?|예정[은이]?)?\s*(?:않|없|아니|아닙)")
_TAG_NOT = re.compile(r"^\W*취소\W")                       # '[취소] 10월 28일 휴강 안내'
# '휴강 예정이었으나 정상 수업합니다' · '휴강 예정이었던 수업은 정상 진행합니다' — 앞에서 말한 그날이 휴강이 아니다
_CALLED_OFF = re.compile(r"[^⟨]{0,6}(?:(?:예정이었|이었|였|이라고|한다고|하기로|하려)[^⟨]{0,12}(?:으나|지만|는데)[\s,]*"
                         r"|예정이었던\s*(?:수업|강의|날)?\s*(?:은|는|도)?\s*)$")
# '10월 26일 온라인 퀴즈는 정상 진행합니다' — 수업이 아니라 그 일이 예정대로라는 말이다
_OTHER_WORK = re.compile(r"(?:퀴즈|실습|시험|고사|과제|제출|접수|발표|평가|상담|보\s*강)\s*(?:은|는|이|가|도)?\s*(?:[^,.\s]{1,8}(?:에서|으로|로)\s*)?$")
_WDAY = r"(?:\s*\(\s*[월화수목금토일][^)]{0,8}\)|\s*[월화수목금토일]\s*요일)?"
# 다른 일의 날짜 — '보강은 11월 2일'(앞에 붙음) · '10월 21일 시험을 보고 휴강'(뒤에 붙고 말이 끊김) · '다음 시간은 휴강'(그날이 아니다).
# '10월 26일은 학회 발표로 인해, 휴강' · '…은 입학시험 감독 업무로, 휴강' · '…은 발표가 있다고 하여 휴강'의 발표와 시험은 까닭이다
_OTHER = r"(?:고사|시험|퀴즈|발표|보\s*강|과제|제출|마감|정상|개강|종강)"
_OTHER_HEAD = re.compile(_OTHER + r"\s*(?:일정|일자|일시|일|날짜|기한)?\s*(?:은|는|이|가|:|：|-|=)\s*$")
_OTHER_TAIL = re.compile(r"(?:까지|" + _OTHER + r"(?!\s*(?:(?:으)?로\s*인|때문|관계로|참석|참가|출장|[이가]?\s*끝난))).*?(?:(?<!다)고|며|지만|으나|되|후|뒤|(?<![로해여어서]),)(?:\s|$)")
_REPLACED = re.compile(r"대체|연기|미루|미뤄|옮|예정이었")             # '10월 26일 수업은 과제로 대체하고 휴강' · '시험은 연기하고 휴강' — 그날이 휴강이 맞다
_BOTH_HEAD = re.compile(r"\s*(?:[/·,&]|및|과|와)\s*보\s*강[^⟨]{0,6}$")                # '휴강/보강 일정: 10월 26일 휴강' 은 휴강 날짜다
_MAKEUP_HEAD = re.compile(r"보\s*강\s*$")                    # '보강 10월 31일 / 휴강 10월 26일' — 빗금·쉼표로 나눠 적었으면 앞의 날짜는 보강하는 날이다
_NOT_THAT_DAY = re.compile(r"(?:다음|남은|나머지)\s*(?:수업|시간|강의)")
# 나란히 적은 날짜 사이에 올 수 있는 말('10/7(수), 10/9(금) 5교시 휴강' · '9/24(추석), 10/5(개천절)' · '10/26 13:00~14:50, 10/28') ·
# 기간('10/26(월) ~ 10/28(수)') · 까닭을 달리 적은 날('…은 학회로, ' · '…은 학회 참석, ')
_CLOCK = r"\d{1,2}(?:\s*:\s*\d{2}|\s*시(?:\s*\d{1,2}\s*분|\s*반)?)"
_BETWEEN = re.compile(r"\((?![^)]*" + _OTHER + r")[^)\d]{1,12}\)|(?:\d{1,2}|" + _CLOCK + r")\s*[~∼～\-–]\s*" + _CLOCK + "|" + _CLOCK
                      + r"|오전|오후|[\s,/·&()\[\]]|[월화수목금토일]\s*요일|(?<=\()\s*[월화수목금토일](?=\s*\))|이번\s*주|다음\s*주|금주|차주|오늘|금일|내일|명일"
                      r"|수업|강의|\d{1,2}(?:\s*[,~\-·]\s*\d{1,2})*\s*교시|그리고|에는|와|과|및|도|은|는|의")
_THROUGH = re.compile(_WDAY + r"\s*(?:[~∼～\-–]|부터)\s*$")
_EACH = re.compile(_WDAY + r"\s*(?:수업|강의)?\s*(?:은|는|에는)\s(?![^,]*(?:온라인|비대면|실시간|녹화|영상|대체))"
                   r"[^,]{0,15}(?:로|때문에|참석|출장|학회|세미나|행사|사정|휴일)\s*,?\s*$")
# 나란히 적기만 한 날짜 — '10/26, 10/28 휴강 보강 안내'. '10월 28일 수업은 10월 26일 휴강분'처럼 말이 끼면 앞의 날은 다른 날이다
# '10월 5일(월) 대체공휴일 휴강에 따른 보강' — 지난 휴강 이야기에서 날짜와 휴강 사이에 낄 수 있는 까닭
_WHY = r"(?:\s*(?:(?:대체\s*)?(?:공휴일|휴일)|학회|세미나|출장|참석|행사|개인\s*사정|전체|모두))*"
_LISTED = re.compile(_WDAY + r"\s*(?:[,/·&]|및|과|와|그리고)\s*")
# '휴강: 10/26' · '[휴강] 10.26(월)' · '휴강은 10월 26일' · '휴강 안내(10/26)' — 바로 뒤의 날짜. 그 뒤가 보강·과제 이야기면 그 일의 날짜다
_LABEL = re.compile(r"\s*(?:(?:일정|일자|일시|날짜|일|기간|대상일?|예정일|안내|공지|알림|(?:수업|강의)(?=\s*[:：]))?(?:드립니다|합니다|입니다)?\s*(은|는)?\s*[:：=\-–\])】>(\[\s]*"
                    r"|(?:합니다|입니다|하겠습니다|(?:할\s*)?예정입니다)\s*[(\[]\s*"
                    r"|(?:(?!" + _OTHER + r"|대체|문의)[가-힣\s]){1,12}[:：]\s*(?:(?!" + _OTHER + r"|대체|문의)[가-힣\d\s]){0,10}[(\[]?\s*)⟨(\d+)⟩")
# 이름표 뒤에 까닭을 달아 늘어놓은 날짜들 — '휴강 예정: 9/24 추석, 10/5 개천절' · '추석(9/24), 개천절(10/5)'
_NAMED_GAP = re.compile(r"[)\]]?\s*(?:\([^)\d]{1,12}\))?\s*(?:(?!" + _OTHER + r"|대체|문의)[가-힣]{1,8})?\s*[,/·;]\s*"
                        r"(?:(?!" + _OTHER + r"|대체|문의|다음)[가-힣]{1,8}\s*[(\[]?\s*)?")
_LABEL_OTHER = re.compile(r"(?:(?!이며|이고|하고|입니다|합니다)[^⟨,.]){0,15}?(?:까지|" + _OTHER
                          + r")(?!\s*(?:일정|일자|일|날짜)?\s*(?:은|는)?\s*[:：(]?\s*⟨)")
_HEADER = re.compile(r"\s*(?:을|를)?\s*(?:안내|공지|알림|알려)\s*(?:드립니다|드려요|합니다|입니다|해\s*드립니다)?\s*")      # 날짜는 다음 문장에 온다
# '10월 26일(월) 수업은 학회 참석으로 진행하지 않습니다' — '휴강' 말 아래에 적었을 때만 쓴다
_OFF_DAY = re.compile(r"\W*⟨0⟩" + _WDAY + r"[^⟨]{0,12}(?:수업|강의)[^⟨]{0,30}(?:(?:하지|되지)\s*않|없|못|쉽니다|쉬겠|어렵|불가)")
_WHEN = re.compile(r"\W*(?:일시|일자|날짜|기간)\s*[:：]?\s*⟨0⟩")
# '10월 26일 휴강을 10월 28일로 변경' · '휴강일이 10월 26일에서 10월 28일로 변경' — 옮긴 날이 휴강이고 원래 날은 무른다
_MOVED = re.compile(r"\s*(?:일정|일자|날짜|일)?\s*(?:을|를|이|가|은|는)?\s*⟨(\d+)⟩" + _WDAY + r"\s*(?:으로|로)\s*(?:변경|옮|바꾸|바꿉|바뀌|미루|미룹|연기)")

# ── ② 종강 ──
# '종강'(종강파티·총회·모임·회식은 아님) · 날짜 자리표(⟨n⟩ + 붙은 요일) · 수업/강의
_END_WORD = r"종\s*강(?!\s*(?:파티|총회|모임|회식|엠티|MT|기념|식))"
_D = r"⟨(\d+)⟩(?:\s*\(\s*[월화수목금토일](?:요일)?\s*\))?(?:\s*[월화수목금토일]\s*요일)?"
_CLS = r"(?:수업|강의)"
_NONE = r"(?:없|진행하지\s*않|진행되지\s*않|하지\s*않|안\s*[하합])"
# (정규식, 그날도 없음=True — '12월 14일부터 없음'이면 마지막 수업은 그 전날). 앞의 셋은 '종강'이라는 말에 기대는 것 —
# '종강하지 않고 12월 16일까지 수업합니다'처럼 부정된 구절에서는 뒤의 것(까지 수업 등)만 본다.
_END_DATED: list[tuple[re.Pattern, bool]] = [
    # '12월 9일 종강' · '12월 9일(수) 기말고사를 끝으로 종강합니다' · '오늘 수업으로 종강'
    (re.compile(_D + r"[^⟨\n]{0,30}?" + _END_WORD), False),
    # '종강일: 12월 9일' · '종강은 12/9' · '종강이 12월 16일로 연기'
    (re.compile(_END_WORD + r"\s*(?:일|날|일자|날짜|예정일)?\s*(?:은|는|이|:|-|=)?\s*(?:예정\s*)?" + _D), False),
    # '기말고사를 끝으로 종강합니다 (12월 15일)'
    (re.compile(_END_WORD + r"\s*(?:합니다|입니다|예정입니다|예정|하겠습니다|할\s*예정입니다)?\s*[(\[]\s*" + _D), False),
    # '12월 9일 수업을 끝으로 이번 학기 수업을 마칩니다'
    (re.compile(_D + r"[^⟨\n]{0,15}?(?:수업|강의|시험|고사|발표|평가)\s*(?:을|를|으로|로)?\s*(?:끝으로|마지막으로)"
                r"[^⟨\n]{0,25}?(?:마치|마칩|마쳤|마무리|종료|끝내|끝냅|끝마치|끝마칩)"), False),     # '마칩니다'의 '칩'은 '치'와 다른 글자
    # '12월 9일이 마지막 수업' · '12월 9일 수업이 마지막'
    (re.compile(_D + r"\s*" + _CLS + r"?\s*(?:이|가|은|는|의)?\s*마지막\s*(?:수업|강의|시간|날)"), False),
    (re.compile(_D + r"\s*" + _CLS + r"\s*(?:이|가|은|는)\s*마지막"), False),
    # '마지막 수업은 12월 9일' · '마지막 수업일: 12/9'
    (re.compile(r"마지막\s*" + _CLS + r"\s*(?:일|날|일자)?\s*(?:은|는|이|:|-)?\s*" + _D), False),
    # '수업은 12월 9일까지 진행합니다' · '12월 9일까지만 수업합니다'
    (re.compile(_CLS + r"\s*(?:은|는|이)?\s*" + _D + r"\s*까지\s*(?:만\s*)?(?:진행|하|합|있|이어|계속)"), False),
    (re.compile(_D + r"\s*까지\s*(?:만\s*)?" + _CLS + r"\s*(?:을|를|이|은|는)?\s*(?:진행|하|합|있)"), False),
    # '12월 15일 기말고사 이후 수업은 없습니다' · '기말고사는 12월 15일이며, 이후 수업은 없습니다'
    (re.compile(_D + r"[^⟨\n]{0,20}?(?:이후|후|뒤)\s*(?:로|에|에는|로는|부터|부터는|로부터)?\s*(?:는|은)?\s*(?:더\s*이상\s*)?"
                r"(?:남은\s*)?(?:정규\s*)?" + _CLS + r"\s*(?:은|는|이)?\s*(?:모두\s*|더\s*)?" + _NONE), False),
    # '12월 14일부터 수업이 없습니다' · '12월 9일부터 남은 수업은 모두 휴강' — 그날부터 없음
    (re.compile(_D + r"\s*부터\s*(?:는|은)?\s*(?:더\s*이상\s*)?(?:" + _CLS + r"\s*(?:은|는|이)?\s*(?:더\s*)?" + _NONE
                + r"|남은\s*" + _CLS + r"\s*(?:은|는|이)?\s*(?:모두\s*|전부\s*)?(?:휴\s*강|없))"), True),
]
# 날짜 없이 작성일을 마지막 수업 날로 — 지난 일로 말할 때만 ('종강합니다'는 언제인지 몰라 쓰지 않는다)
_END_POSTED = re.compile(
    _END_WORD + r"\s*(?:을|를|이)?\s*(?:했습니다|하였습니다|되었습니다|됐습니다|했어요|했으며|되었으며|했고)"
    r"|(?:이번|금번)\s*학기\s*" + _CLS + r"\s*(?:을|를|은|는|이)?\s*(?:모두\s*)?(?:마쳤|마무리했|마무리되었|종료되었|종료했|끝났)"
    r"|남은\s*" + _CLS + r"\s*(?:은|는|이)?\s*(?:모두\s*|전부\s*)?(?:휴\s*강|없)")
# 날짜 없이 '기말고사를 끝으로 종강' — 같은 글의 기말고사 날짜를 쓴다
_END_EXAM = re.compile(r"기말\s*(?:고사|시험|평가)[^⟨\n]{0,20}?(?:" + _END_WORD + r"|" + _CLS + r"\s*(?:은|는|이)?\s*(?:"
                       + _NONE + r"|마치|마칩|마무리))")
_END_NEG = re.compile(r"(?:조기\s*)?" + _END_WORD + r"\s*(?:은|는|이|을|를)?\s*(?:하지\s*않|안\s*[하합]|없|취소|철회|아니|않)")
_EXAM_AFTER = re.compile(r"기말\s*(?:고사|시험|평가)[^⟨\n]{0,20}?" + _D)
_EXAM_BEFORE = re.compile(_D + r"[^⟨\n]{0,10}?기말\s*(?:고사|시험|평가)")
_CHANGE = re.compile(r"⟨\d+⟩(?:\s*\([^)]{1,4}\))?\s*에서\s*(?=⟨\d+⟩)")      # 'A에서 B로 변경' → B 만 본다
_PAST_REF = re.compile(r"(?:지난|저번|직전|이전|앞선)\s*\S{0,6}$")
_PAST_TAIL = re.compile(r"^\s*(?:에서|때|시간에|시간\s*에)\s*(?:말씀|설명|안내|공지|언급|이야기|배운|다룬|했던|드린|한\s)")
_CLAUSE = re.compile(r"(?<!\d)[.!?。](?=\s|$)")

_cache: dict[str, Any] = {"key": None, "value": None}


class About(date):
    """언제 올라왔는지 확실하지 않은 글의 '그 무렵' — 적힌 월·일의 해를 고를 때만 쓴다. '오늘' · '다음 주 화요일'은 이 날로 풀지 않는다."""


def _mk(m: int, d: int, posted: date) -> Optional[date]:
    """연도가 없는 월·일 → 작성일에 가장 가까운 해 (12월에 쓴 '1월 5일'은 다음 해)."""
    try:
        cands = [date(y, m, d) for y in (posted.year - 1, posted.year, posted.year + 1)]
    except ValueError:
        return None
    return min(cands, key=lambda x: abs((x - posted).days))


def _expand(a: Optional[date], b: Optional[date]) -> list[date]:
    if not a or not b or b < a or (b - a).days > C.NOTICE_RANGE_MAX_DAYS:
        return [a] if a else []
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def _listed(m: re.Match, posted: date) -> list[date]:
    """_KO_LIST 한 덩어리 → 날짜들 ('10월 26일 / 28일' → 10/26, 10/28)."""
    mon = int(m.group(1))
    out = [_mk(mon, int(m.group(2)), posted)]
    for x in _LIST_DAY.finditer(m.group(3)):
        mon = int(x.group(1) or mon)
        out.append(_mk(mon, int(x.group(2)), posted))
    return [d for d in out if d]


def _week_days(m: re.Match, posted: date) -> list[date]:
    """_WEEK_DAYS 한 덩어리 → 그 주(월~일) 안에서 일이 맞는 날 ('이번주 13, 15일' → 10/13, 10/15). 그 주에 없는 일은 버린다."""
    monday = posted - timedelta(days=posted.weekday())
    if re.sub(r"\s", "", m.group(1)) in ("다음주", "차주"):
        monday += timedelta(days=7)
    week = [monday + timedelta(days=i) for i in range(7)]
    days = {int(x) for x in re.findall(r"\d{1,2}", re.sub(r"\([^)]*\)", "", m.group(2)))}
    return [d for d in week if d.day in days]


def _mentions(text: str, posted: date, since: bool = False) -> list[dict]:
    """한 구절의 날짜 표현 — [{start, end, dates, week}] (나온 순). 명시 날짜가 있으면 상대 표현(오늘·요일·이번 주)은 뺀다
    ('12월 9일 수요일'의 '수요일'을 따로 세지 않게). 'N주차'는 학기를 알아야 날짜가 되므로 week 로 둔다. since=True 면 'A부터 B까지'도 기간."""
    found: list[dict] = []
    used = [False] * len(text)

    def add(m: re.Match, dates: Optional[list[date]] = None, week: Optional[int] = None) -> None:
        if any(used[m.start():m.end()]):
            return
        for i in range(m.start(), m.end()):
            used[i] = True
        found.append({"start": m.start(), "end": m.end(), "dates": dates or [], "week": week})

    for m in _FULL_DATE.finditer(text):
        try:
            add(m, [date(int(m.group(1)), int(m.group(2)), int(m.group(3)))])
        except ValueError:
            pass
    for m in _SHORT_YEAR.finditer(text):
        try:
            add(m, [date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))])
        except ValueError:
            pass
    for m in (_KO_SINCE if since else _KO_RANGE).finditer(text):
        ds = _expand(_mk(int(m.group(1)), int(m.group(2)), posted), _mk(int(m.group(3) or m.group(1)), int(m.group(4)), posted))
        if ds:
            add(m, ds)
    for m in _NUM_RANGE.finditer(text):
        ds = _expand(_mk(int(m.group(1)), int(m.group(2)), posted), _mk(int(m.group(3)), int(m.group(4)), posted))
        if ds:
            add(m, ds)
    for m in _KO_LIST.finditer(text):
        if ds := _listed(m, posted):
            add(m, ds)
    for m in _KO_DATE.finditer(text):
        if d := _mk(int(m.group(1)), int(m.group(2)), posted):
            add(m, [d])
    for m in _WEEK_DAYS.finditer(text) if not isinstance(posted, About) else ():
        if ds := _week_days(m, posted):
            add(m, ds)
    for m in _NUM_DATE.finditer(text):
        if 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31:
            if d := _mk(int(m.group(1)), int(m.group(2)), posted):
                add(m, [d])
    for m in _DOT_DATE.finditer(text):
        if d := _mk(int(m.group(1)), int(m.group(2)), posted):
            add(m, [d])
    for m in _WEEKNUM.finditer(text):
        if 1 <= int(m.group(1)) <= 20:
            add(m, week=int(m.group(1)))
    if not any(f["dates"] for f in found) and not isinstance(posted, About):
        monday = posted - timedelta(days=posted.weekday())
        for m in _REL.finditer(text):
            add(m, [posted + timedelta(days=_REL_DAY[m.group(0)])])
        which, last = "", 0
        for m in _WEEKDAY.finditer(text):
            wd = _WD.index(m.group(2))
            if m.group(1) or not re.fullmatch(r"\s*(?:[,/·&]|과|와|및|그리고)\s*", text[last:m.start()]):     # '다음 주 월요일과 수요일' — 뒤의 요일도 그 주다
                which = re.sub(r"\s", "", m.group(1) or "")
            last = m.end()
            if which in ("다음주", "차주"):
                d = monday + timedelta(days=7 + wd)
            elif which in ("이번주", "금주"):
                d = monday + timedelta(days=wd)
            else:
                d = posted + timedelta(days=(wd - posted.weekday()) % 7)
            add(m, [d])
        for m in _WEEK.finditer(text):
            base = monday + timedelta(days=7 if re.sub(r"\s", "", m.group(1)) in ("다음주", "차주") else 0)
            add(m, [base + timedelta(days=i) for i in range(7)])
    return sorted(found, key=lambda f: f["start"])


def _marked(text: str, ms: list[dict]) -> str:
    """날짜 표현을 자리표 ⟨n⟩ 으로 — 정규식이 '날짜 하나'를 한 글자처럼 다룰 수 있게."""
    out, pos = [], 0
    for i, m in enumerate(ms):
        out += [text[pos:m["start"]], f"⟨{i}⟩"]
        pos = m["end"]
    out.append(text[pos:])
    return _CHANGE.sub("", "".join(out))


# ── ① 휴강 ────────────────────────────────────────────────────

def _with_month(text: str) -> str:
    """달 없이 적은 날에 앞에서 말한 달을 붙인다 ('10월 21일은 중간고사, 26일은 휴강' → '…, 10월 26일은 휴강')."""
    month = ""

    def put(m: re.Match) -> str:
        nonlocal month
        month = m.group(1) or month
        return m.group(0) if m.group(1) or not month else f"{month}월 {m.group(0)}"
    return _BARE_DAY.sub(put, text)


def _dated(text: str, posted: date) -> list[dict]:
    """날짜로 읽히는 표현만 — 'N주차'와 지난 요일('지난주 화요일')은 뺀다."""
    return [m for m in _mentions(text, posted, since=True)
            if m["dates"] and (_explicit(text, m) or not re.search(r"(?:지난|저번)\s*(?:주\s*)?$", text[:m["start"]]))]


def _explicit(text: str, m: dict) -> bool:
    return any(ch.isdigit() for ch in text[m["start"]:m["end"]])


def _near(left: str, posted: date) -> tuple[list[date], bool]:
    """'휴강' 앞의 글 → (그 휴강의 날짜들, 숫자로 적은 날짜인가). 가장 가까운 날짜와 그 앞에 나란히 이어 쓴 날짜."""
    ms = _dated(left, posted)
    if not ms:
        return [], False
    last, tail = ms[-1], left[ms[-1]["end"]:]
    if _NOT_THAT_DAY.search(tail) or (_OTHER_TAIL.search(tail) and not _REPLACED.search(tail)):
        return [], False
    out, first = list(last["dates"]), last
    for a in reversed(ms[:-1]):
        gap = left[a["end"]:first["start"]]
        if _THROUGH.match(gap):
            out += _expand(min(a["dates"]), max(first["dates"]))
        elif not _BETWEEN.sub("", gap) or _EACH.match(gap):
            out += a["dates"]
        else:
            break
        first = a
    head = left[:first["start"]]
    if _MAKEUP_HEAD.search(head) and re.search(r"[/|,·;→]\s*$", tail):
        return [], False
    return ([], False) if _OTHER_HEAD.search(head) and not _BOTH_HEAD.match(head) else (out, _explicit(left, last))


def _row(text: str, ms: list[dict], i: int = 0, named: bool = False) -> list[list[date]]:
    """ms[i] 와 그 뒤에 나란히 이어 쓴 날짜들. named=True('휴강 예정: …')면 날마다 까닭을 단 것도."""
    out = [ms[i]["dates"]]
    for a, b in zip(ms[i:], ms[i + 1:]):
        gap = text[a["end"]:b["start"]]
        if _THROUGH.match(gap):
            out.append(_expand(min(a["dates"]), max(b["dates"])))
        elif not _BETWEEN.sub("", gap) or (named and _NAMED_GAP.fullmatch(gap)):
            out.append(b["dates"])
        else:
            break
    return out


def _after(right: str, posted: date) -> tuple[list[date], Optional[re.Match], str]:
    """'휴강' 바로 뒤에 이름표처럼 붙은 날짜들 — (날짜들, 이름표 모양, 그 뒤의 글)."""
    ms = _dated(right, posted)
    marked = _marked(right, ms)
    m = _LABEL.match(marked) if ms else None
    if not m:
        return [], None, ""
    i = int(m.group(2))
    out = _row(right, ms, i, named=bool(re.search(r"[:：]", m.group(0))))
    # 나란히 적은 마지막 날짜가 보강·과제 날이면('휴강: 10/26, 11/2 보강') 그것만 뺀다
    while out and _LABEL_OTHER.match(marked.partition(f"⟨{i + len(out) - 1}⟩")[2]):
        out.pop()
    return [d for ds in out for d in ds], m, marked[m.end():]


def _cancel_days(left: str, right: str, posted: date) -> list[date]:
    """'휴강'이라는 말 하나의 날짜 — '휴강은 ⟨날짜⟩' > 앞에 숫자로 적은 날짜 > 뒤에 붙은 날짜 > 앞의 '오늘 · 다음 주 화요일'."""
    label, m, rest = _after(right, posted)
    if label and m.group(1):
        return label
    near, explicit = _near(left, posted)
    if near and (explicit or not label or not re.match(r"[^⟨]{0,6}[)\]]", rest)):     # '오늘 수업 휴강(9/16)'은 괄호의 날짜
        return near
    return label


def cancel_statement(title: str, body: str, posted: date) -> dict:
    """글 하나 → {dates: 휴강 날짜, mentioned: 휴강을 말하는가, undo: 휴강이 아니라고 한 날짜, retract: 날짜 없이 '휴강 취소',
    named: 글에 적힌 날짜 모두, unclear: 휴강이라는데 날짜를 못 찾았다('확인 필요')}. '(수업 없음)'은 날짜가 있을 때만 쓴다."""
    found: set[date] = set()
    undo: set[date] = set()
    normal: list[list[date]] = []               # 정상 수업한다고 한 날들
    mentioned = retract = False
    loose: list[tuple[int, int, bool]] = []     # 날짜가 붙지 않은 '휴강합니다' — (몇째 줄, 몇째 문장, '휴강 안내드립니다'처럼 알리기만 하는 말인가)
    lines = [[_with_month(part) for part in _CLAUSE.split(line)] for line in (title, *body.splitlines())]
    for at, parts in enumerate(lines):
        line = ". ".join(parts)
        for i, part in enumerate(parts):
            pos, days = 0, []
            for a in _ANCHOR.finditer(part):
                left, right, pos = part[pos:a.start()], part[a.end():], a.end()
                if not _CANCEL.match(a.group(0)):
                    if a.group(0).startswith("정상"):
                        if _OTHER_WORK.search(left):
                            continue
                        normal.append(_near(left, posted)[0] or (days if _CALLED_OFF.match(left) else []))
                    elif not _NO_CLASS_SKIP.search(line):
                        found.update(_near(left, posted)[0])
                    continue
                no = _SAY_NOT.match(right)
                if no and no.group(1) in ("취소", "철회") and _STANDS.match(right[no.end():]):
                    no = None
                if (no and not _SAY_MAYBE.match(right)) or _TAG_NOT.match(part):
                    days = _near(left, posted)[0]
                    undo.update(days)
                    retract = retract or (not days and (not no or no.group(1) in ("취소", "철회")))
                    continue
                mentioned = True
                if past := _SAY_PAST.match(right):
                    ms = _dated(left, posted)
                    # 숫자로 적어 바로 앞에 붙은 날만 — '10월 26일에 휴강 수업 보강' · '10월 26일은 휴강한 수업 보강'의 26일은 보강하는 날이다
                    josa = "" if past.group(1) else r"\s*(?:에|은|는)?" if "예정" in past.group(0) else r"\s*에?"
                    if ms and _explicit(left, ms[-1]) and re.fullmatch(_WDAY + r"\s*(?:수업|강의)?" + _WHY + josa + r"\s*", left[ms[-1]["end"]:]):
                        days = list(ms[-1]["dates"])
                        for a, b in zip(ms[-2::-1], ms[:0:-1]):
                            if not _LISTED.fullmatch(left[a["end"]:b["start"]]):
                                break
                            days += a["dates"]
                        found.update(days)
                elif not _SAY_MAYBE.match(right):
                    ms = _dated(right, posted)
                    if moved := _MOVED.match(_marked(right, ms)):
                        n = int(moved.group(1))
                        found.update(ms[n]["dates"])
                        undo.update(_near(left, posted)[0], *(m["dates"] for m in ms[:n]))
                        continue
                    days = _cancel_days(left, right, posted)
                    found.update(days)
                    if not days and not _NOT_THAT_DAY.search(left):
                        loose.append((at, i, bool(_HEADER.fullmatch(right))))
    if loose and not found:
        found.update(_borrowed(lines, loose, posted))
    # '이번 주는 정상 수업하고 수요일만 휴강' · '시험 기간(10/19~10/23)에도 정상 수업, 다만 21일은 휴강' — 넓게 말한 '정상 수업'은
    # 콕 집은 휴강을 지우지 않는다. 정상 수업한다는 날이 모두 휴강이라고 한 날이면 그 휴강을 무르는 말이다
    undo.update(d for days in normal for d in days if d not in found or set(days) <= found)
    named = {d for parts in lines for text in parts for m in _dated(text, posted) for d in m["dates"]}
    return {"dates": sorted(found - undo), "mentioned": mentioned, "undo": undo, "retract": retract, "named": named,
            "unclear": bool(mentioned and not found - undo and (loose or not undo))}


def _borrowed(lines: list[list[str]], loose: list[tuple[int, int, bool]], posted: date) -> list[date]:
    """'휴강합니다'에 날짜가 붙지 않았을 때 — 같은 줄의 앞 문장에서 말한 날 · 뒤 문장(다음 세 줄까지)의 '일시: 10월 26일'이나 날짜만 적은 문장
    · '10월 26일 수업은 … 진행하지 않습니다' · 제목의 날. '휴강 안내드립니다.' 뒤라면 같은 줄의 날짜가 든 첫 문장.
    시험·보강·과제 이야기가 든 문장의 날짜는 빌리지 않고, 다음 줄이 그런 이야기를 꺼내면 거기서 멈춘다."""
    for at, i, header in loose:
        for text in reversed(lines[at][:i]):
            if not re.search(_OTHER, text) and (ms := _dated(text, posted)):
                return ms[-1]["dates"]
        below = 1 if re.search(_OTHER, " ".join(lines[at])) else 4         # '중간고사 및 휴강 안내' 아래의 '일시: …'는 시험 날짜일 수 있다
        for n, text in ((n, text) for n, parts in enumerate(lines[at:at + below]) for text in (parts if n else parts[i + 1:])):
            if re.search(_OTHER, text):
                if n:
                    break
                continue
            if not (ms := _dated(text, posted)):
                continue
            marked = _marked(text, ms)
            if (header and not n) or _WHEN.match(marked) or _OFF_DAY.match(marked) or not _BETWEEN.sub("", re.sub(r"⟨\d+⟩|[~\-–:.*•▪○●]", "", marked)):
                return [d for days in _row(text, ms) for d in days]
    title = " ".join(lines[0])
    return [] if re.search(_OTHER, title) else [d for m in _dated(title, posted) for d in m["dates"]]


def cancel_dates(title: str, body: str, posted: date) -> tuple[list[date], bool]:
    """글 하나 → (휴강 날짜들, 휴강을 말하는가). 날짜를 못 찾아도 휴강을 말하면 두 번째가 True(확인 필요)."""
    said = cancel_statement(title, body, posted)
    return said["dates"], said["mentioned"]


def _undo(cancels: dict[str, dict], said: dict, posted: date) -> None:
    """나중 공지가 앞 공지의 휴강을 무른다 — '10월 28일 휴강은 취소되었습니다' · '이번 주는 휴강 없이 정상 수업' (2026-12-31).
    날짜 없이 '휴강은 취소되었습니다'면 그 글에 적힌 날짜, 그것도 아니면 바로 앞 휴강 공지의 남은 날(작성일부터)."""
    days = [d.isoformat() for d in said["undo"]]
    if not days and said["retract"]:
        days = [d.isoformat() for d in said["named"] if d.isoformat() in cancels]
        if not days and (ahead := [d for d in cancels if d >= posted.isoformat()]):
            days = [d for d in ahead if cancels[d] is cancels[ahead[-1]]]
    for d in days:
        cancels.pop(d, None)


# ── ② 종강 ────────────────────────────────────────────────────

def _cand(m: dict, inclusive: bool, phrase: str) -> dict:
    """자리표 하나 → 마지막 수업 후보 {date | week, inclusive}. 기간·주는 '…까지'면 끝 날, '…부터 없음'이면 첫 날."""
    if m["week"]:
        return {"date": None, "week": m["week"], "inclusive": inclusive, "phrase": phrase}
    d = min(m["dates"]) if inclusive else max(m["dates"])
    return {"date": d.isoformat(), "week": None, "inclusive": inclusive, "phrase": phrase}


def _exam_date(clauses: list[tuple[str, list[dict]]]) -> Optional[dict]:
    """같은 글에 적힌 기말고사 날짜 ('기말고사: 12월 15일' · '12월 15일 기말고사')."""
    for marked, ms in clauses:
        for rx in (_EXAM_AFTER, _EXAM_BEFORE):
            for m in rx.finditer(marked):
                mm = ms[int(m.group(1))]
                if mm["dates"] or mm["week"]:
                    return mm
    return None


def end_statement(title: str, body: str, posted: date) -> dict:
    """글 하나 → {candidates: [{date|week, inclusive, phrase}], cancel, mentioned}.
    candidates 가 비었는데 mentioned 면 제목이 종강을 말하는데 날짜를 못 찾은 것(확인 필요)."""
    clauses: list[tuple[str, list[dict]]] = []
    n_title = 0
    for i, line in enumerate([title, *body.splitlines()]):
        for part in _CLAUSE.split(line):
            if part.strip():
                ms = _mentions(part, posted)
                clauses.append((_marked(part, ms), ms))
                n_title += i == 0
    cands: list[dict] = []
    cancel = False
    need_exam = False
    for marked, ms in clauses:
        negated = bool(_END_NEG.search(marked))
        cancel = cancel or negated
        hit = False
        for k, (rx, inclusive) in enumerate(_END_DATED):
            if negated and k < 3:
                continue
            for m in rx.finditer(marked):
                before, after = marked[:m.start()], marked[m.end():]
                if "마지막" in m.group(0) and (_PAST_REF.search(before) or _PAST_TAIL.search(after)):
                    continue                                   # '지난 마지막 수업에서 말씀드린' — 지난 수업 이야기
                mm = ms[int(m.group(1))]
                if mm["dates"] or mm["week"]:
                    cands.append(_cand(mm, inclusive, m.group(0)))
                    hit = True
        if hit or ms or negated:
            continue
        if _END_POSTED.search(marked) and not isinstance(posted, About):
            cands.append({"date": posted.isoformat(), "week": None, "inclusive": False, "phrase": marked.strip()[:40]})
        elif _END_EXAM.search(marked):
            need_exam = True
    if need_exam and not cands and (ex := _exam_date(clauses)):
        cands.append(_cand(ex, False, "기말고사 날짜"))
    titled = bool(re.search(_END_WORD, title)) and not _END_NEG.search(title)
    if titled and not cands and not cancel:
        if ex := _exam_date(clauses):                          # 제목 '종강 안내' + 본문 '기말고사 12월 15일'
            cands.append(_cand(ex, False, "기말고사 날짜"))
        else:
            ds = {d for _, ms in clauses[n_title:] for mm in ms for d in mm["dates"]}
            if len(ds) == 1:                                   # 본문에 날짜가 하나뿐이면 그날
                cands.append({"date": ds.pop().isoformat(), "week": None, "inclusive": False, "phrase": "본문의 날짜"})
    return {"candidates": cands, "cancel": cancel and not cands, "mentioned": titled}


def _body(md: str) -> tuple[str, str]:
    """F6 수집기가 쓴 .md → (제목, 본문). 머리 목록(과목·게시판·작성자·링크)과 첨부 목록은 뺀다."""
    lines = md.splitlines()
    title = lines[0].lstrip("# ").strip() if lines else ""
    try:
        i = lines.index("## 본문")
        body = "\n".join(lines[i + 1:])
    except ValueError:
        body = "\n".join(l for l in lines[1:] if not l.startswith("- "))
    return title, body


def _posted(p: dict) -> Optional[tuple[str, date]]:
    """글이 올라온 때 (정렬용 글자 'YYYY-MM-DD[THH:MM]', 날짜) — 작성일 칸, 그 무렵만 알면 About, 둘 다 없으면 파일 이름의 날짜."""
    m = _POSTED.search(str(p.get("date") or ""))
    kind = date if m or not p.get("about") else About
    m = m or _POSTED.search(str(p.get("about") or "")) or _POSTED.search(Path(str(p.get("path") or "")).name)
    try:
        d = kind(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    except ValueError:
        return None
    return d and (f"{d.isoformat()}T{int(m.group(4)):02d}:{m.group(5)}" if m.group(4) else d.isoformat(), d)


def load(manifest: Optional[Path] = None, root: Optional[Path] = None) -> dict:
    """{available, stamp, byCourse: {과목 id: {cancels: {날짜: {reason, url, posted}}, hints: [...], ends: [...]}}}
    ends = 종강을 말한 공지들 [{key, reason, url, posted, postedAt, board, candidates, cancel}] (어느 것을 쓸지는 service)."""
    manifest = Path(manifest or C.ECLASS_MANIFEST)
    root = Path(root or C.ECLASS_ROOT)
    try:
        st = manifest.stat()
    except OSError:
        return {"available": False, "stamp": None, "byCourse": {}}
    key = (str(manifest), st.st_mtime_ns, st.st_size)
    if _cache["key"] == key:
        return _cache["value"]
    try:
        posts = (json.loads(manifest.read_text(encoding="utf-8")) or {}).get("posts") or {}
    except (OSError, ValueError):
        return {"available": False, "stamp": None, "byCourse": {}}
    by: dict[str, dict] = {}
    # 올라온 순서대로 읽는다 — 나중 공지가 앞 공지의 휴강을 무른다
    dated = sorted(((at, p) for p in posts.values() if (at := _posted(p))), key=lambda x: x[0])
    for (posted_at, posted), p in dated:
        cid = str(p.get("course_id") or "")
        if not cid:
            continue
        title = str(p.get("title") or "")
        body = ""
        path = root / str(p.get("path") or "").replace("\\", "/")
        try:
            title, body = _body(path.read_text(encoding="utf-8"))
        except OSError:
            pass
        src = {"reason": title, "url": p.get("url"), "posted": posted.isoformat(), "board": p.get("activity")}
        if _ANCHOR.search(title + "\n" + body):
            said = cancel_statement(title, body, posted)
            slot = by.setdefault(cid, {"cancels": {}, "hints": [], "ends": []})
            _undo(slot["cancels"], said, posted)
            for d in said["dates"]:
                slot["cancels"].setdefault(d.isoformat(), src)
            if said["unclear"]:
                slot["hints"].append({**src, "why": "휴강 공지인데 날짜를 찾지 못했습니다"})
        end = end_statement(title, body, posted)
        if end["candidates"] or end["cancel"] or end["mentioned"]:
            slot = by.setdefault(cid, {"cancels": {}, "hints": [], "ends": []})
            if end["candidates"] or end["cancel"]:
                slot["ends"].append({**src, "key": p.get("url") or f"{posted_at}|{title}", "postedAt": posted_at,
                                     "candidates": end["candidates"], "cancel": end["cancel"]})
            else:
                slot["hints"].append({**src, "kind": "end", "why": "종강 공지인데 마지막 수업 날짜를 찾지 못했습니다"})
    # 마이크로초까지 — 같은 밀리초 안에 두 번 쓰이면 도장이 같아 화면이 다시 부르지 않았다
    value = {"available": True, "stamp": datetime.fromtimestamp(st.st_mtime_ns / 1e9).isoformat(timespec="microseconds"),
             "byCourse": by}
    _cache.update(key=key, value=value)
    return value
