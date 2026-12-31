"""첫 화면은 여러 요청이 같은 순간에 과제·새 글을 묻는다 — 새 판으로 올린 뒤 처음 켤 때 과목 표를 함께 채우다
'UNIQUE constraint failed: courses.id' 로 과제·우선순위·새 글이 비었다 (2026-12-27)."""
import json
import os
import threading

from conftest import NOW, assign, write_data

from eclass import config as C
from eclass import feed, reconcile, semesters, service, store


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


def ask():
    with store.connect() as con:
        service.ensure_reconciled(con)


def test_first_requests_fill_the_ledger_once(db):
    """처음 수집한 직후 — 과제가 한 번씩만 들어가고 '새 과제' 기록도 하나씩이다."""
    write_data([assign(i, "2026-10-05 23:59", course=i % 2) for i in range(1, 9)])
    assert together(ask) == []
    assert db.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 8
    assert db.execute("SELECT COUNT(*) FROM changes WHERE kind = 'new'").fetchone()[0] == 8
    assert db.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 2


def test_upgrade_fills_the_courses_once(db):
    """과목 장부가 없던 예전 원장을 새 판으로 연 첫 화면."""
    write_data([assign(1, "2026-10-05 23:59"), assign(2, "2026-10-06 23:59", course=0)])
    for _ in range(4):
        reconcile.apply(db, now=NOW, force=True)
        db.execute("DELETE FROM courses")
        db.execute("DELETE FROM meta WHERE key = 'terms_version'")
        db.commit()
        assert together(ask) == []
        assert db.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 2
    assert store.get_meta(db, "terms_version") == semesters.VERSION


def test_posts_arrive_once(db):
    posts = {f"1000:{i}": {"url": f"https://sel.jnu.ac.kr/{i}", "path": f"data/a/게시판/공지/{i}.md", "title": f"글 {i}",
                           "date": "2026-09-28 10:00", "course": "운영체제", "course_id": "74245", "activity": "공지사항"}
             for i in range(30)}
    C.MANIFEST_FILE.write_text(json.dumps({"files": {}, "posts": posts}, ensure_ascii=False), encoding="utf-8")

    def read():
        with store.connect() as con:
            feed.sync(con)
    assert together(read) == []
    assert db.execute("SELECT COUNT(*) FROM feed").fetchone()[0] == 30


def test_screen_waits_for_the_running_sync(db, state):
    """수집기는 마감을 먼저 적고 파일을 계속 받는다 — 그 사이 화면이 먼저 반영하면 수집이 끝났을 때 '새 과제 N건'이 0건이 된다 (2026-12-31).
    처음 들여올 때는 기다리지 않는다 — 첫 수집은 오래 걸려, 파일을 다 받기 전에도 마감이 보여야 한다."""
    C.LOCK_FILE.write_text(json.dumps({"pid": os.getpid(), "started_at": "2026-09-28T12:00:00", "source": "button"}), encoding="utf-8")
    write_data([assign(1, "2026-10-05 23:59")], stamp="a")
    assert service.ensure_reconciled(db)["new"] == 1
    write_data([assign(1, "2026-10-05 23:59"), assign(2, "2026-10-06 23:59")], stamp="b")
    assert service.ensure_reconciled(db) is None
    C.LOCK_FILE.unlink()
    assert service.ensure_reconciled(db)["new"] == 1          # 수집이 끊겼으면 화면이 반영한다
