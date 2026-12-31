"""기능 래퍼가 예외를 삼켜도 traceback 은 stderr(=backend.log)에 남고(같은 오류는 한 번), /api/status 의 sync 칸은 500 대신 error.
브리핑에 내놓는 값은 삼키지 않는다 — 브리핑이 못 읽은 것으로 적는다."""
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import activity, briefing, eclass_data, exams, placement, priority, scholarship  # noqa: E402


class _Broken:
    def sync_state(self):
        raise RuntimeError("상태 파일 깨짐")

    def deliver(self, push):
        raise RuntimeError("알림 표 잠김")


def test_swallowed_errors_are_logged_once_and_sync_state_survives(monkeypatch, capsys):
    monkeypatch.setattr(eclass_data, "f6", _Broken())
    st = eclass_data.sync_state()
    assert st["running"] is False and "상태 파일 깨짐" in st["error"]
    assert eclass_data.deliver() == 0 and eclass_data.deliver() == 0
    err = capsys.readouterr().err
    assert "RuntimeError: 상태 파일 깨짐" in err and "Traceback" in err
    assert err.count("RuntimeError: 알림 표 잠김") == 1         # 1분마다 불려도 같은 오류는 한 번만


def test_the_briefing_names_what_could_not_be_read(monkeypatch):
    """DB 하나를 못 읽으면 빈 값이 돌아와 '사흘 안에 마감이 없습니다'라고 했다 (2026-12-31)."""
    def broken(*args, **kwargs):
        raise RuntimeError("DB 가 잠겼다")
    for feature, name in ((exams.f5, "today_block"), (priority.f7, "brief"), (placement.f8, "today"), (scholarship.f11, "brief"),
                          (activity.f12, "brief")):
        monkeypatch.setattr(feature, name, broken)
    src = replace(briefing._build_sources(lambda start, end: []), classes=None, academic=None, alerts=None, term=None)
    now = datetime(2026, 10, 26, 8)
    ing, gaps = briefing.c4.service.gather(src, now)
    assert gaps == ["과제", "시험·발표", "학습 블록", "장학", "대외활동"]
    assert briefing.c4.service.compose.build(ing, now, None, gaps)["emptyText"] == "오늘 일정을 다 읽지 못했습니다"
    assert priority._study_minutes() == 0.0                    # 과제 순위 화면은 시험 DB 문제로 비지 않는다
