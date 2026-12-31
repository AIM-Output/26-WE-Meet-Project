"""첫 화면은 여러 요청이 같은 순간에 출결을 묻는다 — e클래스 과목을 함께 넣어도 하나씩이다 (2026-12-27)."""
import threading
import time
from datetime import timedelta

from attendance import service, store

from conftest import ECLASS, NOW, OS_MEETINGS  # noqa: E402


def with_timetable(con):
    service.sync_courses(con, "2026-2", ECLASS)
    service.save_timetable(con, {"courses": [{"courseId": "74245", "meetings": OS_MEETINGS}]}, semester="2026-2", now=NOW)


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


def beside(work):
    """다른 요청 하나가 끼어드는 자리 — 끝날 때까지 기다리되, 잠겨 있으면(고친 뒤) 0.3초만 보고 돌아온다."""
    t = threading.Thread(target=work)
    t.start()
    t.join(0.3)
    return t


def test_new_day_is_filled_once(db, monkeypatch):
    """2026-12-31 — /api/status 와 /summary 가 같은 순간에 날이 바뀐 것을 보면 둘 다 채웠다(기록도 두 줄)."""
    with_timetable(db)
    service.set_default_present(db, True, now=NOW)
    db.commit()
    runs, fill = [], service.fill_default_present

    def slow(con, now=None, *, trigger="launch"):
        time.sleep(0.2)
        runs.append(trigger)
        return fill(con, now, trigger=trigger)
    monkeypatch.setattr(service, "fill_default_present", slow)

    def ask():
        with store.connect() as con:
            service.fill_if_new_day(con, NOW + timedelta(days=2))
    assert together(ask, 3) == [] and runs == ["daily"]


def test_filling_does_not_overwrite_what_i_just_marked(db, monkeypatch):
    """2026-12-31 — 기본값 출석을 채우는 바로 그때 결석을 누르면 '출석(기본값)'으로 덮였다."""
    with_timetable(db)
    service.set_default_present(db, True, now=NOW)
    db.commit()
    later, sid, put, other = NOW + timedelta(days=2), "cl:74245:2026-10-21", service._put_mark, []

    def me():
        with store.connect() as con:
            service.patch_session(con, sid, {"attendance": "absent", "memo": "늦잠"}, now=later)

    def slow(con, view, s, **fields):
        if fields.get("filled_by") and not other:
            other.append(beside(me))
        return put(con, view, s, **fields)
    monkeypatch.setattr(service, "_put_mark", slow)
    with store.connect() as con:
        service.fill_if_new_day(con, later)
    other[0].join()
    assert tuple(db.execute("SELECT attendance, memo, filled_by FROM marks WHERE id = ?", (sid,)).fetchone()) == ("absent", "늦잠", None)


def test_memo_and_chip_at_the_same_moment(db, monkeypatch):
    """2026-12-31 — 메모 칸에 쓰다가 바로 칩을 누르면 두 저장이 겹친다. 나중 것이 앞의 칸을 비웠다."""
    with_timetable(db)
    db.commit()
    sid, stamp, other = "cl:74245:2026-10-19", service.now_iso, []

    def memo():
        with store.connect() as con:
            service.patch_session(con, sid, {"memo": "지하철 지연"}, now=NOW)

    def slow():                                   # 읽은 뒤 쓰기 직전
        if not other:
            other.append(None)
            other[0] = beside(memo)
        return stamp()
    monkeypatch.setattr(service, "now_iso", slow)
    with store.connect() as con:
        service.patch_session(con, sid, {"attendance": "late"}, now=NOW)
    other[0].join()
    assert tuple(db.execute("SELECT attendance, memo FROM marks WHERE id = ?", (sid,)).fetchone()) == ("late", "지하철 지연")


def test_courses_are_added_once(db):
    def ask():
        with store.connect() as con:
            service.overview(con, eclass=ECLASS, now=NOW)
    for _ in range(4):
        db.execute("DELETE FROM courses")
        db.commit()
        assert together(ask) == []
        assert db.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 2
