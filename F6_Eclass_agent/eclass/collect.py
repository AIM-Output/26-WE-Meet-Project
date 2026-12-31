"""e클래스 수집기 — 저장된 SSO 세션으로 본인 수강 과목의 자료·공지·과제·마감 일정을 모은다. (F6-R01~R07)

**playwright · bs4 가 있는 python 으로 돈다** (앱 실행 파일 / 개발 venv). 직접 부르지 말고 runner(`python -m eclass sync`)를 거친다
— 잠금·실행 이력·재시도·원장 반영(reconcile)이 거기 있다.

- 브라우저를 띄우지 않고 HTTP 요청만 사용 (서버 부하 최소화)
- 요청 간격 config.REQUEST_INTERVAL, 동시성 1
- 다운로드 전에 확장자를 검사해 동영상 등은 요청 자체를 하지 않음
- 동영상(vod)은 재생 화면을 열지 않는다 — 과목 화면의 출석인정 마감 + 진도 현황의 진도율(시청 완료)만, 학생 글이 올라오는 게시판은 건드리지 않음
- 공지마다 게시판을 새로 만드는 과목은 게시판 이름과 설명을 글 하나로 읽는다 (boards.py, F6-R74~R77)
- 퀴즈는 마감 일시만 (문제·응시 여부는 저장하지 않는다, F6-R07)
- 세션이 만료되면 C3 의 reauthenticate(쿠키 복구 → 저장된 자격증명 무인 로그인)를 1회, 그래도 안 되면 EXIT_LOGIN
- 학생이 e클래스를 어느 언어로 쓰든 같은 결과 (F6-R08, 2026-12-03) — 수집 세션은 한국어(config.LANG), 제출·채점은 Moodle 상태
  클래스로(assignment_state), 완료 판정 done 은 여기서 정해 JSON 에 적는다(원장은 그것을 믿는다)

결과물 (data/ 아래):
  <과목>/<활동>/<파일>              강의자료 파일
  <과목>/게시판/<게시판>/<날짜>_<제목>.md   공지·자료실 글 (+첨부) — 게시판 이름에 적은 공지는 '이름에 적은 공지' 폴더에
  <과목>/과제/<과제>.md              과제 설명·첨부·마감·제출상태
  deadlines.md / deadlines.json     마감 일정 (캘린더 + 과제 + 퀴즈, 날짜순) + semester = e클래스 목록의 학기 {'id': '2026-W', 'label': '2026년 겨울학기'}
  assignments.json                  과제 전체
  courses.json                      과목·활동 목록 (동영상 제목 포함) + read_at(과목 화면을 마지막으로 읽은 때) — e클래스 '나의 강의실'에 지금 있는 것(이번 학기)
  courses_past.json                 함께 본 '방금 끝난 학기' 과목·활동 (끝난 뒤 TERM_GRACE_DAYS 까지, F6-R63)
  manifest.json                     내려받은 파일·글 목록
  posts_checked.json                받은 글과 이름이 공지인 게시판마다 마지막으로 다시 읽은 때 (recheck_posts · collect_board)
"""
from __future__ import annotations

import json
import hashlib
import re
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from bs4 import BeautifulSoup, Comment

from . import boards
from . import config as C
from .atomic import write_text as atomic_write_text
from .semesters import terms

MOD_RE = re.compile(r"/mod/([a-z0-9_]+)/view\.php\?id=(\d+)")
UNSAFE_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')
# 날짜 — 수집 화면은 한국어로 고정하지만(config.LANG), 과목이 언어를 정해 두면 그 과목 화면은 그 언어로 온다.
# 2026-12-03 실측: 일 '2026年 12月 2日(水曜日) 16:00' · 중 '2026年12月2日 星期三 16:00' · 영 캘린더 'Monday, 30 November, 00:00'(해 없음)
# 시각 — 캘린더 설정이 12시간제면 오전·오후가 앞이나 뒤에 붙는다('내일, 오후 11:59' · '내일, 11:59 PM'). 빠뜨리면 마감을 12시간 앞당겨 읽는다 (2026-12-31)
_AP = r"(오전|오후|午前|午後|上午|下午|[ap]\.?m\.?(?![a-z]))"
_CLOCK = rf"(?:{_AP}\s*)?(\d{{1,2}}):(\d{{2}})(?:\s*{_AP})?"
KDATE = re.compile(r"(?:(\d{4})\s*[년年]\s*)?(\d{1,2})\s*[월月]\s*(\d{1,2})\s*[일日]"
                   rf"(?:\s*\([^)]*\)|\s*(?:星期|周)[一二三四五六日天])?\s*,?\s*{_CLOCK}", re.I)
ISODATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})[ T](\d{1,2}):(\d{2})")     # 과제 화면은 '2026-10-5 00:00' 처럼 0 을 안 붙인다
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_HM = r"(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?"
EN_DMY = re.compile(rf"\b(\d{{1,2}})\s+{_MON}\s*,?\s*(?:(\d{{4}})\s*,?\s*)?{_HM}", re.I)     # 7 December 2026, 11:59 PM
EN_MDY = re.compile(rf"\b{_MON}\s+(\d{{1,2}})\s*,?\s*(?:(\d{{4}})\s*,?\s*)?{_HM}", re.I)     # December 7, 2026, 11:59 PM
RELDATE = re.compile(rf"(오늘|내일|모레|어제|today|tomorrow|yesterday|今日|明日|昨日|今天|明天|昨天)\s*,?\s*{_CLOCK}", re.I)
REL_DAYS = {"오늘": 0, "내일": 1, "모레": 2, "어제": -1, "today": 0, "tomorrow": 1, "yesterday": -1,
            "今日": 0, "明日": 1, "昨日": -1, "今天": 0, "明天": 1, "昨天": -1}
DUE_FMT = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
ALL_PARTS = ("files", "boards", "assign", "deadlines")
POSTS_VERSION = 1           # 올리면 저장해 둔 글을 한 번 훑어 다시 받을 것을 고른다 (Sync._flag_suspect_posts)
QUIZ_CLOSE_WORDS = ("종료", "마감", "닫", "close", "終了", "締め切", "关闭", "结束", "截止")

# 네트워크 문제로 볼 오류 문구 (Playwright/Node 소켓 오류 · Chromium net:: 오류)
NETWORK_HINTS = ("ENOTFOUND", "EAI_AGAIN", "ECONNREFUSED", "ECONNRESET", "ETIMEDOUT", "ENETUNREACH", "EHOSTUNREACH",
                 "ERR_INTERNET_DISCONNECTED", "ERR_NAME_NOT_RESOLVED", "ERR_CONNECTION", "ERR_NETWORK", "ERR_TIMED_OUT",
                 "ERR_ADDRESS_UNREACHABLE", "socket hang up", "Timeout", "timed out", "getaddrinfo")


class SessionExpired(Exception):
    pass


class NetworkError(Exception):
    pass


class PageUnavailable(NetworkError):
    """화면 하나가 서버 오류(5xx · 429)이거나 시간 안에 오지 않았다 — 잠시 뒤 다시 하면 되는 일이라 연결 실패와 같이 다룬다.
    어느 화면인지(url)를 들고 있어, 같은 화면이 계속 그러면 그 화면만 건너뛴다(Sync._soft)."""

    def __init__(self, url: str, why: str):
        super().__init__(why)
        self.url = url


class PageRefused(RuntimeError):
    """화면 하나가 없거나(404) 나에게 열려 있지 않다(403) — 다시 해도 같으므로 그 화면만 건너뛴다."""


class SkippedAttachment(Exception):
    """미디어/허용 용량 초과 등 다시 요청해도 내려받지 않을 파일."""


def server_busy(status: int) -> bool:
    return status == 429 or status >= 500


def is_network_error(e: BaseException) -> bool:
    if isinstance(e, (NetworkError, ConnectionError, TimeoutError)):
        return True
    if isinstance(e, OSError):
        return False                # 파일 오류 — 'FileNotFoundError' 에 'enotfound' 가 들어 있어 연결 실패로 세고 수집을 통째로 멈췄다 (2026-12-31)
    msg = f"{type(e).__name__}: {e}"
    return any(h.lower() in msg.lower() for h in NETWORK_HINTS)


def network_error_kind(e: BaseException) -> str:
    """오류 원문에는 요청 URL이 포함될 수 있으므로 UI에는 종류만 전달한다."""
    msg = f"{type(e).__name__}: {e}".lower()
    return "timeout" if any(x in msg for x in ("timeout", "timed out", "etimedout", "err_timed_out")) else "network"


def attachment_error_reason(e: BaseException) -> str:
    if is_network_error(e):
        return network_error_kind(e)
    return "unavailable"


# ---------------------------------------------------------------- 유틸

def sanitize(name: str, limit: int = 80) -> str:
    name = UNSAFE_CHARS.sub("_", name).strip(" ._")
    return (name or "unnamed")[:limit]


def folder_name(name: str) -> str:
    """과목·활동 이름 → 폴더 이름. 80자에서 자른 끝이 공백·마침표면 뗀다 — Windows 는 폴더를 만들 때 끝의 공백을 떼고, 그 안의 파일을
    찾을 때는 떼지 않아 '없는 폴더'가 된다. 그런 이름의 자료 하나로 수집이 매번 멈췄다 (2026-12-31)."""
    return sanitize(name).rstrip(" .")


def text_of(el, sep: str = " ") -> str:
    return el.get_text(sep, strip=True) if el else ""


def file_key(url: str) -> str:
    """파일을 식별하는 경로. Moodle 은 /pluginfile.php/ctx/.../이름.ext 형식과
    /pluginfile.php?file=/ctx/.../이름.ext 형식(유비온)을 둘 다 쓴다."""
    p = urlparse(url)
    q = parse_qs(p.query)
    if q.get("file"):
        return unquote(q["file"][0])
    return unquote(p.path)


def ext_of(url: str) -> str:
    return Path(file_key(url)).suffix.lower()


def filename_of(url: str) -> str:
    """내려받을 파일 이름. 80자를 넘으면 확장자는 두고 앞을 줄인다 — 그냥 자르면 확장자가 없어져 자료 화면에 나오지 않았다 (2026-12-31)."""
    name = sanitize(Path(file_key(url)).name, limit=1000)
    if len(name) <= 80:
        return name
    suffix = Path(name).suffix
    return name[:80 - len(suffix)].rstrip(" .") + suffix


def rel_path(p: Path) -> str:
    """manifest·assignments 에 적는 경로 — data 폴더의 부모 기준 ('data\\<과목>\\…')."""
    return str(p.resolve().relative_to(C.DATA_DIR.resolve().parent))


def abs_path(rel: str) -> Path:
    return C.DATA_DIR.parent / str(rel).replace("\\", "/")


def cmid_of(url: str) -> str:
    """활동 링크(/mod/<mod>/view.php?id=N) → N. 아니면 ''."""
    m = MOD_RE.search(url or "")
    return m.group(2) if m else ""


def mod_of(url: str) -> str:
    m = MOD_RE.search(url or "")
    return m.group(1) if m else ""


def _year_near(mo: int, d: int, today: date) -> int:
    """해를 안 적은 날짜(영어·중국어 캘린더 '30 November') — 오늘에서 가장 가까운 해."""
    best, gap = today.year, None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            g = abs((date(y, mo, d) - today).days)
        except ValueError:
            continue
        if gap is None or g < gap:
            best, gap = y, g
    return best


def _hour(h: int, ampm: str | None) -> int:
    w = (ampm or "").lower()
    if w and (w in ("오후", "午後", "下午") or w.startswith("p")) and h < 12:
        return h + 12
    if w and (w in ("오전", "午前", "上午") or w.startswith("a")) and h == 12:
        return 0
    return h


def _stamp(day: str, h: int, mi: int) -> str:
    """'YYYY-MM-DD HH:MM' — '24:00' 은 다음 날 00:00 이다."""
    if h == 24 and mi == 0:
        try:
            day, h = (date.fromisoformat(day) + timedelta(days=1)).isoformat(), 0
        except ValueError:
            pass
    return f"{day} {h:02d}:{mi:02d}"


def parse_kdate(text: str, today: date) -> str:
    """'2026년 9월 15일(화요일), 23:59' / '2026년 9월 15일 오후 11:59' / '내일, 23:59' / '2026-10-5 00:00' → 'YYYY-MM-DD HH:MM'.
    과목이 언어를 정해 둔 화면의 '2026年 12月 2日(水曜日) 16:00' · '2026年12月2日 星期三 16:00' · 'Monday, 7 December 2026, 11:59 PM'
    도 읽는다(해가 빠졌으면 오늘에서 가까운 해). 못 읽으면 원문."""
    text = text or ""
    m = KDATE.search(text)
    if m:
        mo, d = int(m.group(2)), int(m.group(3))
        y = int(m.group(1)) if m.group(1) else _year_near(mo, d, today)
        return _stamp(f"{y:04d}-{mo:02d}-{d:02d}", _hour(int(m.group(5)), m.group(4) or m.group(7)), int(m.group(6)))
    m = ISODATE.search(text)
    if m:
        y, mo, d, h, mi = map(int, m.groups())
        return _stamp(f"{y:04d}-{mo:02d}-{d:02d}", h, mi)
    for rx, day_first in ((EN_DMY, True), (EN_MDY, False)):
        m = rx.search(text)
        if m:
            d, mon = (int(m.group(1)), m.group(2)) if day_first else (int(m.group(2)), m.group(1))
            mo = MONTHS.index(mon.lower()[:3]) + 1
            y = int(m.group(3)) if m.group(3) else _year_near(mo, d, today)
            return f"{y:04d}-{mo:02d}-{d:02d} {_hour(int(m.group(4)), m.group(6)):02d}:{int(m.group(5)):02d}"
    m = RELDATE.search(text)
    if m:
        d = today + timedelta(days=REL_DAYS[m.group(1).lower()])
        return _stamp(d.isoformat(), _hour(int(m.group(3)), m.group(2) or m.group(5)), int(m.group(4)))
    return text.strip()


