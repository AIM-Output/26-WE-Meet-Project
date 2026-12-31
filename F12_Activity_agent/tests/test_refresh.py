"""규칙 판이 바뀐 뒤 첫 목록 — 다시 뽑기(refresh)는 한 요청만 하고 짧게 나눠 저장한다 (2026-11-23).

예전에는 목록 요청이 공지 600건을 다시 뽑는 15초 동안 쓰기 잠금을 잡아, 같이 들어온 상태 확인이 'database is locked' 로 실패했다.
"""
import sqlite3
import threading
import time

import pytest
from conftest import TODAY, add_notice

from activity import api, config as C
from activity import service, store

OPEN = "신청기간 : 2026. 10. 1. ~ 2026. 10. 20.(화) 18:00\n신청방법 : 이메일 접수"


def _stale(n: int) -> None:
    with store.connect() as con:
        for i in range(n):
            add_notice(con, f"www:{100 + i}", f"[모집공고] 2026 테스트 프로그램 {i}기 참가자 모집", OPEN)
        con.execute("UPDATE notices SET extract_ver = 0")


def test_refresh_once_in_short_commits_while_others_wait(profile, monkeypatch):
    import scholarship.store as base_store
    _stale(30)
    calls: list[str] = []
    real = service._build

    def slow_build(row):                                    # 공지 하나 0.03초 — 30건이면 0.9초 동안 다시 뽑는다
        calls.append(row["id"])
        time.sleep(0.03)
        return real(row)

    monkeypatch.setattr(service, "_build", slow_build)
    monkeypatch.setattr(base_store, "REFRESH_COMMIT_SEC", 0.1)
    out: dict[str, object] = {}

    def run(name: str) -> None:
        try:
            with store.connect() as con:
                out[name] = len(service.evaluate(con, profile, TODAY))
        except Exception as e:                              # noqa: BLE001 — 실패도 결과로 본다
            out[name] = e

    a = threading.Thread(target=run, args=("list",))        # 목록 요청
    b = threading.Thread(target=run, args=("status",))      # 같이 들어온 상태 확인
    a.start()
    time.sleep(0.1)
    b.start()
    time.sleep(0.2)
    # 다시 뽑는 중에도 다른 쓰기(수집기·진행 상태 바꾸기)가 0.5초 안에 들어간다 — 예전에는 0.9초 내내 막혔다
    other = sqlite3.connect(C.DB_PATH, timeout=0.5)
    try:
        other.execute("INSERT INTO meta(key, value) VALUES ('probe', '1')")
        other.commit()
    finally:
        other.close()
    a.join(10)
    b.join(10)
    assert out == {"list": 30, "status": 30}
    assert len(calls) == 30                                 # 같은 공지를 두 요청이 두 번 뽑지 않는다
    with store.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM notices WHERE extract_ver < ?", (C.EXTRACT_VERSION,)).fetchone()[0] == 0
        assert service.refresh(con) == 0                    # 다 뽑은 뒤에는 할 일이 없다


def test_first_status_after_an_update_does_not_wait(profile, monkeypatch):
    """새 버전으로 바꾼 뒤 처음 켰을 때 — 첫 화면은 '다시 읽는 중'이라는 답을 바로 받고, 건수는 다 읽은 뒤에 나온다 (2026-12-31)."""
    _stale(20)
    real, pushed = service._build, []
    monkeypatch.setattr(service, "_build", lambda row: time.sleep(0.03) or real(row))
    monkeypatch.setattr(api, "_reread", store.Rereader(store.connect, service.stale, service.refresh))
    began = time.monotonic()
    first = api.status_summary(lambda: profile, lambda *a: pushed.append(a))
    assert time.monotonic() - began < 0.5 and first["rereading"] and "open" not in first and api.rereading()
    assert api.status_summary(lambda: profile)["rereading"] and pushed == []     # 읽는 동안 또 불러도 하나만 돈다 · 알림은 나중에
    api._reread._thread.join(10)
    after = api.status_summary(lambda: profile)
    assert "rereading" not in after and after["open"] >= 0 and not api.rereading()
    with store.connect() as con:
        assert not service.stale(con)


def test_failed_reread_is_not_repeated_every_minute(profile, monkeypatch, capsys):
    """다시 읽다 실패하면 그 까닭이 기록에 남고, 다음부터는 부른 쪽이 직접 읽다 오류를 보여 준다 — '정리 중'으로 멈춰 있지 않는다."""
    _stale(1)
    def broken(row):
        raise RuntimeError("읽지 못한 공지")
    monkeypatch.setattr(service, "_build", broken)
    monkeypatch.setattr(api, "_reread", store.Rereader(store.connect, service.stale, service.refresh))
    assert api.status_summary(lambda: profile)["rereading"]
    api._reread._thread.join(10)
    assert "읽지 못한 공지" in capsys.readouterr().err
    with pytest.raises(RuntimeError):
        api.status_summary(lambda: profile)


def test_refresh_skips_inside_a_write_and_rows_still_read(profile):
    """이미 쓰는 중(트랜잭션)인 연결에서는 한꺼번에 뽑지 않는다 — 그 요청은 공지마다 뽑아 보여 준다."""
    _stale(3)
    with store.connect() as con:
        store.put_state(con, "www:100", note="쓰는 중")
        assert con.in_transaction and service.refresh(con) == 0
        assert len(service.evaluate(con, profile, TODAY)) == 3
    with store.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM notices WHERE extract_ver < ?", (C.EXTRACT_VERSION,)).fetchone()[0] == 0
