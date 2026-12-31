"""'내 정보 전부 지우기' (DELETE /api/profile) — 졸업요건에 가져온 이수 과목·성적까지 지워지는지 앱의 배선 그대로 본다 (2026-12-31).
예전에는 프로필만 지워서, 지웠다고 알린 뒤에도 졸업요건 화면에 성적이 그대로 나왔다."""
import importlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402
from app import main  # noqa: E402


@pytest.fixture
def stores(tmp_path, monkeypatch):
    """프로필·졸업요건의 DB 를 임시 폴더로. 다른 기능에 '프로필이 바뀌었다'고 알리는 일은 뺀다 — 실제 자료 폴더를 열지 않게."""
    out = {}
    for name, folder in (("student", C.C2_AGENT_DIR), ("graduation", C.F2_AGENT_DIR)):
        store = out[name] = importlib.import_module(f"{name}.store")
        monkeypatch.setattr(store.C, "DB_PATH", tmp_path / name / "test.db")
        monkeypatch.setattr(store.C, "STATE_DIR", tmp_path / name)         # 마지막 가져오기 결과도 여기 것만 지운다
    for feature in (main.academic, main.graduation, main.attendance, main.scholarship, main.activity):
        monkeypatch.setattr(feature, "touch", lambda: None)
    return out


def test_grades_are_deleted_with_the_profile(stores):
    from graduation import service as grades
    from student import service as profile
    with stores["student"].connect() as con:
        profile.patch(con, {"grade": 3})
    with stores["graduation"].connect() as con:
        grades.apply_import(con, [{"year": 2024, "semester": "1", "name": "예시과목", "credits": 3, "grade": "C+", "code": "ZZ1001"}])
        grades.add_manual(con, {"name": "직접 넣은 과목", "credits": 2}, set())
    client = TestClient(main.app, base_url=f"http://127.0.0.1:{C.PORT}")
    assert client.delete("/api/profile").status_code == 204
    with stores["graduation"].connect() as con:
        assert grades.load_courses(con) == [] and grades.get_meta(con, "imported_at") is None
    with stores["student"].connect() as con:
        assert not profile.get(con)["exists"]
