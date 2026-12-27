"""첫 화면은 여러 요청이 같은 순간에 자료 목록을 묻는다 — 처음 수집한 직후 자료를 함께 훑다가
'UNIQUE constraint failed: materials.id' 로 강의자료가 비었다 (2026-12-27)."""
import threading

from textbook import catalog, store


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


def test_first_scan_runs_once(db):
    done = []

    def ask():
        with store.connect() as con:
            done.append(catalog.ensure_scan(con)["skipped"])
    assert together(ask) == []
    assert sorted(done) == [False, True, True, True, True, True]        # 한 요청만 훑고 나머지는 그 결과를 쓴다
    assert db.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 4


def test_forced_scan_waits_its_turn(db):
    """'다시 훑기'가 겹쳐도 차례로 훑는다."""
    catalog.ensure_scan(db)
    db.commit()

    def ask():
        with store.connect() as con:
            catalog.ensure_scan(con, force=True)
    assert together(ask, 4) == []
    assert db.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 4
