"""빈 화면의 이유 — 모아 올 것이 없을 때 '없음'만 보여 주지 않고 **왜 없는지**를 말한다 (전역 결정 G8). 표준 라이브러리만.

과목에 딸린 화면(과제·공지·자료·출결·시험)은 과목이 없으면 다 같이 비는데, 까닭은 학생마다 다르다 — 아직 연결을 안 했거나,
휴학이거나, 계절학기를 안 듣거나, 개강 전이거나, e클래스가 아직 안 바뀌었거나. 백엔드가 여기서 한 번 정해
`/api/status` 의 term.reason 으로 내려주고 모든 화면이 같은 말을 쓴다.

    {code, title, short, text, action}      short = 기능 타일 한 줄 · action = 화면이 붙일 단추: login · sync · profile · None
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

from . import terms

DONE_STATES = ("수료", "졸업유예", "졸업")


def _reason(code: str, short: str, title: str, text: str, action: Optional[str] = None) -> dict:
    return {"code": code, "title": title, "short": short, "text": " ".join(text.split()), "action": action}


def _checked(checked_at: Any) -> str:
    """'12월 20일' — 마지막으로 e클래스를 본 날. 오늘이면 빈 문자열."""
    if not checked_at:
        return ""
    try:
        d = datetime.fromisoformat(str(checked_at)).date()
    except ValueError:
        return ""
    return "" if d == date.today() else terms.kdate(d)


def no_courses(term: dict, *, connected: bool = True, enrollment: Optional[str] = None,
               eclass_semester: Optional[str] = None, checked_at: Any = None) -> dict:
    """이번 학기(term = terms.at())에 e클래스 과목이 하나도 없는 까닭.

    connected        e클래스를 한 번이라도 모아 봤는가
    enrollment       프로필의 학적 (재학 · 휴학 · 졸업유예 · 수료). 모르면 None
    eclass_semester  마지막으로 봤을 때 e클래스 '나의 강의실'이 보여 준 학기 id. 모르면 None
    checked_at       마지막으로 e클래스를 본 시각
    """
    name = term["name"]
    if not connected:
        return _reason("not_connected", "e클래스 연결 전", "아직 e클래스를 연결하지 않았습니다",
                       "학교 통합로그인으로 한 번 로그인하면 수강 과목의 과제·공지·강의자료를 모아 옵니다.", "login")
    if enrollment == "휴학":
        return _reason("leave", "휴학 중", f"휴학 중이라 {name} 과목이 없습니다",
                       "프로필 학적이 '휴학'이고 e클래스에도 수강 과목이 없습니다. 복학하는 학기에 과목이 열리면 다음 동기화 때 들어옵니다. "
                       "학적이 바뀌었으면 프로필을 고쳐 주세요.", "profile")
    if enrollment in DONE_STATES:
        return _reason("completed", f"학적 {enrollment}", f"{enrollment} 상태라 {name} 과목이 없습니다",
                       f"프로필 학적이 '{enrollment}'이고 e클래스에도 수강 과목이 없습니다. 학적이 바뀌었으면 프로필을 고쳐 주세요.", "profile")
    behind = bool(eclass_semester and eclass_semester != term["id"]
                  and terms.sort_key(eclass_semester) < terms.sort_key(term["id"]))
    starts = f"수업은 {terms.kdate(term['start'])}에 시작합니다." if term["phase"] == "before" and term["start"] else ""
    if behind:
        seen = _checked(checked_at)
        old = terms.short(eclass_semester)
        when = f"마지막 동기화({seen}) 때 e클래스는 아직 {old} 과목을 보여 줬습니다." if seen else f"e클래스는 지금도 {old} 과목을 보여 줍니다."
        return _reason("pending", "과목 열리기 전", f"e클래스에 아직 {name} 과목이 열리지 않았습니다",
                       f"{when} {name} 과목이 열리면 다음 동기화 때 들어옵니다. {starts}", "sync")
    if term["kind"] == "seasonal":
        nxt = term.get("next") or {}
        later = (f"다음은 {nxt['name']}이고 {terms.kdate(nxt['start'])}에 개강합니다." if nxt.get("start")
                 else f"다음은 {nxt.get('name', '정규 학기')}입니다(개강일은 아직 학사일정에 없습니다).")
        return _reason("seasonal_none", "계절학기 과목 없음", f"이번 {name}에 듣는 과목이 없습니다",
                       f"e클래스의 {name} 과목 목록이 비어 있습니다. {later}")
    if term["phase"] == "before":
        return _reason("before_open", "개강 전", f"{name} 개강 전이라 아직 과목이 없습니다",
                       f"{term['text']} e클래스에 새 학기 과목이 열리면 다음 동기화 때 들어옵니다.", "sync")
    return _reason("no_courses", "수강 과목 없음", f"e클래스에 {name} 수강 과목이 없습니다",
                   "수강신청·정정이 e클래스에 반영되기까지 며칠 걸릴 수 있습니다. 휴학 중이면 프로필의 학적을 '휴학'으로 바꿔 주세요.", "sync")


def watching(term: dict, courses: int, ahead: Optional[str] = None) -> str:
    """과목은 있는데 아직 올라온 것이 없을 때 덧붙이는 문장 (제목 '아직 올라온 과제가 없습니다'는 화면이 붙인다).
    ahead = 이번 학기 과목은 없고 e클래스가 먼저 넘어간 학기 — courses 는 그 학기 과목 수."""
    if ahead:
        return f"e클래스가 먼저 {terms.short(ahead)} 과목 {courses}개를 보여 주고 있습니다."
    starts = f" 수업은 {terms.kdate(term['start'])}에 시작합니다." if term["phase"] == "before" and term["start"] else ""
    return f"{term['name']} 과목 {courses}개를 보고 있습니다.{starts}"


__all__ = ["no_courses", "watching"]
