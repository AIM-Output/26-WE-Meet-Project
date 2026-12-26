"""학기 — 오늘이 어느 학기인지, 학기 이름·기간·차례를 **한 곳에서** 정한다 (전역 결정 G8). 표준 라이브러리만.

기능마다 '이번 학기'를 따로 계산하면(예전: F3 은 개강·종강 앞뒤 며칠, F5 는 달, F6 은 e클래스 목록 그대로) 학기가 바뀌는 날
화면끼리 말이 달라진다. 그래서 출결(F3)·강의자료(F4)·시험(F5)·e클래스(F6)·브리핑(C4)이 모두 이 모듈에 묻는다.
기능 폴더는 이 폴더를 sys.path 에 더해 `from calendar_core import terms` 로 부른다 (C0 osenv 처럼 공통 기반이라 늘 같이 있다).

학기 id
    '2026-1' 1학기 · '2026-S' 여름 계절학기 · '2026-2' 2학기 · '2026-W' 겨울 계절학기
    앞의 해는 **학년도**다 — 2027년 1월에 듣는 겨울 계절학기도 '2026-W'. (F3 시간표 검색 · e클래스 '2026년 겨울학기'와 같다)

지금 학기 (at)
    기준은 학사일정(F1)의 '제N학기 개강·종강'과 '동계/하계 계절학기'다. 학기는 1 → S → 2 → W 차례로 이어지고,
    **앞 학기가 끝난 다음 날부터 다음 학기**다. 종강 다음 날이면 (수업이 아직 시작하지 않았어도) 계절학기, 계절학기가 끝나면
    (개강 전이어도) 다음 정규 학기. 시작 전이면 phase='before' 이고 화면은 언제 시작하는지를 말한다.
    학사일정을 아직 모으지 못했거나 그 해 것이 올라오지 않았으면 해마다 비슷한 날짜(TYPICAL)로 짐작하고 source='estimate' 로 알린다.
"""
from __future__ import annotations

import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

ORDER = ("1", "S", "2", "W")                    # 한 학년도 안의 차례
NAMES = {"1": "1학기", "S": "여름 계절학기", "2": "2학기", "W": "겨울 계절학기"}
SEASONAL = ("S", "W")
# 학사일정이 없을 때 짐작하는 기간 (월, 일) — 전남대 2025~2027 학사일정에서 해마다 며칠만 다르다. 겨울은 다음 해 1월까지
TYPICAL = {"1": ((3, 2), (6, 22)), "S": ((6, 23), (7, 25)), "2": ((9, 1), (12, 21)), "W": ((12, 22), (1, 25))}

# 막 끝난 학기 — 끝난 뒤 이 날수까지는 지난 학기도 함께 본다: e클래스 수집(F6) · 기본값 출석과 오늘 수업(F3) · 대화의 출결(F9).
# 전남대 학사일정에서 성적제출 마감(정정까지 끝)이 종강 14일 뒤다. 출결도 e클래스와 같은 값을 쓴다 (2026-12-26 사용자 결정).
GRACE_DAYS = 14

ID_RE = re.compile(r"^(\d{4})-(1|S|2|W)$")
_OPEN = re.compile(r"^\s*제\s*([12])\s*학기\s*개강\s*$")
_CLOSE = re.compile(r"^\s*제\s*([12])\s*학기\s*종강\s*$")
# 이름이 **정확히** 맞는 것만 — '동계 계절학기 성적제출 마감', 다른 대학의 '동계 계절학기 수강신청'은 학기 기간이 아니다
_SEASON = re.compile(r"^\s*(동계|하계|겨울|여름)\s*계절\s*학기(?:\s*(?:수업|강의)\s*기간)?\s*$")
# e클래스 '나의 강의실' 머리글 — '2026년 겨울학기' · '2026년 2학기' (2026-12-26 실측)
_ECLASS = re.compile(r"(\d{4})\s*(?:년도?|학년도)?\s*제?\s*(1|2|여름|겨울|하계|동계)\s*(?:계절)?\s*학기")
_SEASON_CODE = {"하계": "S", "여름": "S", "동계": "W", "겨울": "W"}

_cache: dict[str, Any] = {"key": None, "value": None}


# ---------------------------------------------------------------- 이름 · 차례

def parse(sid: Optional[str]) -> Optional[tuple[int, str]]:
    m = ID_RE.match(sid or "")
    return (int(m.group(1)), m.group(2)) if m else None


def valid(sid: Optional[str]) -> bool:
    return parse(sid) is not None