def quiz_close(soup: BeautifulSoup, today: date) -> str:
    """퀴즈 첫 화면에서 종료(마감) 일시만 읽는다 — 'YYYY-MM-DD HH:MM' 또는 ''. 문제·응시 기록은 보지 않는다(F6-R07).
    Moodle 은 '.quizinfo' 에 '이 퀴즈는 2026년 9월 28일(월요일), 23:59에 종료됩니다' / '종료 일시: …' 식으로 적는다."""
    box = soup.select_one(".quizinfo") or soup.select_one("#region-main") or soup
    for line in box.get_text("\n", strip=True).splitlines():
        if any(w in line.lower() for w in QUIZ_CLOSE_WORDS):
            v = parse_kdate(line, today)
            if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", v):
                return v
    return ""


def parse_assignment_status(soup: BeautifulSoup) -> dict[str, str]:
    """과제 화면의 제출 상태 표 → {제출 여부, 채점 상황, 종료 일시, …} (화면 글자 그대로 — 기록·설명용).
    제출했는지·마감은 언어와 무관하게 assignment_state 로 읽는다."""
    status: dict[str, str] = {}
    for tr in soup.select("table.generaltable tr"):
        cells = tr.select("th, td")
        if len(cells) >= 2:
            k, v = text_of(cells[0]), text_of(cells[1])
            if k and "___" not in v:          # 템플릿 잔여물 제외
                status[k] = v
    return status


# 제출 상태 표의 칸 이름 — e클래스가 고를 수 있는 네 언어(한·영·일·중) 그대로 (2026-12-03 실측. 과목이 언어를 정해 두면 그 언어로 온다)
ASSIGN_LABELS = {
    "status": ("제출 여부", "submission status", "提出ステータス", "作业状态", "提交状态"),
    "grading": ("채점 상황", "grading status", "評定ステータス", "评分状态"),
    "due": ("종료 일시", "due date", "終了日時", "到期日期", "截止日期", "截止时间"),
    "remaining": ("마감까지 남은 기한", "time remaining", "残り時間", "剩余时间"),
}
EXTENSION_WORDS = ("연장", "extension", "延長", "延期")              # 학생 한 명에게 준 연장 기한 — 있으면 그것이 마감이다
SUBMITTED_TIME_CLASSES = ("earlysubmission", "latesubmission")     # '과제 제출이 … 빨랐습니다/늦었습니다' — 냈다는 뜻
# 화면에 보일 제출 상태 (원장 status). 완료(done)는 글자가 아니라 assignment_done 으로 정한다
STATE_LABELS = {"submitted": "제출 완료", "draft": "임시 저장 (미제출)", "reopened": "재제출 요청", "new": "제출 안 함"}
GRADED_LABEL = "채점 완료"
_DRAFT_WORDS = ("임시", "초안", "draft", "下書き", "草稿")
_REOPEN_WORDS = ("재개", "다시 열", "재제출", "reopened", "再開", "重新打开")


def _row_label(cell) -> str:
    return re.sub(r"\s+", " ", text_of(cell)).strip().lower()


def _state_from_text(value: str) -> str:
    """제출 여부 칸에 상태 클래스가 없을 때만 — 글자로 짐작한다."""
    from .reconcile import is_submitted
    v = (value or "").lower()
    if any(w in v for w in _DRAFT_WORDS):
        return "draft"
    if any(w in v for w in _REOPEN_WORDS):
        return "reopened"
    return "submitted" if is_submitted(value) else "new"


def _graded_from_text(value: str) -> bool:
    v = (value or "").replace(" ", "").lower()
    if any(w in v for w in ("되지않", "않음", "notgraded", "未評定", "未评分")):
        return False
    return any(w in v for w in ("채점됨", "채점완료", "graded", "評定済", "已评分"))


def assignment_state(soup: BeautifulSoup, today: date) -> dict:
    """과제 화면 → 언어와 무관한 제출 상태 {state, graded, due, remaining, teacher}.

    Moodle 은 제출 상태 표의 값 칸에 **상태 클래스**를 붙인다 — 화면 언어가 바뀌어도 같다(2026-12-03 한·영·일·중 실측).
    예전에는 '제출 여부'·'종료 일시' 같은 한국어 글자만 읽어, e클래스를 영어·일본어·중국어로 쓰는 학생은 낸 과제가 모두 미제출이었다.
      제출 여부  submissionstatus<submitted|draft|reopened|new>   ('제출 안 함'(시도 없음)은 클래스가 없다)
      채점 상황  submissiongraded / submissionnotgraded
      남은 기한  earlysubmission · latesubmission (냈다) / overdue (안 냈는데 지났다)
    글자(제출 완료 · Submitted for grading · 評定のために提出済み · 已提交请评分)는 클래스가 없을 때만 본다.
    종료 일시는 네 언어의 칸 이름으로 찾고, 학생에게 준 연장 기한이 있으면 그것이 마감이다.
    teacher: 제출 상태 표 없이 '채점 요약'만 있는 화면 — 그 과목의 조교·교수라 내 할 일이 아니다."""
    box = soup.select_one(".submissionstatustable")
    teacher = box is None and soup.select_one(".gradingsummary, .gradingsummarytable") is not None
    state, graded, due, ext, remaining, hint = "", None, "", "", "", False
    for tr in (box or soup).select("table.generaltable tr"):
        cells = tr.select("th, td")
        if len(cells) < 2:
            continue
        label, cell = _row_label(cells[0]), cells[1]
        cls = cell.get("class") or []
        value = text_of(cell)
        st = next((c[len("submissionstatus"):] for c in cls if c.startswith("submissionstatus")), None)
        if st is not None:
            state = st or "new"
        elif label in ASSIGN_LABELS["status"] and not state:
            state = _state_from_text(value)
        if "submissiongraded" in cls or "submissionnotgraded" in cls:
            graded = "submissiongraded" in cls
        elif label in ASSIGN_LABELS["grading"] and graded is None:
            graded = _graded_from_text(value)
        if any(c in cls for c in (*SUBMITTED_TIME_CLASSES, "overdue")) or label in ASSIGN_LABELS["remaining"]:
            remaining = value
            hint = hint or any(c in cls for c in SUBMITTED_TIME_CLASSES)
        if label in ASSIGN_LABELS["due"] or any(w in label for w in EXTENSION_WORDS):
            when = parse_kdate(value, today)
            if DUE_FMT.fullmatch(when):
                if label in ASSIGN_LABELS["due"]:
                    due = when
                else:
                    ext = when
    if not state:
        state = "submitted" if hint else "new"
    return {"state": state, "graded": bool(graded), "due": ext or due, "remaining": remaining, "teacher": teacher}


def assignment_done(state: str, graded: bool) -> bool:
    """e클래스 기준으로 끝난 과제인가. 제출 완료, 또는 **채점된 과제**(성적 공지용 과제 · 종이·발표로 내 오프라인 채점 —
    e클래스에 제출물이 없어도 할 일이 아니다, F6-R25 '채점 완료'). 단 교수가 다시 열어 준 시도(재제출 요청)는 아직 할 일이다.
    임시 저장(제출 버튼을 안 누름)은 미제출이다 — 교수에게 제출로 보이지 않는다."""
    return state == "submitted" or (graded and state != "reopened")


def assignment_label(state: str, graded: bool) -> str:
    if state != "submitted" and assignment_done(state, graded):
        return GRADED_LABEL
    return STATE_LABELS.get(state, STATE_LABELS["new"])


CLOCK_ONLY = re.compile(_CLOCK, re.I)


# 한 번 열고 한 번 닫는 활동 — 캘린더 일정이 여럿이면 '시작'과 '종료'다. 나머지는 여러 번 하는 것이라 끝을 마감으로 보지 않는다:
# 출석부 · 화상 강의는 수업마다 일정이 하나씩이라, 수업이 지날 때마다 '마감 연장' 알림이 갔다 (2026-12-31)
OPEN_CLOSE = frozenset({"quiz", "choice", "feedback", "questionnaire", "lesson", "scorm", "data"})


def _event_end(end: str, start: str, today: date) -> str:
    """여닫는 활동의 끝 시각. 시작과 같은 날이면 캘린더는 시각만 적는다('12월 30일(수요일), 14:00 » 16:00') — 날짜는 시작의 것이다.
    예전에는 '16:00' 을 날짜로 읽지 못해 그날 열고 닫는 퀴즈의 마감이 비었다 (2026-12-31)."""
    m = CLOCK_ONLY.fullmatch(end)
    if m and DUE_FMT.fullmatch(start):
        return _stamp(start[:10], _hour(int(m.group(2)), m.group(1) or m.group(4)), int(m.group(3)))
    return parse_kdate(end, today)


def parse_calendar(soup: BeautifulSoup, today: date) -> list[dict]:
    """캘린더 '다가오는 일정' → [{name, url, type, course, start, end, cmid, mod}]."""
    events: list[dict] = []
    for div in soup.select("div.event"):
        a = div.select_one("h3.referer a") or div.select_one("h3 a")
        if a is None:
            continue
        icon = div.select_one("img.icon")
        parts = [x.strip() for x in text_of(div.select_one(".date")).split("»")]
        url = urljoin(C.BASE_URL, a.get("href", ""))
        start = parse_kdate(parts[0], today) if len(parts) > 1 else ""
        mod = mod_of(url)
        ev = {
            "name": text_of(a), "url": url,
            "type": (icon.get("title") or icon.get("alt") or "") if icon is not None else "",
            "course": text_of(div.select_one(".course a")),
            "start": start,
            "end": _event_end(parts[-1], start, today) if mod in OPEN_CLOSE else parse_kdate(parts[-1], today),
            "cmid": cmid_of(url), "mod": mod,
        }
        if ev not in events:
            events.append(ev)
    return events


class Client:
    """레이트리밋 + 세션 만료 감지가 붙은 얇은 HTTP 클라이언트."""

    def __init__(self, req, renew=None):
        self.req = req
        self._renew = renew             # 로그인 화면으로 튕기면 부른다 — 로그인된 요청 창구를 돌려준다(정말 풀렸으면 새것)
        self._last = 0.0
        self.requests = 0

    def _throttle(self):
        wait = C.REQUEST_INTERVAL - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.requests += 1

    @staticmethod
    def _check_session(url: str):
        if "sso.jnu.ac.kr" in url or "idpm.jnu.ac.kr" in url or "/login/" in url:
            raise SessionExpired(url)

    def _logged_in(self, call):
        """call() — 도중에 로그인이 풀렸으면 다시 로그인하고 같은 요청부터 이어 간다. 앞서 읽은 것은 그대로 쓴다 (F6-R13, 2026-12-31)."""
        try:
            return call()
        except SessionExpired:
            if self._renew is None:
                raise
        self._throttle()
        req = self._renew(self.req)
        if req is not self.req:
            self.req = req
            self._throttle()
            req.get(C.COURSE_LIST_URLS[0])          # 새 세션도 한국어 화면으로 (config.LANG)
        try:
            return call()
        except SessionExpired:
            raise RuntimeError("로그인은 되어 있는데 이 화면만 로그인 화면으로 넘어갑니다") from None

    def get(self, url: str, timeout: float | None = None):
        return self._logged_in(lambda: self._get(url, timeout))

    def _get(self, url: str, timeout: float | None):
        self._throttle()
        r = self.req.get(url, timeout=timeout) if timeout else self.req.get(url)
        self._check_session(r.url)
        return r

    def head(self, url: str) -> dict:
        """본문 없이 응답 머리만 (파일 올린 시각용)."""
        return self._logged_in(lambda: self._head(url))

    def _head(self, url: str) -> dict:
        self._throttle()
        r = self.req.fetch(url, method="HEAD")
        self._check_session(r.url)
        if r.status >= 400:
            raise RuntimeError("첨부파일 정보 요청 실패")
        return dict(r.headers)

    def resolve(self, url: str, hops: int = 5):
        """리다이렉트를 한 단계씩 따라가되, 목적지가 파일(pluginfile.php)이면
        내려받지 않고 ("file", url, None) 을 돌려준다. 확장자 검사를 다운로드
        전에 하기 위함. 일반 페이지면 ("page", url, response).
        오류 화면(4xx · 5xx)은 페이지로 돌려주지 않고 오류를 올린다 — 그대로 읽으면 과목이 비고 과제가 '사라짐'이 되고 빈 글이
        저장됐다 (2026-12-31)."""
        return self._logged_in(lambda: self._resolve(url, hops))

    def _resolve(self, start: str, hops: int):
        url = start
        for _ in range(hops):
            self._throttle()
            try:
                r = self.req.get(url, max_redirects=0)
            except Exception as e:
                if is_network_error(e) and network_error_kind(e) == "timeout":
                    raise PageUnavailable(start, "응답이 시간 안에 오지 않았습니다 (timeout)") from e
                raise
            if 300 <= r.status < 400:
                loc = urljoin(url, r.headers.get("location", ""))
                self._check_session(loc)
                if "pluginfile.php" in loc:
                    return "file", loc, None
                url = loc
                continue
            self._check_session(r.url)
            if server_busy(r.status):
                raise PageUnavailable(start, f"서버 응답 {r.status}")
            if r.status >= 400:
                raise PageRefused(f"화면을 열지 못했습니다 (응답 {r.status})")
            return "page", url, r
        raise RuntimeError(f"리다이렉트 과다: {url}")

    def page(self, url: str) -> BeautifulSoup | None:
        kind, _, r = self.resolve(url)
        return BeautifulSoup(r.text(), "html.parser") if kind == "page" else None


