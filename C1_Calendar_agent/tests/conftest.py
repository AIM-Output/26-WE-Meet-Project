"""테스트 공통 — 임시 data/ 와 가짜 학사일정 DB(F1)를 쓴다. 내 일정도, 실제 학사일정도 건드리지 않는다."""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="c1test_"))
os.environ["C1_DATA_DIR"] = str(_TMP / "c1")
os.environ["F1_DATA_DIR"] = str(_TMP / "f1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

# 2026-12-26 실측 학사일정(F1 items)에서 학기 기간에 쓰는 행 + 이름이 비슷해서 잘못 잡기 쉬운 행
F1_ROWS = [
    ("jnu_calendar", "제2학기 개강", "2025-09-01", None),
    ("jnu_calendar", "제2학기 종강", "2025-12-22", None),
    ("jnu_calendar", "동계 계절학기", "2025-12-26", "2026-01-22"),
    ("jnu_calendar", "제1학기 개강", "2026-03-03", None),
    ("jnu_calendar", "제1학기 종강", "2026-06-23", None),
    ("jnu_calendar", "하계 계절학기", "2026-06-29", "2026-07-23"),
    ("jnu_calendar", "제2학기 개강", "2026-09-01", None),
    ("jnu_calendar", "제2학기 종강", "2026-12-21", None),
    ("jnu_calendar", "동계 계절학기", "2026-12-28", "2027-01-22"),
    ("jnu_calendar", "동계 계절학기 성적제출 마감", "2027-01-28", None),
    ("jnu_calendar", "제2학기 성적정정 마감", "2026-12-31", None),
    ("jnu_notice", "동계 계절학기 수업기간", "2026-12-29", "2027-01-21"),
    ("jnu_notice", "한국대학교 동계 계절학기 수강신청", "2026-11-20", "2026-11-25"),
]


def make_f1(rows=F1_ROWS, removed=()):
    from calendar_core import terms
    path = terms.f1_db()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE items (ident TEXT PRIMARY KEY, source_key TEXT, title TEXT, start_date TEXT, end_date TEXT, removed_at TEXT)")
    for i, (src, title, start, end) in enumerate(rows):
        con.execute("INSERT INTO items VALUES (?, ?, ?, ?, ?, ?)", (f"i{i}", src, title, start, end, "x" if title in removed else None))
    con.commit()
    con.close()
    terms.reset_cache()


@pytest.fixture()
def f1():
    make_f1()
    yield
    no_f1()


def no_f1():
    from calendar_core import terms
    if terms.f1_db().exists():
        terms.f1_db().unlink()
    terms.reset_cache()
