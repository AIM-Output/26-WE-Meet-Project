"""글자·날짜 유틸 — 한국식 날짜 파싱, 제목 키, 근거 문장 찾기. 표준 라이브러리만 (백엔드도 import 한다).

날짜 규칙은 예전 장학 도구 notice_agent 에서 옮겨 왔다 (실측 표기 그대로):
    2026. 9. 9.(수) 18:00 · 2026.09.11 13:21 · 2026-09-11 · 2026년 9월 30일(수)
    9. 14.(월) ~ 9. 30.(수) · ~9/16까지 · 2026.9.1.~9.18. · 9월 18일까지 · 1월 19일(월) ~ 20일(화)
    '26. 11. 16.(월) ~ 26.(목) 18:00 · ’26. 10. 22.(수) 9시 ∼ ’26. 11. 12.(목) 18시   (두 자리 연도 · 날만 있는 끝, 2026-11-23)
    12. 28.(월) ~ 1. 8.(금)  (연말을 넘는 기간) · 2026. 12. 21.(월) ~ 예산 소진 시까지  (여는 날만)             (2026-12-31)
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime
from typing import NamedTuple, Optional

from . import config as C


# 일부 PDF 는 띄어쓰기 자리에 NUL 을 준다('2027.\x001.\x008.' — 용운장학재단 공고, 2026-12-31) · 짝 없는 서로게이트는 저장할 때 오류가 난다
_NUL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SURROGATE = re.compile("[\ud800-\udfff]")


def printable(s: Optional[str]) -> str:
    """보이지 않는 제어 문자는 빈칸으로, 짝 없는 서로게이트는 뺀다 — PDF·HWP 에서 읽은 글자를 저장하기 전에."""
    return _SURROGATE.sub("", _NUL.sub(" ", s or ""))


# 한글(HWPX) 링크 칸의 속 값이 글자로 딸려 온 것 — '0https\://www.nhis.or.kr;1;0;0;https://www.nhis.or.krHWPHYPERLINK_TYPE_URL…'
_HWP_FIELD = re.compile(r"\d*(https?)\\?(://[^\s;]*)(?:;\d+)+;\S*?(?:HWPHYPERLINK_[A-Z_]+)+|(?:HWPHYPERLINK_[A-Z_]+)+")


def clean_fields(s: str) -> str:
    """링크 칸의 속 값에서 주소만 남긴다 — '신청하기' 처럼 보이는 글자에 주소가 없는 링크도 있다."""
    return _HWP_FIELD.sub(lambda m: f" {m.group(1)}{m.group(2)} " if m.group(1) else " ", s)


def nfkc(s: Optional[str]) -> str:
    return unicodedata.normalize("NFKC", printable(s))


def squash(s: Optional[str]) -> str:
    """비교용 — 공백·기호를 빼고 소문자."""
    return re.sub(r"[\s\W_]+", "", nfkc(s)).lower()


# 게시판 말머리 — 제목 앞 [ ] 가 이것이면 글 내용이 아니라 게시판 분류다 (대표 공지 '[모집공고]·[장학안내]·[취업정보]…' ·
# 학과 K2Web '[학사]·[장학]·[장학관련]' · COSS 분류). 같은 글 묶기(title_key)와 F12 분류·주관 찾기(activity.extract)가 같이 쓴다.
# [KIA]·[(재)김해시미래인재장학재단] 같은 기관 괄호는 넣지 않는다 — 그게 글을 가른다.
BOARD_CATEGORIES = frozenset({
    "모집공고", "학사안내", "공모전", "대학생활", "채용공고", "취업정보", "행정공고", "입찰공고", "장학안내", "일반공지", "학술연구",
    "공지", "공지사항", "안내", "행사", "특강", "학사", "취업", "장학", "장학관련", "일반", "모집", "교육", "대학원", "학부", "학과",
    "기타", "홍보", "알림", "학생지원", "경진대회", "비교과", "프로그램", "학과공지", "학부공지", "행사안내", "채용"})


def strip_board_category(title: str) -> str:
    """제목 앞의 말머리 [모집공고]·[장학안내] 같은 것만 떼고, [KIA]·[제주대학교] 같은 기관 괄호는 둔다."""
    t = nfkc(title).strip()
    while True:
        m = re.match(r"^\[([^\]]{1,14})\]\s*", t)
        if not m or m.group(1).strip() not in BOARD_CATEGORIES:
            return t
        t = t[m.end():]


def title_key(title: str) -> str:
    """같은 글을 묶는 제목 키 (F11·F12 — 여러 게시판에 올라온 같은 글, 같은 게시판에 다시 올린 글) — 앞 말머리와 공백·기호만 뺀다.
    괄호·대괄호·「」 안은 남긴다: 재단·대학·회사·프로그램 이름, 회차('(2차)'), 연사, 날짜가 거기 있다. 2026-11-19 까지는 괄호 안을
    다 지워 다른 글이 하나로 접혔다 — 장학: 김해시↔경주시·인천↔대구 달서 장학이 묶여 숨고 푸른등대 '(2차)'가 1차 뒤에 숨었다 ·
    대외활동: 묶음 83건 중 65건(대학별 교류수학 추천·글로컬대학사업 「…」·회사만 다른 채용·추가모집)."""
    t = re.sub(r"새글|new", " ", strip_board_category(title), flags=re.I)
    return re.sub(r"[^0-9A-Za-z가-힣]+", "", t).lower()


def content_hash(*parts: str) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(printable(p).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()[:16]


def has_any(text: str, words) -> bool:
    t = nfkc(text)
    return any(w in t for w in words)


def is_scholarship(title: str, category: Optional[str] = None) -> bool:
    return has_any(f"{title} {category or ''}", C.SCHOLARSHIP_WORDS)


def is_result(title: str) -> bool:
    return has_any(title, C.RESULT_WORDS)


# ── 날짜 ───────────────────────────────────────────────────
_FULL = re.compile(
    r"(?P<y>20\d{2})\s*[.\-/년]\s*(?P<m>\d{1,2})\s*[.\-/월]\s*(?P<d>\d{1,2})\s*일?\.?"
    r"(?:\s*\([^)]{1,4}\))?(?:\s*,?\s*(?P<h>\d{1,2})\s*[:시]\s*(?P<mi>\d{2})?)?"
)
# (?<![\d./]) … (?![\d/]) 는 '3.5/4.5 이상' 같은 평점 표기를, '일수' 뒤와 그다음 (?!…) 는 '수업일수 1/2선'·'4/4분기'·'1.5배'·'2/3 이상' 을
# 날짜로 오인하지 않기 위한 경계다.
_SHORT = re.compile(
    r"(?<![\d./])(?<!일수 )(?<!일수)(?P<m>\d{1,2})\s*[./월]\s*(?P<d>\d{1,2})(?![\d/])(?!\s*(?:분기|이상|배|점|%|억|만\s*원|선(?!착순|발|정|택)))"
    r"\s*일?\.?(?:\s*\([^)]{1,4}\))?"
    r"(?:\s*,?\s*(?P<h>\d{1,2})\s*[:시]\s*(?P<mi>\d{2})?)?"
)
# 끝 날짜에 날만 있는 표기 — '~ 20일(화)' · '~ 26.(목) 18:00' ('일' 없이 요일 괄호만 붙은 것은 2026-11-23 실측)
_DAY_ONLY = re.compile(
    r"(?:~|∼|～|-|–|—)\s*(?P<d>\d{1,2})\s*(?:일(?!\s*(?:간|이내|동안|소요))(?:\s*\([^)]{1,4}\))?|\.?\s*\([월화수목금토일]\))"
    r"(?:\s*,?\s*(?P<h>\d{1,2})\s*[:시]\s*(?P<mi>\d{2})?)?"
)
# 두 자리 연도 — 한국장학재단·재단 공고문에 많다: '26. 11. 16.(월) · ’26.10.26.(월) · `26. 10. 30.(금)
_Y2 = re.compile(r"['’‘`′´]\s*(\d{2})(?=\s*[.년/\-]\s*\d{1,2}\s*[.월/\-])")
# 따옴표 없는 '26.10.26.(월)' 은 세 덩어리 뒤에 요일 괄호가 있을 때만 — 평점·전화번호·'9. 14.(월)' 과 헷갈리지 않게
_Y2_BARE = re.compile(r"(?<![\d.'’‘`′´])(2[4-9])(?=\s*\.\s*\d{1,2}\s*\.\s*\d{1,2}\s*\.?\s*\([월화수목금토일]\))")
# 요일도 없는 '26. 12. 09. 09:00' — 세 덩어리가 모두 점으로 끝나고 가운데가 달일 때만 ('9. 24. 10. 1.' 의 24 는 앞에 '9.' 가 있다)
_Y2_DOTS = re.compile(r"(?<![\d.'’‘`′´])(?<!\d\. )(2[4-9])(?=\s*\.\s*(?:0?[1-9]|1[0-2])\s*\.\s*(?:0?[1-9]|[12]\d|3[01])\s*\.(?!\s*\d{1,2}\s*\.))")


def _years(text: str) -> str:
    """두 자리 연도를 네 자리로 ('26. → 2026.) — 날짜 규칙이 연도를 '26월'로 읽어 날짜를 통째로 놓치지 않게."""
    text = _Y2.sub(lambda m: "20" + m.group(1), text)
    return _Y2_DOTS.sub(lambda m: "20" + m.group(1), _Y2_BARE.sub(lambda m: "20" + m.group(1), text))


def _mk(y: int, m: int, d: int, h: Optional[str], mi: Optional[str]) -> Optional[str]:
    try:
        if h is not None:
            hh = int(h)
            if hh == 24:                 # '24:00' = 그날 밤 끝
                return datetime(y, m, d, 23, 59).strftime("%Y-%m-%dT%H:%M")
            return datetime(y, m, d, hh, int(mi or 0)).strftime("%Y-%m-%dT%H:%M")
        return date(y, m, d).isoformat()
    except ValueError:
        return None                      # 2월 30일 같은 존재하지 않는 날짜


def parse_date(text: str, default_year: Optional[int] = None) -> Optional[str]:
    """문자열 안의 첫 날짜 → ISO. 연도가 없으면 default_year(없으면 올해)."""
    if not text:
        return None
    text = _years(nfkc(text))
    m = _FULL.search(text)
    if m:
        return _mk(int(m["y"]), int(m["m"]), int(m["d"]), m["h"], m["mi"])
    m = _SHORT.search(text)
    if m:
        return _mk(default_year or date.today().year, int(m["m"]), int(m["d"]), m["h"], m["mi"])
    return None


class _Date(NamedTuple):
    start: int            # 글에서의 자리
    end: int
    iso: str
    year: bool            # 연도를 적었는가
    closes: bool          # 바로 앞 날짜에서 '~' 로 이어진 끝 날짜인가


MAX_CROSS_YEAR_DAYS = 240      # 끝이 앞서 보일 때 다음 해로 읽어도 되는 가장 긴 기간 (F1 과 같은 값) — 이보다 길면 잘못 읽은 것이다
_RANGE = re.compile(r"[^~∼～\-–—]{0,14}(?:[~∼～]|[-–—]|부터)[^~∼～]{0,10}")        # 두 날짜 사이 — '(월) 오전 10시 ~ '
# 날짜 하나 뒤가 이러면 여는 날이다 — '12. 21.(월) ~ 예산 소진 시까지' · '~ 선착순' · '부터 상시'. '18:00 이후 제출 불가' 는 닫는 날이다
_OPEN_END = re.compile(r"\s*(?:부터|이후(?!.{0,30}(?:불가|않|무효|제외|안\s*(?:됩|됨|받)))|[~∼～]|[-–—]\s*(?:예산|소진|선착순|상시|수시|모집|채용|충원|완료|마감|정원|별도|추후))")
_CLOSING = re.compile(r"(?:마감|기한)\s*(?:일시?|일자)?\s*[:：]?\s*$")                 # '신청마감: 9. 18.(금) - 선착순 30명' — 이름표가 닫는 날이라고 말한다
_SAME_DAY_END = re.compile(r"\s*[~∼～\-–—]\s*(오전|오후|낮|밤)?\s*(\d{1,2})\s*[:시]\s*(\d{2})?")        # '12. 21.(월) 09:00 ~ 18:00' · '~ 오후 6시'
# 날만 있는 끝('~ 28.(목)')은 바로 앞이 날짜일 때만 — '12. 28.까지 (우편은 2~3일 걸리므로 …)' 의 3일을 끝으로 읽어 1월 3일 마감이 되지 않게
_UP_TO_DAY = re.compile(r"\s*(?:\([^)\d]{0,6}\)\s*)?(?:(?:오전|오후|낮|밤)\s*)?(?:\d{1,2}\s*[:시]\s*(?:\d{2}\s*분?)?\s*)?(?:부터\s*)?")


def _add_years(iso: str, n: int) -> Optional[str]:
    try:
        d = datetime.fromisoformat(iso)
        return iso.replace(iso[:10], d.date().replace(year=d.year + n).isoformat(), 1)
    except ValueError:                        # 2월 29일
        return None


def _gap(a: str, b: str) -> int:
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def _next_month(iso: str) -> Optional[str]:
    y, m = int(iso[:4]), int(iso[5:7])
    try:
        return iso.replace(iso[:10], date(y + (m == 12), m % 12 + 1, int(iso[8:10])).isoformat(), 1)
    except ValueError:
        return None


def _dates(text: str, year: int) -> list[_Date]:
    """글 속 날짜를 나온 차례대로. 연도가 없으면 앞 날짜의 연도를 물려받고, '12. 28. ~ 1. 8.' 처럼 끝이 앞서면 다음 해로 읽는다."""
    found = [(m.start(), m, "full") for m in _FULL.finditer(text)]
    covered = [m.span() for _, m, _ in found]
    short = [m for m in _SHORT.finditer(text) if not any(s <= m.start() < e for s, e in covered)]
    found += [(m.start(), m, "short") for m in short]
    covered += [m.span() for m in _SHORT.finditer(text)]
    found += [(m.start("d"), m, "day") for m in _DAY_ONLY.finditer(text)
              if not any(s <= m.start("d") < e for s, e in covered)]
    found.sort(key=lambda x: x[0])
    out: list[_Date] = []
    for at, m, how in found:
        if how == "day" and not (out and not out[-1].closes and _UP_TO_DAY.fullmatch(text[out[-1].end:m.start()])):
            continue
        if how == "full":
            year = int(m["y"])
        month = int(out[-1].iso[5:7]) if how == "day" else int(m["m"])
        iso = _mk(year, month, int(m["d"]), m["h"], m["mi"])
        if iso is None:
            continue
        prev = out[-1] if out else None
        closes = prev is not None and (how == "day" or bool(_RANGE.fullmatch(text[prev.end:at])))
        if closes and iso[:10] < prev.iso[:10]:
            if how == "full" and not prev.year:           # '12. 28. ~ 2027. 1. 8.' — 앞 날짜가 그 전 해다
                back = _add_years(prev.iso, -1)
                if back and 0 <= _gap(back, iso) <= MAX_CROSS_YEAR_DAYS:
                    out[-1] = prev._replace(iso=back)
            else:                                         # 연도를 안 적었거나, 두 쪽에 같은 해를 적은 오타('2026. 12. 28. ~ 2026. 1. 8.')
                later = _next_month(iso) if how == "day" else _add_years(iso, 1)
                if later and 0 <= _gap(prev.iso, later) <= MAX_CROSS_YEAR_DAYS:
                    iso = later
        year = int(iso[:4])
        out.append(_Date(at, m.end(), iso, how == "full", closes))
    return out


def has_year(text: Optional[str]) -> bool:
    """날짜에 연도를 적었는가 — '2026학년도 동계 1. 4. ~ 1. 15.' 의 2026 은 날짜의 연도가 아니다."""
    return bool(_FULL.search(_years(nfkc(text))))


def parse_period(text: str, default_year: Optional[int] = None) -> tuple[Optional[str], Optional[str]]:
    """'2026. 8. 12.(수) 09:00 ~ 2026. 9. 9.(수) 18:00' / '9.14.(월)~9.30.(수)' / '~9/16까지' → (start, end).
    뒤쪽 날짜에 연도가 없으면 앞쪽 연도를 물려받는다. 하나만 있으면 end 로 본다('~까지' 가 대부분 종료일) — 다만 바로 뒤가 '~'·'부터' 면
    여는 날이다('12. 21. ~ 예산 소진 시까지' 를 마감으로 읽어 열려 있는 공지를 '마감'으로 접던 것, 2026-12-31)."""
    if not text:
        return None, None
    text = _years(nfkc(text))
    ds = _dates(text, default_year or date.today().year)
    if not ds:
        return None, None
    if len(ds) == 1:
        d, after = ds[0], text[ds[0].end:]
        same_day = _SAME_DAY_END.match(after)
        if same_day:
            half, h, mi = same_day.groups()
            h = str(int(h) + 12) if half in ("오후", "낮", "밤") and int(h) < (12 if half != "낮" else 6) else h
            return d.iso, _mk(int(d.iso[:4]), int(d.iso[5:7]), int(d.iso[8:10]), h, mi) or d.iso
        closing = _CLOSING.search(text[:d.start]) and re.match(r"\s*(?:이후|[-–—])", after)
        if _OPEN_END.match(after) and not closing and not re.search(r"[~∼～]\s*$", text[:d.start]):
            return d.iso, None
        if re.search(r"부터|시작|개시", text) and not re.search(r"까지|마감|종료", text):
            return d.iso, None
        return None, d.iso
    ranges = [i for i, d in enumerate(ds) if d.closes]
    if ranges:            # '~' 로 이어진 것만 기간이다 — 같은 줄의 '(공고일 3. 2. 기준)' 을 끝 날짜로 읽지 않게
        ends = [ds[i].iso for i in ranges] + [d.iso for d in ds if re.match(r"\s*까지", text[d.end:])]
        start, end = ds[ranges[0] - 1].iso, max(ends)
    else:
        start, end = ds[0].iso, ds[-1].iso
        later = _add_years(end, 1) if end[:10] < start[:10] and not ds[-1].year else None
        if later and _gap(start, later) <= MAX_CROSS_YEAR_DAYS:
            end = later
    if end < start:
        start, end = end, start
    return start, end


def nearest_year(start: Optional[str], end: Optional[str], posted: date) -> tuple[Optional[str], Optional[str]]:
    """연도를 적지 않은 기간을 게시일에 가장 가까운 해로 옮긴다 (12월 공지의 '1. 15.까지' = 다음 해 · 1월 공지의 '12. 28. ~ 1. 8.' = 지난해부터).
    게시일보다 앞서 끝나는 쪽은 두 배로 멀게 본다 — 공지에 적힌 날짜는 대개 앞날이다."""
    def cost(s: Optional[str], e: Optional[str]) -> int:
        first, last = to_date(s or e), to_date(e or s)
        if posted < first:
            return (first - posted).days
        if e is not None and posted > last:
            return (posted - last).days * 2
        return 0 if e is not None else (posted - first).days
    best = None
    for n in (0, 1, -1):
        s, e = (_add_years(start, n) if start else None), (_add_years(end, n) if end else None)
        if (start and s is None) or (end and e is None):
            continue
        c = cost(s, e)
        if best is None or c < best[0]:
            best = (c, s, e)
    return (best[1], best[2]) if best else (start, end)


def to_date(iso: Optional[str]) -> Optional[date]:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso).date()
    except ValueError:
        try:
            return date.fromisoformat(iso[:10])
        except ValueError:
            return None


def days_until(iso: Optional[str], today: Optional[date] = None) -> Optional[int]:
    d = to_date(iso)
    if d is None:
        return None
    return (d - (today or date.today())).days


def find_sentence(source_text: str, pattern: str, window: int = 120) -> Optional[str]:
    """정규식이 맞는 지점을 포함하는 원문 한 줄(또는 주변 window 글자) — 규칙 추출의 근거(인용)."""
    m = re.search(pattern, source_text)
    if not m:
        return None
    line_start = source_text.rfind("\n", 0, m.start()) + 1
    line_end = source_text.find("\n", m.end())
    line_end = len(source_text) if line_end == -1 else line_end
    line = source_text[line_start:line_end].strip()
    if len(line) > window * 2:
        a = max(m.start() - window, line_start)
        b = min(m.end() + window, line_end)
        line = source_text[a:b].strip()
    return line or None


def lines(text: str) -> list[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def semester_of(d: date) -> str:
    """학기 이름 — 이력 탭 묶음용 (3~8월 1학기, 9~2월 2학기)."""
    if 3 <= d.month <= 8:
        return f"{d.year}-1"
    return f"{d.year if d.month >= 9 else d.year - 1}-2"