def is_seasonal(sid: Optional[str]) -> bool:
    p = parse(sid)
    return bool(p and p[1] in SEASONAL)


def short(sid: Optional[str]) -> str:
    """'겨울 계절학기' — 같은 학년도 안에서 부를 때."""
    p = parse(sid)
    return NAMES[p[1]] if p else (sid or "")


def label(sid: Optional[str]) -> str:
    """'2026학년도 겨울 계절학기' — 학기 선택·머리글."""
    p = parse(sid)
    return f"{p[0]}학년도 {NAMES[p[1]]}" if p else (sid or "")


def sort_key(sid: Optional[str]) -> tuple[int, int]:
    p = parse(sid)
    return (p[0], ORDER.index(p[1])) if p else (0, 0)


def shift(sid: str, n: int) -> str:
    """n 학기 뒤(앞) — shift('2026-W', 1) == '2027-1'."""
    year, i = sort_key(sid)
    i += n
    return f"{year + i // len(ORDER)}-{ORDER[i % len(ORDER)]}"


def regular_of(sid: Optional[str]) -> str:
    """계절학기가 붙는 정규 학기 — '2026-W' → '2026-2' (학사일정·장학처럼 정규 학기로만 묶는 곳)."""
    return shift(sid, -1) if is_seasonal(sid) else (sid or "")


def from_eclass(text: Optional[str]) -> Optional[str]:
    """e클래스 머리글 '2026년 겨울학기' → '2026-W'. 모르는 모양이면 None."""
    m = _ECLASS.search(text or "")
    if not m:
        return None
    return f"{m.group(1)}-{_SEASON_CODE.get(m.group(2), m.group(2))}"


# ---------------------------------------------------------------- 학사일정(F1) 읽기

def f1_db() -> Path:
    base = os.environ.get("F1_DATA_DIR")
    root = Path(os.environ.get("F1_AGENT_DIR") or PROJECT_ROOT / "F1_Bachelor_agent")
    return (Path(base) if base else root / "data") / "academic.db"


def _d(s: Optional[str]) -> Optional[date]:
    try:
        return date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def _stamp(path: Path) -> tuple:
    """DB 가 바뀌었는지 — WAL 모드라 새로 쓴 것은 -wal 파일에 먼저 있다."""
    out: list = [str(path)]
    for p in (path, path.with_name(path.name + "-wal")):
        try:
            st = p.stat()
            out += [st.st_mtime_ns, st.st_size]
        except OSError:
            out += [None, None]
    return tuple(out)


def _rows(path: Path) -> Optional[list[tuple]]:
    if not path.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(items)")}
        src = "source_key" if "source_key" in cols else "''"
        return con.execute(f"SELECT title, start_date, end_date, {src} FROM items "
                           "WHERE removed_at IS NULL AND start_date IS NOT NULL AND title LIKE '%학기%'").fetchall()
    except sqlite3.Error:
        return None
    finally:
        con.close()


def calendar(db: Optional[Path] = None) -> dict[str, dict]:
    """학사일정에 있는 학기 기간만 — {'2026-W': {'start': '2026-12-28', 'end': '2027-01-22'}, …}. 못 읽으면 {}."""
    path = Path(db or f1_db())
    key = _stamp(path)
    if _cache["key"] == key:
        return _cache["value"]
    out: dict[str, dict] = {}
    seasons: dict[str, tuple[int, str, str]] = {}
    for title, s, e, source in _rows(path) or []:
        start, end = _d(s), _d(e)
        if not start:
            continue
        if m := _OPEN.match(title or ""):
            out.setdefault(f"{start.year}-{m.group(1)}", {})["start"] = start.isoformat()
        elif m := _CLOSE.match(title or ""):
            # 2학기 종강이 해를 넘기면(1~2월) 앞 해의 2학기다
            year = start.year - 1 if m.group(1) == "2" and start.month <= 2 else start.year
            out.setdefault(f"{year}-{m.group(1)}", {})["end"] = start.isoformat()
        elif (m := _SEASON.match(title or "")) and end and end > start:
            code = _SEASON_CODE[m.group(1)]
            year = start.year - 1 if code == "W" and start.month <= 2 else start.year
            rank = 0 if source == "jnu_calendar" else 1        # 학교 학사일정 표가 공지에서 읽은 것보다 먼저
            sid = f"{year}-{code}"
            if sid not in seasons or rank < seasons[sid][0]:
                seasons[sid] = (rank, start.isoformat(), end.isoformat())
    for sid, (_, a, b) in seasons.items():
        out[sid] = {"start": a, "end": b}
    _cache.update(key=key, value=out)
    return out


