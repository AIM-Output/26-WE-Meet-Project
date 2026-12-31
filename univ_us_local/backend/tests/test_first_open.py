"""앱을 처음 켤 때 — 첫 화면의 여러 요청이 같은 순간에 같은 기능 DB 를 처음 연다 (2026-12-26).

기능 저장소(store.connect)는 처음 열 때 표를 만들고, 나중에 더한 칸을 붙이고, WAL 로 바꾼다. 이 일을 두 요청이 함께 하면
  - 새로 깐 앱(파일이 없음)          'database is locked' — WAL 로 바꾸는 순간에는 SQLite 가 기다리지 않는다(busy_timeout 이 듣지 않음)
  - 새 판으로 올린 앱(옛 모양의 파일)  'duplicate column name' — 둘 다 칸이 없다고 보고 둘 다 붙인다
앞의 것은 실제로 났다 — 새로 깐 앱을 처음 켜면 열두 번에 세 번 '먼저 할 것'이 500 으로 비었다. 새 기능 저장소를 만들면 STORES 에 더한다."""
import importlib
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402

STORES = {"student": C.C2_AGENT_DIR, "bachelor": C.F1_AGENT_DIR, "graduation": C.F2_AGENT_DIR, "attendance": C.F3_AGENT_DIR,
          "textbook": C.F4_AGENT_DIR, "exams": C.F5_AGENT_DIR, "eclass": C.F6_AGENT_DIR, "placement": C.F8_AGENT_DIR,
          "chat": C.F9_AGENT_DIR, "scholarship": C.F11_AGENT_DIR, "activity": C.F12_AGENT_DIR, "briefing": C.C4_AGENT_DIR}
ROUNDS = 6                                        # 고치기 전에는 한 번에 절반 넘게 깨졌다 — 여섯 번이면 거의 놓치지 않는다


@pytest.fixture
def opener(tmp_path, monkeypatch):
    """opener(기능, 번호) → 임시 폴더의 새 DB 를 보는 그 기능의 store. 실제 자료 폴더는 쓰지 않는다."""
    def make(name: str, n: int):
        for folder in STORES.values():            # F12 는 F11 의 패키지를 함께 쓴다
            if str(folder) not in sys.path:
                sys.path.append(str(folder))
        store = importlib.import_module(f"{name}.store")
        home = tmp_path / f"{name}-{n}"
        home.mkdir()
        monkeypatch.setattr(store.C, "DATA_DIR", home)
        monkeypatch.setattr(store.C, "DB_PATH", home / "test.db")
        if hasattr(store.C, "ensure_dirs"):
            monkeypatch.setattr(store.C, "ensure_dirs", lambda: None)
        return store
    return make


def open_together(store, n: int = 6) -> list[str]:
    """스레드 n 개가 같은 순간에 연다. 난 오류들."""
    gate, errors = threading.Barrier(n), []

    def one():
        gate.wait()
        try:
            with store.connect() as con:
                con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except Exception as e:                    # noqa: BLE001 — 스레드 안의 오류를 모아 밖에서 본다
            errors.append(f"{type(e).__name__}: {e}")
    threads = [threading.Thread(target=one) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def added_columns(name: str, store) -> list[tuple[str, str]]:
    """나중에 더한 칸 (표, 칸) — store 가 ALTER TABLE 로 붙이는 것."""
    if name in ("textbook", "placement"):
        return [({"textbook": "materials", "placement": "blocks"}[name], c[0]) for c in store._ADDED_COLUMNS]
    if name == "exams":
        return [(table, col) for table, col, _ in store._ADDED_COLUMNS]
    return {"bachelor": [("sources", "user_config"), ("sources", "runtime")], "graduation": [("overrides", "keep")],
            "attendance": [("courses", "early_end"), ("marks", "filled_by")],
            "scholarship": [("notices", "reader_ver"), ("sources", "fail_count"), ("sources", "failed_since"), ("user_state", "moved_from")],
            "activity": [("notices", "reader_ver"), ("sources", "fail_count"), ("sources", "failed_since"), ("user_state", "moved_from")]}[name]


@pytest.mark.parametrize("name", STORES)
def test_new_install(opener, name):
    """파일이 없을 때 — 여섯 요청이 모두 열린다."""
    for n in range(ROUNDS):
        assert open_together(opener(name, n)) == []


@pytest.mark.parametrize("name", ["bachelor", "graduation", "attendance", "textbook", "exams", "placement", "scholarship", "activity"])
def test_after_an_update_that_adds_columns(opener, name):
    """나중에 더한 칸이 없는 옛 파일일 때 — 칸은 한 번만 붙고 여섯 요청이 모두 열린다."""
    for n in range(ROUNDS // 2):                   # 이쪽은 열 번에 여덟아홉 번 깨졌다
        store = opener(name, n)
        with store.connect():
            pass
        added = added_columns(name, store)
        con = sqlite3.connect(store.C.DB_PATH)
        for table, col in added:
            con.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
        if name == "attendance":                  # F3 은 칸이 아니라 판 번호를 보고 옮긴다
            con.execute("DELETE FROM meta WHERE key = 'schema'")
        con.commit()
        con.close()
        getattr(store, "_initialized", set()).clear()                          # 앱을 새 판으로 다시 띄운 것처럼
        assert open_together(store) == []
        with store.connect() as con:
            for table, col in added:
                assert col in {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