# ---------------------------------------------------------------- 탐색

def parse_course_list(soup: BeautifulSoup) -> list[dict] | None:
    """과목 목록 화면 → [{id, name, url}]. '나의 강의실' 표(div.course_lists)는 있는데 과목이 없으면 [] — 수강 과목이 없는 학기
    (휴학 · 방학 중 학기가 바뀐 때)는 오류가 아니다(2026-12-03 G7 점검 — 예전엔 '화면 구조 변경 의심'으로 수집이 계속 실패했다).
    표도 과목도 없으면 None (화면 구조가 바뀐 것). 표가 있으면 그 안의 링크만 센다 — 머리글 메뉴의 다른 학기 과목이 섞이지 않게."""
    boxes = soup.select("div.course_lists") or soup.select("tbody.my-course-lists")
    courses: dict[str, dict] = {}
    for box in boxes or [soup]:
        for a in box.select('a[href*="course/view.php?id="]'):
            href = urljoin(C.BASE_URL, a.get("href", ""))
            cid = parse_qs(urlparse(href).query).get("id", [""])[0]
            if not cid.isdigit() or cid == "1":  # id=1 은 사이트 홈
                continue
            name = text_of(a)
            cur = courses.get(cid)
            if cur is None or len(name) > len(cur["name"]):
                courses[cid] = {"id": cid, "name": name, "url": f"{C.BASE_URL}/course/view.php?id={cid}"}
    for v in courses.values():
        v["name"] = v["name"] or f"course_{v['id']}"
    if courses:
        return list(courses.values())
    return [] if boxes else None


class CourseList(list):
    """과목 목록 + 그 화면 머리글의 학기 글자('2026년 겨울학기'). e클래스는 종강 며칠 뒤 목록을 통째로 새 학기로 바꾼다."""
    label: str = ""

    @property
    def semester(self) -> dict | None:
        """{'id': '2026-W', 'label': '2026년 겨울학기'} — 머리글을 못 읽었으면 None (semesters.list_semester 가 짐작한다)."""
        sid = terms.from_eclass(self.label)
        return {"id": sid, "label": self.label} if sid else None


def find_courses(c: Client) -> CourseList | None:
    """수강 과목. [] = 이번 학기 수강 과목 없음(정상), None = 과목 목록 화면을 알아보지 못함(오류)."""
    for list_url in C.COURSE_LIST_URLS:
        try:
            soup = c.page(list_url)
        except RuntimeError as e:                   # 이 주소만 안 열린다(4xx) — 다음 후보로. 연결·서버 오류와 로그인 만료는 위로 올라간다
            print(f"   ! 과목 목록: {e}")
            continue
        if soup is None:
            continue
        courses = parse_course_list(soup)
        if courses is None:
            continue
        out = CourseList(courses)
        out.label = text_of(soup.select_one(".course_semester .current_year"))
        print(f"[과목 목록] {list_url} -> {len(out)}개" + (f" ({out.label})" if out.label else ""))
        return out
    return None


SECTION_ID = re.compile(r"^section-(\d+)$")


def activity_title(a) -> str:
    """활동 링크 → 활동 이름. Moodle 은 이름에 모듈 이름이 안 들어 있으면 화면 낭독용 꼬리(.accesshide)를 붙인다 —
    'os13-filesystem02 동영상' · '레포트 1 과제' · '공지사항 게시판' (영어 화면은 ' VOD' · ' Assignment' · ' Board', 2026-12-03 실측).
    진도 현황·캘린더는 꼬리 없이 적는다 → 동영상 짝짓기와 과제·동영상·퀴즈 이름은 이것으로 한다."""
    inst = a.select_one(".instancename")
    if inst is not None:
        hidden = {id(h) for h in inst.select(".accesshide")}
        words = [str(s) for s in inst.find_all(string=True)
                 if not isinstance(s, Comment) and not any(id(p) in hidden for p in s.parents)]
        title = " ".join(" ".join(words).split())
        if title:
            return title
    return " ".join(text_of(a).split())


def section_of(el) -> int | None:
    """활동이 든 섹션 번호 (li#section-N) — 진도 현황 표의 '주' 칸과 같은 번호다(2026-12-03 실측: 14 = '14주차', 15 = '보강')."""
    li = el.find_parent("li", id=SECTION_ID)
    return int(SECTION_ID.match(li["id"]).group(1)) if li is not None else None


class Activities(dict):
    """과목 화면의 활동 {활동 번호: {…}} + 그 화면에 적힌 교수·조교의 이름 — 게시판에서 누가 쓴 글인지 가를 때만 쓰고 파일에 적지 않는다."""
    staff: frozenset[str] = frozenset()


def parse_activities(soup: BeautifulSoup) -> dict[str, dict]:
    """과목 화면 → 모든 활동 (cmid → {mod, cmid, name, title, section, url[, vodStart, vodEnd, length][, board]}). 사이트 공용 게시판은 제외.
    name 은 링크 글자 전체(예전 그대로 — 자료·글·과제 설명을 받아 두는 폴더·파일 이름이라 바꾸지 않는다), title 은 꼬리를 뗀 이름.
    과목 화면 위쪽의 '이번 주' 상자(course_box_current)는 그 주 섹션을 한 번 더 보여 준다(2026-12-03 실측) — 활동 순서가
    섹션 순서와 같도록 전체 섹션 목록을 먼저 읽는다 (예전엔 이번 주 동영상이 맨 앞에 와 같은 이름의 동영상 진도가 한 주씩 밀렸다)."""
    anchors = sorted(soup.select('a[href*="/mod/"]'), key=lambda a: a.find_parent(class_="course_box_current") is not None)
    acts: dict[str, dict] = {}
    for a in anchors:
        href = urljoin(C.BASE_URL, a.get("href", ""))
        m = MOD_RE.search(href)
        if not m:
            continue
        mod, cmid = m.groups()
        if mod == "ubboard" and int(cmid) < 100:   # 이용안내/Q&A/FAQ (사이트 공용)
            continue
        name = " ".join(text_of(a).split())
        cur = acts.get(cmid)
        if cur is None or len(name) > len(cur["name"]):
            section = section_of(a)
            acts[cmid] = {"mod": mod, "cmid": cmid, "name": name or f"{mod}_{cmid}",
                          "title": activity_title(a) or name or f"{mod}_{cmid}",
                          "section": section if section is not None else (cur or {}).get("section"),
                          "url": f"{C.BASE_URL}/mod/{mod}/view.php?id={cmid}"}
            if mod in C.VIDEO_MODULES:
                li = a.find_parent("li")
                acts[cmid].update(vod_period(text_of(li.select_one(".displayoptions")) if li else ""))
            elif mod == "ubboard":
                acts[cmid]["board"] = boards.kind_of(a)
    return acts


def find_activities(c: Client, course: dict) -> dict[str, dict]:
    """과목 페이지의 모든 활동 — parse_activities. 활동이 있던 과목인데 과목 화면이 아닌 것(점검 안내 등)이 왔으면 오류를 올린다 —
    '활동이 없는 과목'으로 읽으면 그 과목의 과제가 모두 '사라짐'이 된다 (2026-12-31)."""
    soup = c.page(course["url"])
    acts = Activities(parse_activities(soup) if soup is not None else {})
    if not acts and not (soup and soup.select_one('[id^="section-"], .course-content')) and _saved_courses().get(course["id"], {}).get("activities"):
        raise RuntimeError("과목 화면이 아닙니다")
    if soup is not None:
        acts.staff = boards.staff_of(soup)
    return acts


PERIOD_RE = re.compile(r"(\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d{2})(?::\d{2})?\s*~\s*(\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d{2})(?::\d{2})?")
CLOCK_RE = re.compile(r"\b(\d{1,3}:\d{2}(?::\d{2})?)\b\s*$")


def vod_period(text: str) -> dict:
    """과목 화면 동영상 옆 표시 '2026-09-01 00:00:00 ~ 2026-09-15 23:59:00, 13:40' → 출석인정 기간·길이.
    처음 나오는 기간이 출석인정 기간이다(진도 현황의 data-sterm/eterm 과 같다, 2026-10-02 실측). 뒤에 지각 기간이 붙어도 쓰지 않는다."""
    out = {"vodStart": "", "vodEnd": "", "length": ""}
    m = PERIOD_RE.search(text or "")
    if m:
        out["vodStart"] = parse_kdate(m.group(1), date.today())
        out["vodEnd"] = parse_kdate(m.group(2), date.today())
    lm = CLOCK_RE.search((text or "").replace(",", " "))
    if lm and (not m or lm.start() > m.end() - 1):
        out["length"] = lm.group(1)
    return out


