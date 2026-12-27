"""첫 화면은 여러 요청이 같은 순간에 시험을 묻는다 — 임의 일정을 함께 잡고 공지를 함께 읽어도 시험은 하나씩이다 (2026-12-27)."""
import threading
from datetime import date

from exams import defaults, service, store

from conftest import TODAY, courses, make_eclass  # noqa: E402


def together(work, n=6):
    """스레드 n 개가 같은 순간에 work() 를 부른다 — 난 오류를 모아 돌려준다."""
    gate, errors = threading.Barrier(n), []

    def one():
        gate.wait()
        try:
            work()
        except Exception as e:                    # noqa: BLE001 — 스레드 안의 오류를 모아 밖에서 본다
            errors.append(f"{type(e).__name__}: {e}")
    threads = [threading.Thread(target=one) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def test_default_exams_are_made_once(db, semester):
    def ask():
        with store.connect() as con:
            defaults.ensure(con, date(2026, 10, 1), courses)
    for _ in range(4):
        db.execute("DELETE FROM exams")
        db.execute("DELETE FROM meta")
        db.commit()
        assert together(ask) == []
        assert db.execute("SELECT COUNT(*) FROM exams").fetchone()[0] == 2        # 두 과목의 중간고사


def test_a_notice_is_read_once(db):
    make_eclass([("74245", "2026-10-02 10:00", "중간고사 안내", "중간고사: 10월 21일(수) 13:00, 공대 7호관 305호"),
                 ("74261", "2026-10-02 10:00", "중간고사 안내", "중간고사: 10월 22일(목) 15:00, 공대 7호관 101호")])
    told = []

    def ask():
        with store.connect() as con:
            service.ensure_sync(con, TODAY, notify=lambda **kw: told.append(kw), get_courses=courses)
    for _ in range(4):
        db.execute("DELETE FROM exams")
        db.execute("DELETE FROM meta")
        db.commit()
        assert together(ask) == []
        assert [r["date"] for r in store.exam_rows(db)] == ["2026-10-21", "2026-10-22"]
    assert told == []                             # 처음 찾은 시험은 연기도 확정도 아니다
