"""첫 화면은 여러 요청이 같은 순간에 출결을 묻는다 — e클래스 과목을 함께 넣어도 하나씩이다 (2026-12-27)."""
import threading

from attendance import service, store

from conftest import ECLASS, NOW  # noqa: E402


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


def test_courses_are_added_once(db):
    def ask():
        with store.connect() as con:
            service.overview(con, eclass=ECLASS, now=NOW)
    for _ in range(4):
        db.execute("DELETE FROM courses")
        db.commit()
        assert together(ask) == []
        assert db.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 2