def _clock_seconds(s: str) -> int:
    parts = [int(x) for x in (s or "").split(":") if x.isdigit()]
    if not parts:
        return 0
    while len(parts) < 3:
        parts.insert(0, 0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


# 진도 현황 표의 칸 — 강의 자료(이름) 칸에서 몇 칸 뒤인지를 머리글로 찾는다. 머리글을 못 읽으면 2026-10-02 실측 순서
# (콘텐츠 길이 · 출석인정 요구시간 · 최대 학습위치 · 진도율)
# 영어 화면 머리글은 'Week · Resources · Contens time · Required · 최대 학습위치 · Progress'(2026-12-03 실측, 오타 그대로)
PROGRESS_HEADS = {"name": ("강의자료", "학습자료", "콘텐츠명", "자료명", "resources", "resource"),
                  "length": ("콘텐츠길이", "동영상길이", "길이", "contenstime", "contentstime", "contenttime", "length"),
                  "required": ("출석인정요구시간", "인정요구시간", "요구시간", "required", "requiredtime"),
                  "progress": ("진도율", "진행률", "progress"),
                  "attend": ("출석", "출석여부", "출석인정", "인정여부", "attendance")}
PROGRESS_FALLBACK = {"length": 1, "required": 2, "progress": 4}
ATTEND_OK = ("O", "○", "◯", "출석", "인정", "완료")


def _progress_offsets(table) -> dict[str, int]:
    heads = [re.sub(r"\s+", "", th.get_text(" ", strip=True)).lower() for th in table.find_all("th")]
    pos = {}
    for key, names in PROGRESS_HEADS.items():
        i = next((i for i, h in enumerate(heads) if h in names), None)
        if i is not None:
            pos[key] = i
    if "name" not in pos or "progress" not in pos:
        return dict(PROGRESS_FALLBACK)
    return {k: i - pos["name"] for k, i in pos.items() if k != "name" and i > pos["name"]}


def vod_key(name: str) -> str:
    """이름 대조용 — 공백·문장부호·말줄임을 지운다 (진도 현황이 긴 이름을 '…' 로 줄이거나 띄어쓰기가 달라도 맞게)."""
    return re.sub(r"[\W_]+", "", re.sub(r"(\.\.\.|…)\s*$", "", name or "")).lower()


def _progress_mod(name_td, cells) -> str:
    """진도 현황 행의 모듈 — 이름 칸 아이콘 주소의 component(vod) · 상세보기 단추의 data-modname."""
    img = name_td.find("img", src=True)
    if img is not None:
        comp = parse_qs(urlparse(img["src"]).query).get("component", [""])[0]
        if comp:
            return comp.removeprefix("mod_")
    btn = next((b for td in cells for b in td.find_all("button", attrs={"data-modname": True})), None)
    return btn["data-modname"] if btn is not None else ""


def _progress_period(cells) -> tuple[str, str] | None:
    """상세보기 단추 title '이름 (2026-09-01 00:00:00 ~ 2026-09-15 23:59:00)' → 출석인정 기간. 한 번도 안 본 동영상엔 단추가 없다."""
    for td in cells:
        for b in td.find_all("button", title=True):
            m = PERIOD_RE.search(b["title"])
            if m:
                return parse_kdate(m.group(1), date.today()), parse_kdate(m.group(2), date.today())
    return None


def parse_vod_progress(soup: BeautifulSoup) -> list[dict]:
    """진도 현황(report/ubcompletion/user_progress.php)의 동영상 표 → 표 순서대로
    [{name, section, mod, period, length, required, progress, watched}]. 짝짓기는 match_vod_progress.
    section 은 첫 칸 '주'의 번호(한 주에 여럿이면 rowspan 으로 묶여 다음 줄엔 칸이 없다 — 앞 줄 것), mod 는 아이콘의 모듈,
    period 는 상세보기 단추의 출석인정 기간 (2026-12-03 실측. 화면 HTML 은 묶인 줄의 </tr> 을 빠뜨려 줄이 겹쳐 있다 — 칸은 바로 아래 td 만 본다).
    이 화면 위쪽의 학번·이름·전화 표는 읽지 않는다 — 'user_progress' 표만 본다.
    출석 인정 = 학습 인정 시간 ≥ 출석인정 요구시간(콘텐츠 길이의 90% 안팎) → 진도율이 요구시간/길이 이상이면 시청 완료로 본다.
    표에 출석(O/X) 칸이 있으면 그것이 우선이다."""
    out: list[dict] = []
    table = soup.select_one("table.user_progress")
    if table is None:
        return out
    off = _progress_offsets(table)
    section: int | None = None
    for tr in table.find_all("tr"):
        cells = tr.find_all("td", recursive=False)
        week = next((d for td in cells if (d := td.find("div", class_="sectiontitle")) is not None), None)
        if week is not None:
            wm = re.search(r"\d+", text_of(week))
            section = int(wm.group()) if wm else None
        name_td = next((td for td in cells if "text-left" in (td.get("class") or [])), None)
        if name_td is None:
            continue
        i = cells.index(name_td)

        def cell(key: str) -> str:
            j = i + off.get(key, 0)
            return text_of(cells[j]) if key in off and j < len(cells) else ""

        if "progress" not in off or i + off["progress"] >= len(cells):
            continue
        name = " ".join(name_td.get_text(" ", strip=True).split())
        length, required = cell("length"), cell("required")
        pm = re.search(r"(\d+(?:\.\d+)?)\s*%", cell("progress"))
        progress = float(pm.group(1)) if pm else 0.0
        total = _clock_seconds(length)
        need = 100.0 * _clock_seconds(required) / total if total and _clock_seconds(required) else C.VOD_DONE_PERCENT
        watched = progress >= min(int(need), 100)       # 화면의 진도율은 반올림돼 있다 → 요구 비율은 내림
        attend = cell("attend").strip()
        if attend:
            watched = watched or any(attend.startswith(w) for w in ATTEND_OK)
        out.append({"name": name, "section": section, "mod": _progress_mod(name_td, cells), "period": _progress_period(cells),
                    "length": length, "required": required, "progress": progress, "watched": watched})
    return out


def match_vod_progress(vods: list[dict], rows: list[dict]) -> dict[str, dict]:
    """과목 화면의 동영상 ↔ 진도 현황 행 → {cmid: 행}. 진도 표에는 활동 번호가 없어 아래 순서로 짝짓는다 (먼저 맞은 것이 이긴다).
    ① 같은 주(섹션 번호) + 같은 이름 — 같은 주 안에 같은 이름이 또 있으면 순서대로
    ② 같은 출석인정 기간(상세보기 단추 — 한 번이라도 본 동영상) + 비슷한 이름
    ③ 같은 이름 — 주를 모를 때. 과목 화면의 주 순서대로 하나씩 (주차마다 '강의 동영상' 처럼 같은 이름이 반복돼도)
    ④ 공백·문장부호를 뺀 이름이 같거나, 진도 표 쪽이 줄인 이름(앞부분, 6자 이상)
    이름은 꼬리(' 동영상')를 뗀 title 로 견준다 — 예전엔 '1주차 동영상' 처럼 꼬리가 붙은 짧은 이름이 진도 표의 '1주차'와 안 맞아
    '시청 확인 불가'로 남았고, 과목 화면 위쪽 '이번 주' 상자 때문에 같은 이름의 동영상 진도가 한 주씩 밀렸다(2026-12-03).
    진도 표에 동영상이 아닌 모듈 행이 있으면 짝짓지 않는다."""
    order = sorted(vods, key=lambda v: (v.get("section") is None, v.get("section") or 0))   # 정렬은 안정적 — 같은 주는 화면 순서
    left = [j for j, r in enumerate(rows) if not r.get("mod") or r["mod"] in C.VIDEO_MODULES]
    out: dict[str, dict] = {}

    def title(v: dict) -> str:
        return " ".join((v.get("title") or v.get("name") or "").split())

    def loose(v: dict, r: dict, min_len: int) -> bool:
        rk = vod_key(r["name"])
        for cand in (v.get("title"), v.get("name")):
            key = vod_key(cand or "")
            if rk and key and (rk == key or (len(rk) >= min_len and key.startswith(rk))):
                return True
        return False

    rules = (
        lambda v, r: v.get("section") is not None and r.get("section") == v["section"] and r["name"] == title(v),
        lambda v, r: bool(r.get("period")) and tuple(r["period"]) == (v.get("vodStart"), v.get("vodEnd")) and loose(v, r, 1),
        lambda v, r: r["name"] == title(v),
        lambda v, r: loose(v, r, 6),
    )
    for rule in rules:
        for v in order:
            if v["cmid"] in out:
                continue
            j = next((j for j in left if rule(v, rows[j])), None)
            if j is not None:
                out[v["cmid"]] = rows[j]
                left.remove(j)
    return out


def extract_pluginfiles(root) -> list[str]:
    seen: dict[str, str] = {}
    for tag, attr in (("a", "href"), ("iframe", "src"), ("object", "data"), ("embed", "src"), ("source", "src")):
        for el in root.select(f'{tag}[{attr}*="pluginfile.php"]'):
            u = urljoin(C.BASE_URL, el.get(attr, ""))
            seen.setdefault(file_key(u), u)
    return list(seen.values())


def file_urls_for(c: Client, act: dict) -> list[str]:
    """자료 활동 → 내려받을 pluginfile URL 목록 (아직 아무것도 내려받지 않은 상태)."""
    url = act["url"]
    if act["mod"] == "resource":
        url += "&redirect=1"          # Moodle: 표시 방식과 무관하게 파일로 리다이렉트
    kind, target, r = c.resolve(url)
    if kind == "file":
        return [target]
    return extract_pluginfiles(BeautifulSoup(r.text(), "html.parser"))


# ---------------------------------------------------------------- 저장

def _read_manifest(path: Path) -> dict | None:
    """목록 파일 → dict, 없거나 내용이 깨졌으면 None. 열지 못한 것(OSError)은 깨진 것이 아니므로 그대로 올린다."""
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    return m if isinstance(m, dict) else None


def _manifest_backup() -> Path:
    return C.MANIFEST_FILE.with_name("manifest.backup.json")


def _set_aside_manifest() -> dict:
    """깨진 목록 파일(저장하다 PC 가 꺼짐 등) — 이름을 붙여 남겨 두고, 지난 수집을 시작할 때의 사본에서 잇는다. 사본도 없으면 처음부터
    다시 받는다. 예전에는 여기서 오류로 끝나 그 뒤 모든 수집이 멈췄다 (2026-12-31)."""
    kept = C.MANIFEST_FILE.with_name(f"manifest.broken-{datetime.now():%Y%m%d-%H%M%S}.json")
    shutil.copyfile(C.MANIFEST_FILE, kept)
    saved = _read_manifest(_manifest_backup())
    print(f"받아 둔 자료 목록이 깨져 있어 {'지난 수집 때의 사본에서 이어 갑니다' if saved else '처음부터 다시 받습니다'}.")
    return saved or {}


def load_manifest() -> dict:
    m = {"files": {}, "posts": {}}
    saved = _read_manifest(C.MANIFEST_FILE)
    broken = saved is None and C.MANIFEST_FILE.exists()
    m.update(_set_aside_manifest() if broken else saved or {})
    m.setdefault("files", {})
    m.setdefault("posts", {})
    m.setdefault("pending_files", {})
    if broken:
        save_json(C.MANIFEST_FILE, m)
    return m


def save_json(path: Path, obj):
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2))


def uploaded_at(headers: dict) -> str | None:
    """파일 응답의 Last-Modified → e클래스에 올린(고친) 시각, 로컬 'YYYY-MM-DDTHH:MM:SS'. 없으면 None.
    Moodle 은 pluginfile 응답에 파일의 timemodified 를 Last-Modified 로 준다(2026-10-03 실측: week 5.ppt 10/1 13:15 KST,
    받은 시각은 16:31). 과목 화면·자료 목록에는 올린 시각이 없다."""
    raw = {k.lower(): v for k, v in (headers or {}).items()}.get("last-modified")
    if not raw:
        return None
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(raw).astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        return None


def download(c: Client, url: str, dest: Path) -> tuple[int, str | None]:
    """파일을 받는다 → (크기, 올린 시각)."""
    r = c.get(url, timeout=C.DOWNLOAD_TIMEOUT_MS)
    if r.status >= 400:
        raise RuntimeError("첨부파일 응답 오류")
    ct = r.headers.get("content-type", "")
    if ct.startswith("text/html"):
        raise RuntimeError("HTML 응답 (파일 아님)")
    if ct.startswith(("video/", "audio/")):
        raise SkippedAttachment("미디어 응답")
    limit = C.MAX_FILE_MB * 1024 * 1024
    cl = r.headers.get("content-length")
    if cl and int(cl) > limit:
        raise SkippedAttachment("허용 용량 초과")
    body = r.body()
    if len(body) > limit:
        raise SkippedAttachment("허용 용량 초과")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    return len(body), uploaded_at(r.headers)