def reset_cache() -> None:
    _cache.update(key=None, value=None)


def _typical(sid: str) -> tuple[date, date]:
    year, code = parse(sid)                      # type: ignore[misc]
    (m1, d1), (m2, d2) = TYPICAL[code]
    return date(year, m1, d1), date(year + (1 if m2 < m1 else 0), m2, d2)


def period(sid: str, db: Optional[Path] = None) -> Optional[dict]:
    """한 학기의 기간 {start, end, known} — 학사일정 값이 있으면 그것, 없는 쪽만 짐작. known = 둘 다 학사일정 값."""
    if not valid(sid):
        return None
    have = calendar(db).get(sid, {})
    ts, te = _typical(sid)
    start, end = _d(have.get("start")) or ts, _d(have.get("end")) or te
    return {"start": start.isoformat(), "end": max(start, end).isoformat(),
            "known": bool(have.get("start") and have.get("end"))}


# ---------------------------------------------------------------- 지금 학기

def _timeline(day: date, db: Optional[Path], back: int = 1) -> list[dict]:
    """오늘 앞(back 년)뒤(1년) 학기를 이어 붙인 줄 — 앞 학기와 겹치면 뒤 학기를 민다."""
    cal = calendar(db)
    out: list[dict] = []
    for year in range(day.year - back, day.year + 2):
        for code in ORDER:
            sid = f"{year}-{code}"
            have = cal.get(sid, {})
            ts, te = _typical(sid)
            ks, ke = _d(have.get("start")), _d(have.get("end"))
            s, e = ks or ts, ke or te
            if out:
                s = max(s, out[-1]["e"] + timedelta(days=1))
            out.append({"id": sid, "s": s, "e": max(s, e), "start": ks, "end": ke})
    return out


def kdate(d: Any) -> str:
    """'12월 28일'."""
    d = d if isinstance(d, date) else _d(d)
    return f"{d.month}월 {d.day}일" if d else ""


def _day(day: Any) -> date:
    if day is None:
        return date.today()
    return day.date() if isinstance(day, datetime) else day


def of(day: Any, db: Optional[Path] = None) -> str:
    """그 날짜의 학기 id (학기와 학기 사이면 다음 학기)."""
    d = _day(day)
    return next(t["id"] for t in _timeline(d, db) if d <= t["e"])


def at(day: Any = None, db: Optional[Path] = None) -> dict:
    """오늘의 학기 — 모든 기능의 기본 학기.

    {id, label, name, kind: regular|seasonal, phase: in|before, start, end, vacation, prev, next, source, text}
      start·end   학사일정 값 (아직 없으면 null — 짐작한 날짜를 사실처럼 주지 않는다)
      vacation    정규 학기 수업 중이 아니다 (계절학기 · 개강 전)
      prev·next   {id, label, name, start, end}
      source      academic = 학사일정으로 정했다 · estimate = 해마다 비슷한 날짜로 짐작했다
      text        화면에 그대로 쓰는 한 문장
    """
    d = _day(day)
    line = _timeline(d, db)
    i = next(k for k, t in enumerate(line) if d <= t["e"])
    cur, prev, nxt = line[i], line[i - 1] if i else None, line[i + 1] if i + 1 < len(line) else None
    before = d < cur["s"]
    regular = not is_seasonal(cur["id"])
    # 오늘이 이 학기인 까닭(앞 학기의 끝 · 이 학기의 끝)이 학사일정에 있는가
    lower = bool((prev and prev["end"]) or (cur["start"] and d >= cur["start"]))
    source = "academic" if lower and (before or cur["end"]) else "estimate"
    out = {
        "id": cur["id"], "label": label(cur["id"]), "name": short(cur["id"]),
        "kind": "regular" if regular else "seasonal", "phase": "before" if before else "in",
        "start": cur["start"].isoformat() if cur["start"] else None, "end": cur["end"].isoformat() if cur["end"] else None,
        "vacation": before or not regular, "today": d.isoformat(),
        "prev": _brief(prev), "next": _brief(nxt), "source": source,
    }
    out["text"] = _text(out)
    return out


def _brief(t: Optional[dict]) -> Optional[dict]:
    if not t:
        return None
    return {"id": t["id"], "label": label(t["id"]), "name": short(t["id"]),
            "start": t["start"].isoformat() if t["start"] else None, "end": t["end"].isoformat() if t["end"] else None}


