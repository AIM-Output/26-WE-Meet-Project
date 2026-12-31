"""게시판을 가르는 규칙 — 안의 글을 읽을 게시판인가, 이름이 곧 공지인 게시판인가 (F6-R74~R77, 2026-12-31).

공지사항 게시판에 글을 쓰지 않고, 알릴 일이 생길 때마다 '11월 5일 휴강 안내 (수업 없음)' 같은 이름의 게시판을 새로 만드는 교수가 있다.
2026-12-31 실측(과목 7개 가운데 하나): 게시판 14개 중 11개가 그랬다. 자세한 말은 게시판 설명에 있고 안에 글은 하나도 없었다. 열한 곳 모두
학생도 글을 쓸 수 있어서 '교수만 쓰는 게시판'으로는 찾을 수 없다 → 이름으로 가른다.

  이름                                              안의 글            이름이 공지인가
  공지사항 · 자료실 · Notice                          모두               아니다
  휴강 공지 · 강의자료 변경 안내                       모두               그렇다
  11월 5일 휴강 안내 · 강의실 변경 알림 · … 진행함       교수·조교 것만       그렇다
  중간고사 성적 · 과제 1                               교수·조교 것만       설명이 있으면
  안내사항 · 알림방                                   교수·조교 것만       아니다
  조별 발표자료 · Q&A 및 공지 (학생이 쓸 수 있으면)       교수·조교 것만       아니다
  강좌 Q&A · 자유게시판 · 1조 · 과제 제출               읽지 않는다          아니다

이름과 설명은 게시판을 만든 사람(교수·조교)이 쓴 것이라 모아도 되지만, 안의 글에는 학생 것이 섞인다. e클래스가 '공지' 종류로 만든 게시판
(과목 화면의 아이콘이 ubboard_notice)은 학생이 쓸 수 없으므로 이름과 상관없이 모두 읽는다.
교수·조교 = 과목 화면에 적힌 이름(staff_of) + 학생이 쓸 수 없는 게시판에 글을 올린 사람(collect_board).
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

from . import config as C

NAMED = "게시판 이름에 적은 공지"          # 새 글 화면의 '게시판' 칸 — 이름을 그대로 적으면 제목과 같은 말이 두 번 나온다
FOLDER = "이름에 적은 공지"              # 파일을 두는 폴더. 게시판마다 폴더를 만들면 이름이 길어 Windows 의 경로 길이(260자)를 넘는다


def key_of(cmid: str) -> str:
    """이름에 적은 공지의 번호 — manifest 의 posts 에서 글('<게시판>:<글>')과 나란히 둔다."""
    return f"{cmid}:board"


def is_files(board: str) -> bool:
    """자료실인가 — 새 글을 한 건씩 알리지 않고 하루치를 묶는다(feed). 나머지는 모두 공지로 다룬다."""
    low = (board or "").lower()
    return any(w in low for w in C.BOARD_FILES) and not any(w in low for w in C.BOARD_NOTICE)


class Board(NamedTuple):
    posts: str                          # 안의 글 — 'all' 모두 · 'staff' 교수·조교가 쓴 것만 · '' 열지 않는다
    named: Optional[bool]               # 이름이 공지인가 — True · False · None(이름만으로는 모른다: 설명이 있으면 공지)
    mixed: bool = False                 # 'all' 이지만 이름으로 보아 학생 글이 섞인다 — 학생이 쓸 수 있는 게시판이면 교수·조교 것만


# 학생 글이 올라오는 곳
_STUDENTS = re.compile(
    r"q\s*(?:&|n|/|and)\s*a(?![a-z])|질의(?:\s*응답)?|질문|묻고|문의|답변|상담"
    r"|익명|자유|소통|잡담|수다|커뮤니티|토론|토의|의견|건의|소감|후기|감상|자기\s*소개|방명록|투표"
    r"|제출|업로드|공유|조별|\d\s*조(?![가-힣])|(?<![a-z])[a-z]\s*조(?![가-힣])|모둠|그룹|팀(?!장|즈)|스터디"
    r"|\b(?:questions?|ask|discuss\w*|forum|free|anonymous|teams?|groups?|submi\w*|upload|feedback)\b")
# 어느 과목에나 있을 이름 — 이것만 남으면 이름이 말해 주는 것이 없다
_GENERAL = re.compile(
    r"공지\s*(?:사항)?|안내\s*사항|알림\s*(?:방|판|장|마당|사항)?|안내|게시판|게시글|자료\s*실?|필독|중요|전체|소식|강의|수업|학습|과목|강좌|교과목"
    r"|교수님?|조교|분반|학기|주차별?|\b(?:notices?|announcements?|board|class|course|lecture|info(?:rmation)?|news|materials?|important)\b"
    r"|[\W\d_]+")
_AND = re.compile(r"(?<![가-힣])[및와과](?![가-힣])")           # 'Q&A 및 공지' — 둘을 함께 담는 게시판이라는 말뿐이다
_DATE = re.compile(r"(?<!\d)\d{1,2}\s*월\s*\d{1,2}\s*일"
                   r"|(?<![\d/.])(?:1[0-2]|0?[1-9])\s*/\s*(?:3[01]|[12]\d|0?[1-9])(?![\d/]|\s*(?:조|팀|반|분반|차|학기|학년))")
# 무슨 일을 알리는 말. '정보강의실' · '연휴 강의'의 보강·휴강과 '연기 실습'(연극)은 아니다
_SAYS = re.compile(
    r"(?<!연)휴\s*강|(?<![가-힣])보\s*강|종\s*강|개\s*강|변경|바뀌|바뀝|취소|연장|대체|마감|긴급|없음|없습|불가|(?:주의|유의)\s*사항"
    r"|연기\s*(?:$|[)\].,!]|됨|됩|되|함|합|하|된|안내|공지)"
    r"|(?:니다|세요|시오|시길|[아어해]요|[이예]요|바람|예정|있음|할\s*것"
    r"|(?:진행|실시|시행|확인|필요|가능|완료|공개|제공|운영|참고|환산|반영)\s*(?:함|됨|임))[\s.!~)\]]*$"
    r"|\bno\s+class|\bcancel|\bpostpon|\bresched|\bmoved\s+to\b|\bchanged?\b|\breminder\b|\bdeadline\b")
_FILES_END = re.compile(r"자료\s*실?\W*$")         # '보강 자료실' — 자료를 모아 두는 곳이지 보강을 알리는 말이 아니다
_TELLS = re.compile(r"안내(?!\s*사항)|알림(?!\s*(?:방|판|장|마당|사항))|알립|알려|필독")


def sort_of(name: str, kind: str = "") -> Board:
    """게시판 이름(+ 아이콘이 말하는 종류 'notice' · 'qna' …) → 무엇을 읽을지."""
    low = " ".join((name or "").lower().split())
    rest = _GENERAL.sub(" ", low).strip()
    notice = kind == "notice" or any(w in low for w in C.BOARD_NOTICE)
    files = not notice and is_files(low)
    students = bool(_STUDENTS.search(low)) or kind in ("qna", "anonymous", "group", "team")
    if notice or files:
        says = bool(rest) and bool(_SAYS.search(low) or (notice and _DATE.search(low))) and not _FILES_END.search(low)
        topic = notice and _AND.sub(" ", _GENERAL.sub(" ", _STUDENTS.sub(" ", low))).strip()
        return Board("all", says or (None if topic else False), students)
    if rest and (_SAYS.search(low) or _TELLS.search(low) or _DATE.search(low)):
        return Board("staff", True)
    if students:
        return Board("", False)
    return Board("staff", None if rest else False)


def kind_of(link) -> str:
    """과목 화면의 게시판 아이콘 → 종류. '…mod_icon/ubboard_notice' → 'notice', 보통 게시판이면 ''."""
    img = link.find("img", src=True)
    m = re.search(r"ubboard_([a-z]+)", img["src"]) if img is not None else None
    return m.group(1) if m else ""


def staff_of(soup) -> frozenset[str]:
    """과목 화면에 적힌 교수와 조교의 이름 — 게시판에서 누가 쓴 글인지 가를 때만 쓰고 저장하지 않는다."""
    names = []
    for box in soup.select("div.professor-info"):
        for head in box.select(".media-heading"):
            names.append("".join(str(s) for s in head.find_all(string=True, recursive=False)))      # '김하늘 <sub>교수님</sub>'
        names += [a.get_text(" ", strip=True) for a in box.select(".prof_menus .dropdown-menu a")]
    return frozenset(n for n in (" ".join(x.split()) for x in names) if n)


def writer_of(row, soup) -> str:
    """글 목록 한 줄의 작성자. 몇째 칸인지는 표가 스스로 말한다(col.writer) — 모르면 ''."""
    cols = [c.get("class") or [] for c in soup.select(".ubboard_table col")]
    at = next((i for i, c in enumerate(cols) if "writer" in c), None)
    cells = row.select("td")
    return " ".join(cells[at].get_text(" ", strip=True).split()) if at is not None and at < len(cells) else ""


def can_write(soup) -> bool:
    """내가(학생이) 글을 쓸 수 있는 게시판인가 — '쓰기' 단추."""
    return soup.select_one('.ubboard_list a[href*="write.php"]') is not None


def description_of(soup):
    """게시판 화면의 설명 상자. 게시판 화면이 아니면 LookupError, 설명을 적지 않은 게시판이면 None."""
    page = soup.select_one(".ubboard_list")
    if page is None:
        raise LookupError("게시판 화면이 아닙니다")
    return page.find("div", class_="generalbox", recursive=False)


def text_of(box) -> str:
    """설명 상자 → 글. 문단에서만 줄을 바꾼다 — '<b>12월 3일</b> 휴강'이 두 줄로 갈리면 날짜와 휴강이 떨어진다.
    사진·영상은 받지 않고 있다는 것만 적는다(성적표 사진에는 다른 학생의 점수가 있다)."""
    if box is None:
        return ""
    media = len(box.select("img, video, iframe, audio"))
    for s in box.find_all(string=True):
        s.replace_with(type(s)(" ".join(f"|{s}|".split())[1:-1]))       # HTML 의 줄바꿈은 빈칸이다 (양끝 빈칸은 남긴다)
    for el in box.find_all(["br", "p", "div", "li", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6"]):
        el.insert_before("\n")
        el.insert_after("\n")
    for el in box.find_all(["td", "th"]):
        el.insert_after(" ")
    lines = [t for t in (" ".join(x.split()) for x in box.get_text("").split("\n")) if t]
    if media:
        lines.append(f"(사진이나 영상 {media}개가 있습니다 — e클래스에서 볼 수 있습니다)")
    return "\n".join(lines)