class Sync:
    def __init__(self, c: Client, manifest: dict, dry: bool):
        self.c = c
        self.manifest = manifest
        self.dry = dry
        self.stats: Counter = Counter()
        self.assignments: list[dict] = []
        self.quizzes: list[dict] = []
        self.videos: list[dict] = []
        self.courses_index: list[dict] = []
        self.past_index: list[dict] = []        # 함께 본 지난 학기 과목 (끝까지 읽은 것만)
        self.semester: dict | None = None       # e클래스 목록의 학기 {'id', 'label'}
        self.manifest.setdefault("pending_files", {})
        self._attachment_attempts: set[tuple[str, str]] = set()
        self._active_course_ids: set[str] | None = None
        self._selected_parts: set[str] = set(ALL_PARTS)
        self.unread: set[str] = set()           # 이번에 화면을 읽지 못한 활동 번호 — 원장이 전에 알던 값을 지킨다
        self.calendar_rows: int | None = None   # 캘린더 화면에 있던 일정 수 (못 읽었으면 None)
        self._past_acts: list[tuple[dict, dict]] = []
        self._past_down = False
        self._assign_files: list[tuple[dict, list[str], Path, dict]] = []
        self._listed_posts: dict[str, str] = {}     # 이번에 게시판 목록에서 본, 이미 받아 둔 글 → 작성일
        self._checked: dict[str, str] | None = None     # 글 · 게시판마다 마지막으로 읽은 때 (POSTS_CHECKED_FILE)
        self.before = _saved_courses()          # 지난 수집이 본 과목과 활동 — 이번 것으로 덮어쓰기 전에 읽어 둔다
        self._busy_now: set[str] = set()

    def save_manifest(self):
        save_json(C.MANIFEST_FILE, self.manifest)

    def _soft(self, what: str, e: Exception):
        """활동 하나가 실패해도 나머지는 계속 — 단 세션 만료·네트워크 오류는 위로 올린다."""
        if isinstance(e, SessionExpired) or (is_network_error(e) and not self._always_busy(e)):
            raise e
        print(f"   ! {what}: {e}")
        self.stats["error"] += 1

    def _always_busy(self, e: Exception) -> bool:
        """같은 종류의 화면이 지난 수집에도 안 열렸는가 — 그러면 그 화면만 건너뛴다. 처음에는 e클래스가 잠깐 멈춘 것으로 보고 수집을 멈춰
        잠시 뒤 다시 하게 한다. 종류(과제 · 퀴즈 · 진도 현황 …)로 세는 까닭: 활동마다 세면 고장 난 화면의 수만큼 수집이 실패한다 (2026-12-31)."""
        if not isinstance(e, PageUnavailable):
            return False
        busy, kind = self.manifest.setdefault("busy_pages", {}), urlparse(e.url).path
        if kind not in self._busy_now:              # 한 수집에서는 한 번만 센다
            self._busy_now.add(kind)
            if busy.get(kind, 0) <= C.BUSY_PAGE_LIMIT:
                busy[kind] = busy.get(kind, 0) + 1
                if not self.dry:
                    self.save_manifest()
        return busy[kind] > C.BUSY_PAGE_LIMIT

    def forget_busy_pages(self) -> None:
        """끝까지 돈 수집에서 다시 열린 화면은 센 것을 지운다."""
        busy = self.manifest.get("busy_pages") or {}
        left = {u: n for u, n in busy.items() if u in self._busy_now}
        if left != busy and not self.dry:
            self.manifest["busy_pages"] = left
            self.save_manifest()

    def _defer_file(self, url: str, dest: Path, meta: dict, operation: str, reason: str) -> None:
        """재시도 정보는 기존 비공개 manifest에만 보관하고 URL·파일명은 로그에 쓰지 않는다."""
        key = file_key(url)
        previous = self.manifest["pending_files"].get(key, {})
        self.manifest["pending_files"][key] = {
            "url": url, "path": rel_path(dest), "meta": meta, "operation": operation,
            "reason": reason, "attempts": previous.get("attempts", 0) + (reason != "deferred"),
        }
        self.save_manifest()

    def _attachment_failed(self, url: str, dest: Path, meta: dict, operation: str, e: Exception) -> None:
        if isinstance(e, SessionExpired):
            raise e
        if isinstance(e, SkippedAttachment):
            self.stats["attachment_skipped"] += 1
            self.manifest["pending_files"].pop(file_key(url), None)
            # 정책상 받지 않는 파일은 완료한 파일처럼 다음 실행에서 다시 요청하지 않는다.
            self.manifest.setdefault("skipped_files", {})[file_key(url)] = {"reason": "unsupported"}
            self.save_manifest()
            return
        self.stats["attachment_failed"] += 1
        reason = attachment_error_reason(e)
        self._defer_file(url, dest, meta, operation, reason)
        label = {"timeout": "요청 시간 초과", "network": "서버 연결 오류", "unavailable": "파일 요청 실패"}[reason]
        print(f"   ! 첨부파일 {label} — 다음 동기화에서 다시 시도합니다.")

    def _may_attempt_file(self, url: str, dest: Path, meta: dict, operation: str) -> bool:
        attempt = (file_key(url), operation)
        if attempt in self._attachment_attempts:
            return False
        self._attachment_attempts.add(attempt)
        # 같은 실행에서 첨부 서버의 반복 실패가 핵심 정보 저장을 오래 막지 않게 한다.
        if self.stats["attachment_failed"] >= C.ATTACHMENT_FAILURE_LIMIT:
            self._defer_file(url, dest, meta, operation, "deferred")
            return False
        return True

    def retry_pending_files(self, courses: list[dict], only: set[str]) -> None:
        """이미 저장되어 건너뛴 게시글의 첨부도 다음 수집 때 다시 받는다."""
        if self.dry:
            return
        course_ids = {c["id"] for c in courses}
        self._active_course_ids, self._selected_parts = course_ids, only
        for pending in sorted(list(self.manifest["pending_files"].values()), key=lambda p: p.get("attempts", 0)):
            meta = pending["meta"]
            if meta.get("course_id") not in course_ids:
                continue
            part = meta.get("part", "boards" if "post" in meta else "files")
            if part not in only:
                continue
            # manifest의 상대경로도 수집 data/ 밖으로 나갈 수 없도록 검증한다.
            dest = abs_path(pending["path"]).resolve()
            if not dest.is_relative_to(C.DATA_DIR.resolve()):
                continue
            self.fetch_file(pending["url"], dest, meta)
        self._refresh_post_attachments()

    def _refresh_post_attachments(self) -> None:
        """재시도 성공한 첨부 경로를 기존 글에도 연결한다 (글 본문 재요청 없음)."""
        changed = False
        for post in self.manifest["posts"].values():
            keys = post.get("attachment_keys")
            if not keys:
                continue
            attached = [self.manifest["files"][key]["path"] for key in keys
                        if key in self.manifest["files"] and abs_path(self.manifest["files"][key]["path"]).exists()]
            if attached == post.get("attachments", []):
                continue
            md_path = abs_path(post["path"]).resolve()
            if not md_path.is_relative_to(C.DATA_DIR.resolve()) or not md_path.exists():
                continue
            text = md_path.read_text(encoding="utf-8")
            before, marker, body = text.partition("## 본문\n")
            if marker:
                before = before.partition("## 첨부\n")[0].rstrip()
                section = "\n\n## 첨부\n" + "\n".join(f"- {Path(p).name}  (`{p}`)" for p in attached) if attached else ""
                md_path.write_text(before + section + "\n\n" + marker + body, encoding="utf-8")
            post["attachments"] = attached
            changed = True
        if changed:
            self.save_manifest()

    # -- 파일 하나 ------------------------------------------------------
    def fetch_file(self, url: str, dest: Path, meta: dict) -> str | None:
        """허용 확장자면 내려받고 data 부모 기준 상대경로를 돌려준다. 이미 있으면 그 경로."""
        if ext_of(url) not in C.ALLOWED_EXT:
            self.stats["skip_ext"] += 1
            return None
        key = file_key(url)
        if key in self.manifest.get("skipped_files", {}):
            self.stats["attachment_skipped"] += 1
            return None
        entry = self.manifest["files"].get(key)
        if entry and abs_path(entry["path"]).exists():
            if not self.dry:
                self._restore_suffix(entry, url)
            self.stats["exists"] += 1
            if "uploaded_at" not in entry and not self.dry:
                self._backfill_uploaded(entry)
            elif not self.dry and self.manifest["pending_files"].pop(key, None) is not None:
                self.save_manifest()
            return entry["path"]
        # 서로 다른 파일 URL이 같은 파일명을 써도 앞서 받은 파일을 덮어쓰지 않는다.
        dest = dest.resolve()
        occupied = any(k != key and e.get("path") and abs_path(e["path"]).resolve() == dest
                       for group in ("files", "pending_files") for k, e in self.manifest[group].items())
        if occupied:
            suffix = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
            dest = dest.with_name(f"{dest.stem}_{suffix}{dest.suffix}")
        rel = dest.relative_to(C.DATA_DIR.resolve())
        if self.dry:
            print(f"   + {rel}")
            self.stats["planned"] += 1
            return None
        if not self._may_attempt_file(url, dest, meta, "download"):
            return None
        try:
            size, uploaded = download(self.c, url, dest)
        except Exception as e:
            self._attachment_failed(url, dest, meta, "download", e)
            return None
        self.manifest["files"][key] = {
            "url": url, "path": rel_path(dest), "size": size,
            "downloaded_at": datetime.now().isoformat(timespec="seconds"), "uploaded_at": uploaded, **meta,
        }
        self.manifest["pending_files"].pop(key, None)
        self.save_manifest()
        self.stats["downloaded"] += 1
        print(f"   v {rel} ({size // 1024} KB)")
        return self.manifest["files"][key]["path"]

    def _restore_suffix(self, entry: dict, url: str) -> None:
        """예전에 80자에서 잘려 확장자 없이 저장된 파일 — 자료 화면은 확장자로 고르므로 보이지 않았다. 다시 받지 않고 이름만 고친다 (2026-12-31)."""
        old = abs_path(entry["path"])
        if old.suffix.lower() == ext_of(url):
            return
        new = old.with_name(filename_of(url))
        if new.exists():
            return
        try:
            old.rename(new)
        except OSError:
            return                      # 열려 있는 파일 — 다음 수집에서 다시 해 본다
        entry["path"] = rel_path(new)
        self.save_manifest()

    def _backfill_uploaded(self, entry: dict) -> None:
        """올린 시각을 모르는 예전에 받은 파일 — 본문 없이 머리(HEAD)만 한 번 물어 Last-Modified 를 적는다(파일마다 한 번)."""
        url, dest = entry["url"], abs_path(entry["path"])
        meta = {k: v for k, v in entry.items() if k not in {"url", "path", "size", "downloaded_at", "uploaded_at"}}
        if not self._may_attempt_file(url, dest, meta, "metadata"):
            return
        try:
            entry["uploaded_at"] = uploaded_at(self.c.head(entry["url"]))
        except Exception as e:
            self._attachment_failed(url, dest, meta, "metadata", e)
            return
        self.manifest["pending_files"].pop(file_key(url), None)
        self.save_manifest()
        self.stats["uploaded_backfill"] += 1

    # -- 자료 활동 -------------------------------------------------------
    def collect_files(self, course: dict, act: dict):
        try:
            urls = file_urls_for(self.c, act)
        except Exception as e:
            self._soft(act["name"], e)
            return
        cdir = C.DATA_DIR / folder_name(course["name"]) / folder_name(act["name"])
        meta = {"course_id": course["id"], "course": course["name"], "cmid": act["cmid"], "activity": act["name"], "part": "files"}
        self._fetch_all(urls, cdir, meta)

    def _fetch_all(self, urls: list[str], folder: Path, meta: dict) -> list[str]:
        """파일 여러 개 → 받아 둔 것의 경로. 이름·경로 문제가 있는 파일 하나가 나머지를 막지 않게 한다."""
        out = []
        for u in urls:
            try:
                path = self.fetch_file(u, folder / filename_of(u), meta)
            except Exception as e:
                self._soft(meta.get("activity", ""), e)
                continue
            if path:
                out.append(path)
        return out

    # -- 게시판 ---------------------------------------------------------
    def note_old_boards(self) -> None:
        """게시판 이름을 공지로 읽는 판이 처음 돌 때 한 번 — 전부터 있던 게시판을 적어 둔다. 그 이름은 새 소식이 아니라서 알리지 않는다 (F6-R77).
        과목·활동 목록을 이번 것으로 덮어쓰기 전에 적어야, 이번에 못 읽은 게시판을 다음 수집이 읽어도 전부터 있던 것인 줄 안다."""
        if "old_boards" in self.manifest:
            return
        self.manifest["old_boards"] = sorted({a["cmid"] for c in self.before.values() for a in c.get("activities") or [] if a.get("mod") == "ubboard"})
        if self.manifest["old_boards"] and not self.dry:
            self.save_manifest()

    @staticmethod
    def _board_sort(act: dict) -> boards.Board:
        return boards.sort_of(act.get("title") or act["name"], act.get("board", ""))

    def collect_board(self, course: dict, act: dict, staff: set[str]):
        """게시판 하나 — 안의 글 가운데 무엇을 읽을지, 이름이 곧 공지인지는 boards.sort_of 가 이름으로 정한다.
        staff = 이 과목의 교수·조교 이름. 과목 화면에는 교수와 대표 조교만 나온다(2026-12-31 실측 — 공지를 올리던 조교가 거기 없었다)
        → 학생이 쓸 수 없는 게시판에 글을 올린 사람을 더한다."""
        name = act.get("title") or act["name"]
        sort = self._board_sort(act)
        if not sort.posts or (sort.posts == "staff" and sort.named is False and not staff):
            self.stats["board_excluded"] += 1
            return
        if sort.posts == "staff" and sort.named is not False and not self._board_due(act["cmid"], name):
            return
        soup = self.c.page(act["url"])
        if soup is None:
            return
        rows = [tr for tr in soup.select("table tr") if tr.select_one('a[href*="article.php"]')]
        if sort.posts == "staff" or (sort.mixed and boards.can_write(soup)):
            rows = [tr for tr in rows if boards.writer_of(tr, soup) in staff]
        elif not sort.mixed and not boards.can_write(soup):
            staff.update(w for w in (boards.writer_of(tr, soup) for tr in rows) if w)
        bdir = C.DATA_DIR / folder_name(course["name"]) / "게시판" / folder_name(act["name"])
        for tr in rows[: C.BOARD_MAX_POSTS]:
            a = tr.select_one('a[href*="article.php"]')
            href = urljoin(C.BASE_URL, a["href"])
            bwid = parse_qs(urlparse(href).query).get("bwid", [""])[0]
            cells = [text_of(td) for td in tr.select("td")]
            title = text_of(a) or f"post_{bwid}"
            posted = next((x for x in cells if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)), "")
            key = f"{act['cmid']}:{bwid}"
            entry = self.manifest["posts"].get(key)
            if entry and abs_path(entry["path"]).exists():
                self.stats["post_exists"] += 1
                self._listed_posts[key] = posted or self._post_day(entry)
                continue
            if self.dry:
                print(f"   + [글] {act['name']} / {posted} {title}")
                self.stats["post_planned"] += 1
                continue
            meta = {"course_id": course["id"], "course": course["name"], "cmid": act["cmid"],
                    "activity": act["name"], "post": title, "part": "boards"}
            try:
                entry = self._write_post(key, href, bdir, posted, meta, self._read_post(href))
            except Exception as e:              # 글 하나가 안 열려도 다음 글은 받는다. 못 읽은 글은 저장하지 않는다 — 다음 수집에서 다시 본다
                self._soft(title, e)
                continue
            self._keep_post(key, entry)
        if sort.named is not False:
            self._collect_named(course, act["cmid"], act["url"], name, bool(sort.named), soup)

    def _write_post(self, key: str, url: str, folder: Path, day: str, meta: dict, post: dict, **more) -> dict:
        """읽은 글 하나 → 파일(.md · 첨부)로 쓰고 목록에 넣을 줄을 돌려준다."""
        md_path = self._post_path(folder / f"{day or 'nodate'}_{sanitize(meta['post'], 60)}.md", key)
        entry = {
            "url": url, "path": rel_path(md_path), "title": meta["post"], "date": post["date"] or day,
            "attachments": self._fetch_all(post["attachments"], folder, meta), "fetched_at": datetime.now().isoformat(timespec="seconds"), **meta,
            "attachment_keys": self._post_file_keys(post), **more,
        }
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(self._post_text(entry, post), encoding="utf-8")
        return entry

    def _keep_post(self, key: str, entry: dict) -> None:
        self.manifest["posts"][key] = entry
        self.save_manifest()
        self.stats["post_saved"] += 1
        print(f"   v [글] {abs_path(entry['path']).resolve().relative_to(C.DATA_DIR.resolve())}")

    # -- 이름이 곧 공지인 게시판 (F6-R74~R77) ------------------------------
    def _collect_named(self, course: dict, cmid: str, url: str, name: str, sure: bool, soup) -> None:
        """게시판 이름과 설명 → 글 하나. sure=False 면 이름만으로는 공지인지 모르는 게시판('중간고사 성적')이라 설명이 있을 때만."""
        key = boards.key_of(cmid)
        box = boards.description_of(soup)
        files = extract_pluginfiles(box) if box is not None else []
        post = {"title": name, "writer": "", "date": "", "body": boards.text_of(box), "attachments": files}
        entry = self.manifest["posts"].get(key)
        there = bool(entry) and abs_path(entry["path"]).exists()
        if not there and not (sure or post["body"] or files):
            self._looked(key)
            return
        if self.dry:
            if not there:
                print(f"   + [글] {boards.NAMED} / {name}")
                self.stats["post_planned"] += 1
            return
        if there:
            self._update_post(key, entry, post)
        else:
            made, about = (entry.get("date", ""), entry.get("about", "")) if entry else self._made_on(course, cmid)
            meta = {"course_id": course["id"], "course": course["name"], "cmid": cmid, "activity": boards.NAMED, "post": name, "part": "boards"}
            more = {"board": True, "about": about, **({"old": True} if cmid in self.manifest.get("old_boards", ()) else {})}
            folder = C.DATA_DIR / folder_name(course["name"]) / "게시판" / boards.FOLDER
            self._keep_post(key, self._write_post(key, url, folder, made, meta, post, **more))
        self._looked(key)

    def _board_due(self, cmid: str, name: str) -> bool:
        """이름에 공지를 적은 게시판을 이번에 열 것인가 — 글 없이 비어 있고 거의 바뀌지 않아 매번 열지 않는다(요청 하나에 1.5초).
        처음 보았거나 이름이 바뀌었거나 안에 교수·조교의 글이 있으면 늘 연다."""
        key, posts = boards.key_of(cmid), self.manifest["posts"]
        entry, at = posts.get(key), self._seen_at(key)
        if not at or any(k.startswith(f"{cmid}:") and k != key for k in posts):
            return True
        if entry and (entry["title"] != name or not abs_path(entry["path"]).exists()):
            return True
        now = datetime.now()
        old = entry and (entry["date"] or entry.get("about") or "") < (now - timedelta(days=C.RECHECK_DAYS)).date().isoformat()
        return at < (now - timedelta(hours=C.OLD_BOARD_HOURS if old else C.RECHECK_HOURS)).isoformat(timespec="seconds")

    def _made_on(self, course: dict, cmid: str) -> tuple[str, str]:
        """게시판을 만든 날 → (확실한 날, 모르면 '그 무렵'). e클래스는 이 날을 어디에도 적지 않는다 (2026-12-31 실측).
        오늘 앞서 읽은 과목 화면에 없던 게시판이면 오늘 만든 것이다. 아니면 활동 번호로 짐작한다 — 번호는 사이트 전체에서 만든 순서대로
        커지므로(실측: 파일 58개에서 뒤바뀐 것 없음), 번호가 더 큰 활동의 파일이 올라온 날에는 이미 있었다."""
        now, before = datetime.now(), self.before.get(course["id"], {})
        read_at = before.get("read_at") or ""
        if cmid in {a.get("cmid") for a in before.get("activities") or []}:
            read_at = ""                        # 그때도 있던 게시판 — 언제부터인지는 모른다
        if read_at[:10] == now.date().isoformat():
            return read_at[:10], ""
        # 다른 학기 과목에서 복사해 온 활동의 파일은 옛 시각을 그대로 갖고 있다 → 학기 시작 한 달 전부터만 본다
        term = terms.period(course.get("semester") or (self.semester or {}).get("id") or terms.of(now))
        since = read_at or (date.fromisoformat(term["start"]) - timedelta(days=30)).isoformat()
        later = [f["uploaded_at"] for f in self.manifest["files"].values()
                 if str(f.get("cmid") or "").isdigit() and int(f["cmid"]) > int(cmid) and (f.get("uploaded_at") or "") >= since]
        return "", min([*later, now.isoformat()])[:10]

    def _seen_at(self, key: str) -> str:
        """글이나 게시판을 마지막으로 다시 읽은 때 (없으면 '')."""
        if self._checked is None:
            try:
                self._checked = _read_manifest(C.POSTS_CHECKED_FILE) or {}
            except OSError:
                self._checked = {}
        return str(self._checked.get(key) or "")

    def _looked(self, key: str) -> None:
        self._seen_at(key)
        self._checked = {k: at for k, at in self._checked.items() if k in self.manifest["posts"] or k.endswith(":board")}
        self._checked[key] = datetime.now().isoformat(timespec="seconds")
        if not self.dry:
            save_json(C.POSTS_CHECKED_FILE, self._checked)

    def _read_post(self, url: str) -> dict:
        """글 화면 하나. 글이 아닌 화면(안내·오류)이면 오류를 올린다 — 빈 글로 저장하지 않게."""
        soup = self.c.page(url)
        post = self.parse_article(soup) if soup is not None else None
        if not post or not post["found"]:
            raise RuntimeError("글 화면이 아닙니다")
        return post

    @staticmethod
    def _post_file_keys(post: dict) -> list[str]:
        return [file_key(u) for u in post["attachments"] if ext_of(u) in C.ALLOWED_EXT]

    @staticmethod
    def _post_day(entry: dict) -> str:
        m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", entry.get("date") or "")
        return f"{m[1]}-{m[2]:0>2}-{m[3]:0>2}" if m else ""

    def _post_path(self, path: Path, key: str) -> Path:
        """글 파일의 자리. 같은 날 같은 제목의 글이 먼저 그 이름을 쓰고 있으면 글 번호(이름에 적은 공지면 게시판 번호)를 붙인다 —
        예전에는 한 파일에 번갈아 덮어써 한 글을 열면 다른 글이 나왔다 (2026-12-31)."""
        mine = _path_key(rel_path(path))
        if any(k != key and _path_key(p.get("path", "")) == mine for k, p in self.manifest["posts"].items()):
            cmid, _, bwid = key.partition(":")
            return path.with_name(f"{path.stem}_{cmid if bwid == 'board' else bwid}{path.suffix}")
        return path

    @staticmethod
    def _post_text(entry: dict, post: dict) -> str:
        day = entry["date"] or (f"{entry['about']} 무렵" if entry.get("about") else "")
        lines = [f"# {post['title'] or entry['title']}", "",
                 f"- 과목: {entry['course']}", f"- 게시판: {entry['activity']}",
                 f"- 작성자: {post['writer']}", f"- 작성일: {day}", f"- 링크: {entry['url']}", ""]
        if entry["attachments"]:
            lines += ["## 첨부", *[f"- {Path(p).name}  (`{p}`)" for p in entry["attachments"]], ""]
        lines += ["## 본문", "", post["body"], ""]
        return "\n".join(lines)

    def recheck_posts(self) -> None:
        """이미 받은 글을 다시 읽는다 — 교수가 같은 글에서 시험 날짜를 고쳐도 게시판 목록에는 표시가 없다 (F6-R06, 2026-12-31).
        이번 학기 과목의 최근 RECHECK_DAYS 일 글을 오래 안 본 것부터 RECHECK_MAX_POSTS 개까지. 내용이 달라졌을 때만 파일과 목록을 고치고,
        같은 글이라 '새 글'로 알리지 않는다. 예전 판이 잘못 저장한 글(_flag_suspect_posts)은 날짜와 상관없이 먼저 본다."""
        if self.dry:
            return
        self._flag_suspect_posts()
        posts = self.manifest["posts"]
        now = datetime.now()
        since = (now - timedelta(days=C.RECHECK_DAYS)).date().isoformat()
        recent = (now - timedelta(hours=C.RECHECK_HOURS)).isoformat(timespec="seconds")

        def seen_at(key: str) -> str:
            return self._seen_at(key) or posts[key].get("fetched_at") or ""

        due = sorted((k for k, p in posts.items() if p.get("recheck")), key=seen_at)
        due += sorted((k for k, day in self._listed_posts.items() if k not in due and day >= since and seen_at(k) < recent), key=seen_at)
        for key in due[:C.RECHECK_MAX_POSTS]:
            entry = posts[key]
            try:
                self._update_post(key, entry, self._read_post(entry["url"]))
            except SessionExpired:
                raise
            except Exception as e:                      # noqa: BLE001
                if is_network_error(e) and not self._always_busy(e):
                    print("   ! 받아 둔 글을 다시 읽다가 연결이 끊겼습니다 — 다음 수집에서 이어 봅니다.")
                    break
                print(f"   ! {entry.get('title', '')}: {e}")      # 지웠거나 열리지 않는 글 — 받아 둔 내용은 그대로 둔다
            finally:
                self._looked(key)                       # 안 열린 글도 맨 뒤로 — 다음 수집이 같은 글에서 또 멈추지 않게
            if entry.pop("recheck", None):
                self.save_manifest()
            self.stats["post_rechecked"] += 1

    def _update_post(self, key: str, entry: dict, post: dict) -> None:
        """다시 읽은 글이 받아 둔 것과 다르면 파일과 목록을 고친다. 빈 화면이면 받아 둔 글을 지킨다(게시판은 설명을 지운 것일 수 있어 그대로 따른다)."""
        path = abs_path(entry["path"])
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        if not post["body"] and not entry.get("board") and old.partition("## 본문\n")[2].strip():
            return
        to = self._post_path(path, key)
        meta = {k: entry[k] for k in ("course_id", "course", "cmid", "activity", "post", "part") if k in entry}
        new = {**entry, "path": rel_path(to), "title": post["title"] or entry["title"], "date": post["date"] or entry["date"],
               "attachments": self._fetch_all(post["attachments"], path.parent, meta), "attachment_keys": self._post_file_keys(post)}
        text = self._post_text(new, post)
        if to == path and _plain_lines(text) == _plain_lines(old):
            return
        to.write_text(text, encoding="utf-8")
        entry.update(new)
        self.save_manifest()
        self.stats["post_updated"] += 1
        print(f"   v [글 고침] {to.relative_to(C.DATA_DIR)}")

    def _flag_suspect_posts(self) -> None:
        """예전 판이 잘못 저장했을 수 있는 글에 표시를 단다 (한 번) — 오류 화면을 읽어 비어 있는 글, 이름이 같아 한 파일을 나눠 쓰는 글."""
        if self.manifest.get("posts_version") == POSTS_VERSION:
            return
        posts = self.manifest["posts"]
        owners = Counter(_path_key(p.get("path", "")) for p in posts.values())
        for p in posts.values():
            if p.get("board"):
                continue                        # 게시판 이름에 적은 공지 — 설명이 없으면 원래 비어 있다
            try:
                empty = not abs_path(p["path"]).read_text(encoding="utf-8").partition("## 본문\n")[2].strip()
            except (OSError, ValueError, KeyError):
                empty = False
            if empty or owners[_path_key(p.get("path", ""))] > 1:
                p["recheck"] = True
        self.manifest["posts_version"] = POSTS_VERSION
        self.save_manifest()

    @staticmethod
    def parse_article(soup) -> dict:
        box = soup.select_one(".ubboard_view")
        view = box or soup

        def info(cls: str) -> str:
            el = view.select_one(f".info .{cls}")
            if el is None:
                return ""
            label = el.select_one("span.title")
            if label is not None:
                label.extract()
            return text_of(el)

        content = view.select_one(".content")
        post = {
            "title": text_of(view.select_one(".subject h3") or view.select_one(".subject")),
            "writer": info("writer"),
            "date": info("date"),
            "body": content.get_text("\n", strip=True) if content else "",
            "attachments": extract_pluginfiles(view),
        }
        post["found"] = box is not None or bool(post["title"] or post["date"])      # 글 화면인가 — 글에는 늘 제목과 작성일이 있다
        return post

    # -- 과제 -----------------------------------------------------------
    def collect_assignment(self, course: dict, act: dict):
        soup = self.c.page(act["url"])
        if soup is None:
            return
        title = act.get("title") or act["name"]
        st = assignment_state(soup, date.today())
        if st["teacher"]:
            # 이 과목의 조교·교수 — 제출 상태 대신 채점 요약이 보인다. 남의 제출을 내 할 일로 올리지 않는다
            print(f"   - [과제] {title} — 채점 화면(이 과목의 조교·교수)이라 내 할 일에서 뺌")
            self.stats["assign_teacher"] += 1
            return
        intro = soup.select_one("#intro")
        status = parse_assignment_status(soup)
        md_path = C.DATA_DIR / folder_name(course["name"]) / "과제" / f"{sanitize(act['name'])}.md"
        meta = {"course_id": course["id"], "course": course["name"], "cmid": act["cmid"], "activity": act["name"], "part": "assign"}
        urls = extract_pluginfiles(intro) if intro is not None else []
        have = [self.manifest["files"].get(file_key(u)) for u in urls]       # 이미 받아 둔 첨부 — 새 첨부는 마감을 저장한 뒤에 받는다
        attached = [e["path"] for e in have if e and abs_path(e["path"]).exists()]
        done = assignment_done(st["state"], st["graded"])
        label = assignment_label(st["state"], st["graded"])
        info = {
            "course_id": course["id"], "course": course["name"], "cmid": act["cmid"],
            "name": title, "url": act["url"],
            "due": st["due"],
            "remaining": st["remaining"] or status.get("마감까지 남은 기한", ""),
            # 화면 글자(한국어 화면이면 e클래스 문구 그대로) — 완료 판정은 state·graded 로 한 done, 화면 표시는 label
            "submitted": status.get("제출 여부") or STATE_LABELS.get(st["state"], ""),
            "graded": status.get("채점 상황") or ("채점됨" if st["graded"] else "채점되지 않음"),
            "state": st["state"], "done": done, "label": label,
            "status": status, "description": intro.get_text("\n", strip=True) if intro else "",
            "attachments": attached, "fetched_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.assignments.append(info)
        self._assign_files.append((info, urls, md_path, meta))
        self.stats["assign"] += 1
        print(f"   * [과제] {title} — 마감 {info['due'] or '?'} / {label}")
        if not self.dry:
            self._write_assignment(md_path, info)

    @staticmethod
    def _write_assignment(path: Path, info: dict) -> None:
        lines = [f"# {info['name']}", "", f"- 과목: {info['course']}",
                 f"- 마감: {info['due'] or '?'}  (남은 기한: {info['remaining'] or '?'})",
                 f"- 제출 여부: {info['label']} / 채점: {info['graded'] or '?'}",
                 f"- 링크: {info['url']}", f"- 확인 시각: {info['fetched_at']}", ""]
        if info["attachments"]:
            lines += ["## 첨부", *[f"- {Path(p).name}  (`{p}`)" for p in info["attachments"]], ""]
        lines += ["## 설명", "", info["description"] or "(없음)", ""]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")

    def collect_assignment_files(self) -> bool:
        """과제 설명에 붙은 파일. 새로 받은 것이 있으면 과제 글에 이어 적고 True."""
        changed = False
        for info, urls, md_path, meta in self._assign_files:
            attached = self._fetch_all(urls, md_path.parent, meta)
            if attached != info["attachments"] and not self.dry:
                info["attachments"] = attached
                self._write_assignment(md_path, info)
                changed = True
        return changed

    # -- 퀴즈 (마감 일시만, F6-R07 · 미결 Q1) ------------------------------
    def collect_quiz(self, course: dict, act: dict):
        """퀴즈 첫 화면에서 종료 일시만 읽는다. 캘린더 '다가오는 일정'이 빠뜨리는 퀴즈(기간이 먼 것·캘린더 비공개)도 잡는다."""
        try:
            soup = self.c.page(act["url"])
        except Exception as e:
            self._soft(act["name"], e)
            self.unread.add(act["cmid"])
            return
        if soup is None:
            return
        due = quiz_close(soup, date.today())
        title = act.get("title") or act["name"]
        self.quizzes.append({"course_id": course["id"], "course": course["name"], "cmid": act["cmid"],
                             "name": title, "url": act["url"], "due": due})
        self.stats["quiz"] += 1
        print(f"   * [퀴즈] {title} — 마감 {due or '?'}")

    # -- 동영상 (출석인정 마감 + 시청 여부) ---------------------------------
    def collect_videos(self, course: dict, acts: list[dict]):
        """동영상의 출석인정 마감(과목 화면에서 이미 읽음)과 시청 여부(진도 현황 한 번)를 모은다. 재생 화면은 열지 않는다.
        마감은 기간 전체가 아니라 **출석인정 기간의 끝**만 쓴다(사용자 요청 2026-10-02)."""
        vods = [a for a in acts if a["mod"] in C.VIDEO_MODULES]
        if not vods:
            return
        rows: list[dict] = []
        try:
            soup = self.c.page(C.VOD_PROGRESS_URL.format(course_id=course["id"]))
            if soup is not None:
                rows = parse_vod_progress(soup)
        except Exception as e:
            self._soft(f"{course['name']} 진도 현황", e)
        progress = match_vod_progress(vods, rows)
        for a in vods:
            p = progress.get(a["cmid"])
            title = a.get("title") or a["name"]
            if p:
                status = "시청 완료" if p["watched"] else f"미시청 · 진도율 {p['progress']:g}%"
                desc = f"출석인정 요구시간 {p['required']} / 콘텐츠 길이 {p['length']} · 진도율 {p['progress']:g}%"
            else:
                # 진도 현황에서 이 동영상을 못 찾았다 — '미시청'이라고 단정하지 않는다 (이름이 달라 짝을 못 지은 경우가 있었다)
                status = C.VOD_UNKNOWN
                desc = f"콘텐츠 길이 {a.get('length') or '?'}" + (" · 진도 현황에서 이 동영상을 찾지 못했습니다" if rows
                                                                  else " · 진도 현황을 읽지 못했습니다")
            if a.get("vodStart"):
                desc += f"\n출석인정 기간 {a['vodStart']} ~ {a['vodEnd']} (마감만 캘린더에 올린다)"
            self.videos.append({"course_id": course["id"], "course": course["name"], "cmid": a["cmid"], "name": title,
                                "url": a["url"], "due": a.get("vodEnd", ""), "status": status, "description": desc,
                                "done": p["watched"] if p else None})
            self.stats["vod"] += 1
            print(f"   * [동영상] {title} — 출석인정 마감 {a.get('vodEnd') or '?'} / {status or '?'}")

    # -- 과목 하나 -------------------------------------------------------
    def visit(self, course: dict, only: set[str]) -> dict[str, dict] | None:
        """과목 화면의 활동을 훑어 과제·퀴즈·동영상을 모은다 → 활동 목록 (과목 화면을 못 읽었으면 None). 파일·글은 마감을 저장한 뒤에
        받는다(collect_materials)."""
        print(f"\n== [{course['id']}] {course['name']}")
        try:
            acts = find_activities(self.c, course)
        except Exception as e:
            self._soft(course["name"], e)
            return None
        counts = Counter(a["mod"] for a in acts.values())
        print("   활동:", ", ".join(f"{k}x{v}" for k, v in counts.most_common()) or "없음")
        if "assign" not in only:
            return acts
        for act in acts.values():
            if act["mod"] == "assign":
                try:
                    self.collect_assignment(course, act)
                except Exception as e:
                    self._soft(act["name"], e)
                    self.unread.add(act["cmid"])
            elif act["mod"] == "quiz":
                self.collect_quiz(course, act)
        self.collect_videos(course, list(acts.values()))
        return acts

    def collect_materials(self, course: dict, acts: dict[str, dict], only: set[str]) -> None:
        """과목의 자료 파일과 게시판 글."""
        print(f"\n-- [{course['id']}] {course['name']} 자료·글")
        staff = set(getattr(acts, "staff", ()))
        # 공지사항 게시판부터 — 거기 글을 올린 사람으로 교수·조교를 더 알아낸 뒤에, 누가 쓴 글인지 가려야 하는 게시판을 본다
        for act in sorted(acts.values(), key=lambda a: a["mod"] == "ubboard" and self._board_sort(a).posts != "all"):
            mod = act["mod"]
            if mod in C.RESOURCE_MODULES and "files" in only:
                self.collect_files(course, act)
            elif mod == "ubboard" and "boards" in only:
                try:
                    self.collect_board(course, act, staff)
                except Exception as e:
                    self._soft(act["name"], e)

    def visit_past(self, courses: list[dict], only: set[str]) -> None:
        """방금 끝난 학기의 과목도 성적 정정 기간까지 계속 본다 (F6-R63) — 늦은 제출 · 채점 · 성적 공고.
        덤으로 보는 것이라 실패해도 이번 학기 수집을 막지 않는다. 끝까지 읽은 과목만 past_index 에 남긴다 — 못 읽은 과목의 과제를
        원장이 '사라짐'으로 보지 않게."""
        for course in courses:
            acts, failed = self._past_work(lambda: self.visit(course, only))
            if self._past_down:
                break                                       # 연결이 끊긴 것이면 나머지도 다음 수집에서
            if acts:
                self._past_acts.append((course, acts))
                if not failed:
                    self.past_index.append({**course, "activities": list(acts.values()), "read_at": datetime.now().isoformat(timespec="seconds")})

    def collect_past_materials(self, only: set[str]) -> None:
        """지난 학기 과목의 자료·글 (성적 공고가 여기 올라온다)."""
        for course, acts in self._past_acts:
            if self._past_down:
                break
            self._past_work(lambda: self.collect_materials(course, acts, only))

    def _past_work(self, work) -> tuple[dict | None, bool]:
        """지난 학기 과목의 일 하나 → (결과, 실패했는가). 실패는 past_error 로만 센다."""
        before, out = self.stats["error"], None
        try:
            out = work()
        except SessionExpired:
            raise
        except Exception as e:                              # noqa: BLE001
            self._past_down = is_network_error(e)
            print(f"   ! 지난 학기 과목을 보지 못했습니다: {'네트워크 오류' if self._past_down else type(e).__name__}")
            self.stats["past_error"] += 1
            return None, True
        finally:
            failed, self.stats["error"] = self.stats["error"] - before, before
            self.stats["past_error"] += failed
        return out, bool(failed)

    # -- 캘린더 ---------------------------------------------------------
    def collect_calendar(self) -> list[dict]:
        try:
            soup = self.c.page(C.CALENDAR_URL)
        except Exception as e:
            self._soft("캘린더", e)
            return []
        if soup is None:
            return []
        self.calendar_rows = len(soup.select("div.event"))
        events = parse_calendar(soup, date.today())
        self.stats["calendar_events"] = len(events)
        return events

    # -- 마감 일정 통합 --------------------------------------------------
    def write_deadlines(self, events: list[dict]):
        items = merge_deadlines(events, self.assignments, self.quizzes, [*self.courses_index, *self.past_index], self.videos)
        # 화면이 안 열리는 과제는 전에 읽은 마감을 지킨다(캘린더에는 나에게만 늦춰 준 마감이 없다). 그래도 캘린더의 날짜가 지난 수집과
        # 달라졌으면 마감이 옮겨진 것이다 — 원장이 새 날짜를 쓴다 (2026-12-31)
        was = _saved_calendar_dates()
        for i in items:
            if i["cmid"] in self.unread and was.get(i["cmid"], i.get("calendar")) != i.get("calendar"):
                i["moved"] = True
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        save_json(C.DEADLINES_FILE, {"updated_at": now, "semester": self.semester, "calendarRows": self.calendar_rows,
                                     "unread": sorted(self.unread), "items": items})
        lines = [f"# 마감 일정  (갱신: {now})", "", "| 마감 | 과목 | 종류 | 항목 | 상태 |", "|---|---|---|---|---|"]
        for i in items:
            flag = "(지남) " if i["due"] < now else ""
            lines.append(f"| {flag}{i['due']} | {i['course']} | {i['type']} | [{i['name']}]({i['url']}) | {i['status']} |")
        (C.DATA_DIR / "deadlines.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return items


def resolve_course(name: str, courses: list[dict]) -> dict | None:
    """캘린더가 적은 과목 이름 → 과목. 캘린더는 '소프트웨어공학론' 처럼 분반·학수번호를 떼고 적는다(2026-09-30 실측)."""
    name = (name or "").strip()
    if not name:
        return None
    for c in courses:
        if c.get("name") == name:
            return c
    short = [c for c in courses if re.sub(r"\s*\[\d+\]\s*\([A-Za-z0-9]+\)\s*$", "", c.get("name", "")).strip() == name]
    return short[0] if len(short) == 1 else None


def _status_of(a: dict) -> str:
    """과제의 화면 상태 — label(제출 완료 · 채점 완료 · 임시 저장 (미제출) …), 예전 모양이면 e클래스 글자."""
    return a.get("label") or a.get("submitted", "") or ""


def _done_of(x: dict) -> dict:
    """{'done': bool} — 모르면 빈 dict (원장이 글자로 짐작한다)."""
    return {"done": bool(x["done"])} if x.get("done") is not None else {}


def merge_deadlines(events: list[dict], assignments: list[dict], quizzes: list[dict], courses: list[dict],
                    videos: list[dict] | None = None) -> list[dict]:
    """캘린더 일정 + 과제 + 퀴즈 + 동영상 → 마감 목록. 같은 활동(cmid)은 한 줄 — 과제 화면의 마감·상태가 캘린더보다 우선하고,
    동영상은 과목 화면의 출석인정 마감이 캘린더(시청 기간 전체)보다 우선한다. 퀴즈도 퀴즈 화면의 종료 일시가 우선한다 —
    오래 열어 두는 퀴즈는 캘린더에 '시작'·'종료' 일정이 따로 있어, 먼저 오는 '시작'이 마감으로 올라갔다 (2026-12-31).
    여닫는 활동(OPEN_CLOSE)이 아니면 줄마다 따로 두고 원장이 가장 이른 것을 쓴다 — 상호평가는 제출 마감 뒤에 평가 마감이 또 있다.
    status 는 화면에 보일 상태(과제는 label), done 은 끝났는가(과제: 제출·채점 / 동영상: 시청, 모르면 없음) — 원장이 이것을 믿는다."""
    by_url = {a["url"]: a for a in assignments}
    vids = {v["url"]: v for v in videos or []}
    closes = {q["url"]: q for q in quizzes if q["due"]}
    rows: dict[str, dict] = {}                  # 활동 주소 → 캘린더에서 온 줄
    items = []
    for v in videos or []:
        if v["due"]:
            items.append({"due": v["due"], "start": "", "course": v["course"], "course_id": v["course_id"], "type": "동영상",
                          "name": v["name"], "url": v["url"], "cmid": v["cmid"], "status": v["status"], "source": "vod",
                          "description": v.get("description", ""), **_done_of(v)})
    vod_urls = {i["url"] for i in items}
    for e in events:
        if e["url"] in vod_urls:
            continue
        a = by_url.get(e["url"]) or {}
        v = vids.get(e["url"]) or {}            # 출석인정 기간을 못 읽은 동영상 — 캘린더 일정에 시청 여부를 얹는다
        q = closes.get(e["url"]) or {}
        c = resolve_course(e["course"], courses)
        row = {"due": a.get("due") or q.get("due") or e["end"], "start": e["start"],
               "course": a.get("course") or (c or {}).get("name") or e["course"],
               "course_id": a.get("course_id") or (c or {}).get("id", ""),
               "type": e["type"], "name": q.get("name") or e["name"], "url": e["url"], "cmid": e.get("cmid") or cmid_of(e["url"]),
               "status": _status_of(a) or v.get("status", ""), "source": "calendar", **_done_of(a or v)}
        mod = mod_of(e["url"])
        twin = rows.get(e["url"])
        if mod == "assign" and twin is None:
            row["calendar"] = e["end"]          # 캘린더가 말한 마감 — 과제 화면을 못 읽는 동안 옮겨졌는지 본다 (write_deadlines)
        if twin is None or mod not in OPEN_CLOSE:
            items.append(row)
            rows.setdefault(e["url"], row)
        elif DUE_FMT.fullmatch(row["due"]) and (not DUE_FMT.fullmatch(twin["due"]) or row["due"] > twin["due"]):
            twin.update(row)                    # 여닫는 활동의 일정이 둘이면 한 줄 — 늦게 끝나는 쪽이 마감이다
    seen = {i["url"] for i in items}
    for a in assignments:
        if a["url"] in seen or not a["due"]:
            continue
        items.append({"due": a["due"], "start": "", "course": a["course"], "course_id": a["course_id"], "type": "과제",
                      "name": a["name"], "url": a["url"], "cmid": a["cmid"], "status": _status_of(a), "source": "assign",
                      **_done_of(a)})
        seen.add(a["url"])
    for q in quizzes:
        if q["url"] in seen or not q["due"]:
            continue
        items.append({"due": q["due"], "start": "", "course": q["course"], "course_id": q["course_id"], "type": "퀴즈",
                      "name": q["name"], "url": q["url"], "cmid": q["cmid"], "status": "", "source": "quiz"})
        seen.add(q["url"])
    items.sort(key=lambda i: i["due"])
    return items


# ---------------------------------------------------------------- 실행

@dataclass
class Result:
    code: int
    counts: dict = field(default_factory=dict)
    error: str | None = None
    full: bool = False              # 전체 과목·과제·마감을 봤다 → 원장이 '사라진 과제'를 판정해도 된다 (F6-R23)
    partial: bool = False
    warnings: list[str] = field(default_factory=list)
    error_kind: str | None = None


def _c3_login():
    """C3_Login_agent 의 login 패키지 (세션 파일 · reauthenticate · session_ok)."""
    if not (C.C3_AGENT_DIR / "login" / "__init__.py").exists():
        raise RuntimeError("학교 로그인에 쓰는 파일이 없습니다 — 앱을 다시 설치해 주세요")
    if str(C.C3_AGENT_DIR) not in sys.path:
        sys.path.insert(0, str(C.C3_AGENT_DIR))
    import login                    # type: ignore[import-not-found]
    return login


def _path_key(rel: str) -> str:
    """manifest 의 상대경로를 견주는 꼴 — 구분자와 대소문자를 맞춘다 (Windows 는 대소문자만 다른 두 이름이 한 파일이다)."""
    return str(rel).replace("\\", "/").casefold()


def _plain_lines(text: str) -> list[str]:
    """글을 견주는 꼴 — 줄 끝 공백과 빈 줄은 저장하고 다시 읽는 사이에 달라진다."""
    return [" ".join(line.split()) for line in (text or "").splitlines() if line.strip()]


def past_courses(courses: list[dict], header: dict | None) -> list[dict]:
    """함께 볼 지난 학기 과목 — 원장에서 읽는다. 원장 문제로 이번 학기 수집이 막히지 않게 실패하면 빈 목록."""
    from . import semesters, store
    try:
        with store.connect() as con:
            return semesters.watch(con, courses, header)
    except Exception as e:                                  # noqa: BLE001
        print(f"   ! 지난 학기 과목을 읽지 못했습니다: {type(e).__name__}")
        return []


def _probe(p, url: str = "") -> None:
    """e클래스(또는 url)에 닿는지 먼저 본다 — 인터넷이 없거나 서버가 멈춘 것을 '세션 만료'로 잘못 알리지 않게."""
    url = url or C.BASE_URL
    req = p.request.new_context(user_agent=C.USER_AGENT, timeout=20_000)
    try:
        r = req.get(url, max_redirects=0)
    except Exception as e:
        raise NetworkError(str(e)[:200]) from e
    finally:
        req.dispose()
    if server_busy(r.status):
        raise PageUnavailable(url, f"서버 응답 {r.status}")


def _saved_courses() -> dict[str, dict]:
    """지난 수집이 적어 둔 과목 {과목 id: {…, activities, read_at}} — 이번에 과목 화면을 못 읽었을 때 빈 목록으로 덮어쓰지 않고,
    그 뒤에 새로 생긴 게시판을 알아보려고 쓴다."""
    out: dict[str, dict] = {}
    for path in (C.PAST_COURSES_FILE, C.COURSES_FILE):
        try:
            out.update({c["id"]: c for c in json.loads(path.read_text(encoding="utf-8"))})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _saved_calendar_dates() -> dict[str, str]:
    """지난 수집에서 캘린더가 말한 과제 마감 {활동 번호: 날짜}."""
    try:
        items = json.loads(C.DEADLINES_FILE.read_text(encoding="utf-8"))["items"]
        return {i["cmid"]: i["calendar"] for i in items if i.get("calendar")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def run(dry_run: bool = False, courses_only: list[str] | None = None, only: set[str] | None = None) -> Result:
    """수집 한 번. 잠금·기록은 runner 몫이고 여기서는 결과(code·건수)만 돌려준다.
    과제·퀴즈·동영상·캘린더를 먼저 다 읽어 저장하고, 오래 걸리는 파일·글은 그 뒤에 받는다 — 파일이 많은 첫 수집이 도중에 끊겨도
    마감은 남는다 (2026-12-31)."""
    only = set(only or ALL_PARTS)
    login = _c3_login()
    login.config.use_browsers()     # C3 의 Chromium — Playwright 드라이버가 뜨기 전에 정해야 자식 프로세스가 물려받는다
    from playwright.sync_api import sync_playwright

    if not login.STATE_FILE.exists() and not login.CRED_FILE.exists():
        print("학교 로그인 기록이 없습니다. 화면의 '로그인 창 열기'로 먼저 로그인하세요.")
        return Result(C.EXIT_LOGIN, error="로그인 기록 없음")
    C.ensure_dirs()
    s = None
    c = None
    try:
        with sync_playwright() as p:
            _probe(p)

            def new_req():
                kw = {"user_agent": C.USER_AGENT, "timeout": 60_000}
                st = login.saved_state()             # 세션 파일이 깨졌으면 None — 로그인한 적 없는 것처럼 다시 로그인한다
                if st is not None:
                    kw["storage_state"] = st
                return p.request.new_context(**kw)

            def connect():
                """로그인된 요청 창구. 다시 로그인하지 못하면 SessionExpired, 서버에 닿지 못한 것이면 NetworkError —
                e클래스나 로그인 서버가 멈춘 것을 '로그인이 필요합니다'로 알리지 않는다 (2026-12-31)."""
                req = new_req()
                state = login.session_state(req, 60_000)
                if state == "ok":
                    return req
                req.dispose()
                if state == "unreachable":
                    raise NetworkError("e클래스가 응답하지 않습니다")
                print("e클래스 로그인이 풀려 다시 로그인합니다...")
                if login.reauthenticate(p):
                    return new_req()
                _probe(p)
                _probe(p, login.config.SSO_LOGIN_URL)
                raise SessionExpired()

            renewed = False

            def renew(req):
                """수집 도중 로그인 화면으로 튕겼다 — 로그인이 정말 풀렸을 때만, 한 수집에 한 번 다시 로그인한다."""
                nonlocal renewed
                if login.session_state(req, 60_000) == "ok":
                    return req
                if renewed:
                    raise SessionExpired()
                renewed = True
                req.dispose()
                return connect()

            c = Client(connect(), renew)
            s = Sync(c, load_manifest(), dry_run)
            if not dry_run and (s.manifest["files"] or s.manifest["posts"]):
                save_json(_manifest_backup(), s.manifest)       # 이번 수집에서 목록이 깨지면 다음 수집이 여기서 잇는다
            s.note_old_boards()

            courses = find_courses(c)
            if courses is None:
                # 개발자: config.COURSE_LIST_URLS 의 주소와 find_courses 의 선택자를 다시 확인한다
                print("과목 목록 화면을 알아보지 못했습니다 — e클래스 화면이 바뀌었을 수 있습니다. 앱을 새 버전으로 바꿔 보세요.")
                return Result(C.EXIT_ERROR, error="과목 목록을 찾지 못했습니다 — e클래스 화면이 바뀌었을 수 있습니다")
            if not courses:
                # 휴학 · 방학 중 학기 전환처럼 이번 학기 수강 과목이 없는 학생 — 오류로 알리지 않고 빈 목록으로 끝낸다 (G7)
                print("이번 학기 수강 과목이 없습니다 — 과제·자료 없이 캘린더 일정만 봅니다.")
            s.semester = getattr(courses, "semester", None)
            past = past_courses(courses, s.semester)
            if courses_only:
                courses = [x for x in courses if x["id"] in courses_only]
                past = [x for x in past if x["id"] in courses_only]
            elif past:
                print(f"방금 끝난 학기 과목 {len(past)}개도 함께 봅니다 (끝난 뒤 {C.TERM_GRACE_DAYS}일까지 — 늦은 제출·채점·성적 공고).")
            watched = [*courses, *past]

            # ① 과제 · 마감
            read: list[tuple[dict, dict]] = []
            for course in courses:
                acts = s.visit(course, only)
                if acts is None:                    # 과목 화면을 못 읽었다 — 전에 알던 활동을 그대로 둔다
                    was = s.before.get(course["id"], {})
                    known, read_at = was.get("activities") or [], was.get("read_at") or ""
                    s.unread.update(a["cmid"] for a in known if a.get("cmid"))
                else:
                    known, read_at = list(acts.values()), datetime.now().isoformat(timespec="seconds")
                    read.append((course, acts))
                s.courses_index.append({**course, "activities": known, "read_at": read_at})
            s.visit_past(past, only)
            if courses and not read and not s._past_acts:
                print("과목 화면이 하나도 열리지 않습니다 — 잠시 뒤 다시 시도하세요. 받아 둔 과제·자료는 그대로 있습니다.")
                if s._busy_now:                     # e클래스가 답하지 않는 것이면 연결 실패처럼 잠시 뒤 다시 한다
                    return Result(C.EXIT_NETWORK, _counts(s, c), error="e클래스 서버 연결 요청에 실패했습니다.", error_kind="network")
                return Result(C.EXIT_ERROR, _counts(s, c), error="과목 화면을 열지 못했습니다 — 잠시 뒤 다시 시도하세요")

            # '사라진 과제'는 캘린더까지 읽었을 때 판정한다. 못 읽은 과목 · 과제 · 퀴즈 화면은 unread 가 하나씩 지키므로 판정을 막지 않는다 —
            # 닫힌 화면 하나가 늘 있으면 다른 과목에서 지워진 과제가 끝까지 남아 알림까지 갔다 (2026-12-31)
            before = s.stats["error"]
            events = s.collect_calendar() if "deadlines" in only else []
            core_errors = s.stats["error"] - before
            if not courses_only:
                save_json(C.COURSES_FILE, s.courses_index)
                save_json(C.PAST_COURSES_FILE, s.past_index)
            # 메타데이터 JSON 은 --dry-run 에서도 갱신한다 (파일·글만 안 받는다). 과목을 골라 돌렸으면 전체 목록을 덮어쓰지 않는다.
            items = []
            if "assign" in only and not courses_only:
                save_json(C.ASSIGNMENTS_FILE, s.assignments)
            if "deadlines" in only and not courses_only:
                items = s.write_deadlines(events)
                print(f"\n== 마감 일정 {len(items)}건 -> data/deadlines.md")
                for i in items[:10]:
                    print(f"   {i['due']}  {i['course'][:18]:18s} {i['type']:6s} {i['name'][:40]}  {i['status']}")

            # ② 파일 · 글 — 받은 것까지는 manifest 에 남아, 끊겨도 다음 수집이 이어 받는다
            # 이전 실패 중 시도 횟수가 적은 파일부터 처리해 특정 파일이 뒤의 대기를 독점하지 않게 한다.
            s.retry_pending_files(watched, only)
            if s.collect_assignment_files() and not courses_only:
                save_json(C.ASSIGNMENTS_FILE, s.assignments)
            if only & {"files", "boards"}:
                for course, acts in read:
                    s.collect_materials(course, acts, only)
                if "boards" in only:
                    s.recheck_posts()
                s.collect_past_materials(only)
            s.retry_pending_files(watched, only)
            s.forget_busy_pages()
            c.req.dispose()
    except SessionExpired:
        print("\n자동으로 로그인하지 못했습니다. '로그인 창 열기'로 한 번 로그인하세요.")
        return Result(C.EXIT_LOGIN, _counts(s, c), error="로그인이 풀렸고 자동으로 다시 로그인하지 못했습니다")
    except Exception as e:                                  # noqa: BLE001
        if is_network_error(e):
            kind = network_error_kind(e)
            message = "e클래스 요청 시간이 초과되었습니다." if kind == "timeout" else "e클래스 서버 연결 요청에 실패했습니다."
            print(f"\n{message}")
            return Result(C.EXIT_NETWORK, _counts(s, c), error=message, error_kind=kind)
        raise

    counts = _counts(s, c)
    counts["deadlines"] = len(items)
    print("\n완료:", ", ".join(f"{k}={v}" for k, v in sorted(s.stats.items())) or "변경 없음", f"(요청 {c.requests}회)")
    full = not courses_only and {"assign", "deadlines"} <= only and not core_errors     # 파일·글에서 난 오류는 과제 판정과 상관없다
    pending = counts["attachmentPending"]
    warnings = [f"과목·과제 정보는 저장했습니다. 첨부파일 {pending}건은 다음 동기화에서 다시 시도합니다."] if pending else []
    return Result(C.EXIT_OK, counts, full=full, partial=bool(pending), warnings=warnings)


def _counts(s: Sync | None, c: Client | None) -> dict:
    if s is None:
        return {}
    return {"courses": len(s.courses_index), "pastCourses": len(s.past_index),
            "assignments": len(s.assignments), "quizzes": len(s.quizzes),
            "videos": len(s.videos),
            "files": s.stats.get("downloaded", 0), "posts": s.stats.get("post_saved", 0),
            "errors": s.stats.get("error", 0), "requests": c.requests if c else 0,
            "attachmentFailures": s.stats.get("attachment_failed", 0),
            "attachmentPending": sum(1 for p in s.manifest["pending_files"].values()
                                     if (s._active_course_ids is None or p["meta"].get("course_id") in s._active_course_ids)
                                     and p["meta"].get("part", "boards" if "post" in p["meta"] else "files") in s._selected_parts),
            "attachmentSkipped": s.stats.get("attachment_skipped", 0)}