def _text(t: dict) -> str:
    """오늘의 학기를 한두 문장으로. 모르는 날짜는 모른다고 쓴다."""
    prev = t["prev"] or {}
    if t["kind"] == "seasonal":
        if t["phase"] == "in" and t["start"] and t["end"]:
            s = f"{t['name']} 기간입니다 ({kdate(t['start'])} ~ {kdate(t['end'])})."
        else:
            s = f"{prev.get('name', '')}가 {kdate(prev.get('end'))}에 끝났습니다. " if prev.get("end") else ""
            s += (f"{t['name']}는 {kdate(t['start'])}에 시작합니다." if t["start"]
                  else f"{t['name']} 수업 기간은 아직 학사일정에 없습니다.")
    elif t["phase"] == "before":
        season = "겨울방학" if t["id"].endswith("-1") else "여름방학"
        s = f"{season}입니다. " + (f"{t['name']}는 {kdate(t['start'])}에 개강합니다." if t["start"]
                                else f"{t['label']} 개강일은 아직 학사일정에 올라오지 않았습니다.")
    elif t["start"] and t["end"]:
        s = f"{t['label']} ({kdate(t['start'])} 개강 ~ {kdate(t['end'])} 종강)."
    else:
        s = f"{t['label']}입니다."
    if t["source"] != "estimate":
        return s
    # 앞 문장이 이미 '아직 학사일정에 없다'고 했으면 되풀이하지 않는다
    return s + ("" if "아직 학사일정에" in s else " 학사일정에 이 기간이 아직 없어") + " 해마다 비슷한 날짜로 짐작했습니다."


def options(ids: Iterable[str], current: str, counts: Optional[dict[str, int]] = None) -> list[dict]:
    """학기 선택 목록 — 자료가 있는 학기 + 지금 학기, 최근 학기부터. [{id, label, name, current, start, end[, count]}]"""
    seen = sorted({i for i in ids if valid(i)} | ({current} if valid(current) else set()), key=sort_key, reverse=True)
    cal = calendar()
    out = []
    for sid in seen:
        row = {"id": sid, "label": label(sid), "name": short(sid), "current": sid == current,
               "start": cal.get(sid, {}).get("start"), "end": cal.get(sid, {}).get("end")}
        if counts is not None:
            row["count"] = counts.get(sid, 0)
        out.append(row)
    return out


def spans(day: Any = None, db: Optional[Path] = None, back: int = 2) -> list[dict]:
    """캘린더 '학기' 보기의 칸 — 학기마다 어느 달부터 어느 달까지 한 화면에 놓는가 (C1-R04). 오래된 학기부터.

    [{id, label, from: 'YYYY-MM', to: 'YYYY-MM', since: 'YYYY-MM-DD'}]
      정규 학기   개강하는 달 ~ 종강하는 달 (2학기 9~12월)
      계절학기    정규 학기가 끝난 다음 날의 달 ~ 다음 개강 전달 (겨울 12~2월) — 방학까지 넣어야 어느 칸에도 없는 달이 안 생긴다
      since       이날부터 이 칸으로 연다. 학기가 갈리는 달(12월)은 두 칸에 다 있어 날짜로 가른다
    """
    line = _timeline(_day(day), db, back)
    out = []
    for i, t in enumerate(line):
        if is_seasonal(t["id"]):
            nxt = line[i + 1]["s"] if i + 1 < len(line) else _typical(shift(t["id"], 1))[0]
            since, last = line[i - 1]["e"] + timedelta(days=1), max(t["e"], nxt.replace(day=1) - timedelta(days=1))
        else:
            since, last = t["s"].replace(day=1), t["e"]
        out.append({"id": t["id"], "label": label(t["id"]), "from": since.isoformat()[:7], "to": last.isoformat()[:7],
                    "since": since.isoformat()})
    return out


def ended_within(sid: str, day: Any, days: int, db: Optional[Path] = None) -> bool:
    """그 학기가 끝난 지 days 일 안인가 (끝난 날 다음 날부터 센다). 진행 중이거나 시작 전이면 False."""
    p = period(sid, db)
    if not p:
        return False
    gap = (_day(day) - date.fromisoformat(p["end"])).days
    return 0 < gap <= days


__all__ = ["GRACE_DAYS", "NAMES", "ORDER", "SEASONAL", "at", "calendar", "ended_within", "f1_db", "from_eclass", "is_seasonal", "kdate", "label", "of",
           "options", "parse", "period", "regular_of", "reset_cache", "shift", "short", "sort_key", "spans", "valid"]
