"""휴대폰(app/phone.py) — 기능마다 내놓은 알림을 모으는 일 · 흩어져 있는 같은 값 · 예약 수집 뒤의 보내기 (C5).
고른 종류의 자료는 test_phone_data.py 가 진짜 기능으로 본다."""
import json
import re
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import desktop  # noqa: E402
from app import config as C  # noqa: E402
from app import main, phone  # noqa: E402

P = phone.c5.service.C                            # C5 의 config
NOW = datetime(2026, 12, 30, 15, 0)
SINCE = dict.fromkeys(phone.c5.service.PICKS, NOW - timedelta(days=1))     # 전부 골라 둔 것


def feature(**functions):
    return types.SimpleNamespace(**functions)


def line(nid, at):
    return {"id": nid, "title": nid, "body": "", "at": at, "until": None}


@pytest.fixture
def features(monkeypatch):
    """기능 다섯의 흉내 — 넘겨받은 기간을 기록한다."""
    asked = {}

    def plan(kind, nid):
        def fn(*args):
            asked[kind] = args[-2:]
            return [line(nid, NOW + timedelta(hours=20))]
        return fn
    center = [{"id": "ec-post:1", "kind": "eclass", "title": "새 글", "body": "", "fire_at": "2026-12-30T14:00:00",
               "delivered_at": "2026-12-30T14:00:00", "read_at": None, "missed": 0}]
    monkeypatch.setattr(phone.academic, "f1", feature(planned_notices=plan("academic", "rem:1"), notices_since=lambda profile, start: center))
    monkeypatch.setattr(phone.eclass_data, "f6", feature(planned_notices=plan("deadline", "dl:1")))
    monkeypatch.setattr(phone.scholarship, "f11", feature(planned_notices=plan("scholarship", "sch:dl:1")))
    monkeypatch.setattr(phone.activity, "f12", feature(planned_notices=plan("opportunity", "opp:dl:1")))
    monkeypatch.setattr(phone.briefing, "c4", feature(preview=plan("briefing", "briefing:2026-12-31")))
    monkeypatch.setattr(phone.briefing, "_sources", object())
    monkeypatch.setattr(phone, "get_profile", lambda: None)
    monkeypatch.setattr(phone, "_data", lambda now: {})
    return asked


def test_collects_from_every_feature(features):
    items, keep, _ = phone._build(NOW, SINCE)
    assert {i["id"]: i["kind"] for i in items} == {
        "ec-post:1": "eclass", "rem:1": "academic", "dl:1": "deadline", "sch:dl:1": "scholarship", "opp:dl:1": "opportunity",
        "briefing:2026-12-31": "briefing"}
    assert keep == [] and all(i["ring"] for i in items)
    assert features["deadline"] == (NOW - P.GRACE, NOW + P.AHEAD) and features["briefing"] == (NOW - P.GRACE, NOW + P.BRIEFING_AHEAD)


def test_features_that_are_not_picked_are_not_even_read(features):
    items, _, _ = phone._build(NOW, {"schedule": SINCE["schedule"]})
    assert [i["id"] for i in items] == ["rem:1"] and set(features) == {"academic"}


def test_one_broken_feature_keeps_what_the_server_has(features, monkeypatch, capsys):
    def broken(*args):
        raise RuntimeError("DB 가 잠겼다")
    monkeypatch.setattr(phone.eclass_data, "f6", feature(planned_notices=broken))
    monkeypatch.setattr(phone.scholarship, "f11", None)             # 붙지 않은 기능은 못 읽은 것이 아니라 없는 것이다
    monkeypatch.setattr(phone, "_data", lambda now: {"exams": broken, "schedule": lambda: {"events": []}})
    items, keep, data = phone._build(NOW, SINCE)
    assert keep == ["deadline"] and len(items) == 4 and capsys.readouterr().err.count("DB 가 잠겼다") >= 2
    assert data == {"schedule": {"events": []}}


def test_real_features_answer(tmp_path, monkeypatch):
    """흉내가 아닌 진짜 기능 다섯 — 이름과 인자가 맞고, 자료가 없으면 빈 목록이다."""
    for folder, module in ((C.F1_AGENT_DIR, "bachelor"), (C.F6_AGENT_DIR, "eclass"), (C.F11_AGENT_DIR, "scholarship"),
                           (C.F12_AGENT_DIR, "activity"), (C.C4_AGENT_DIR, "briefing")):
        store = __import__(f"{module}.store", fromlist=["store"])
        home = tmp_path / module
        home.mkdir()
        monkeypatch.setattr(store.C, "DATA_DIR", home)
        monkeypatch.setattr(store.C, "DB_PATH", home / "test.db")
        if hasattr(store.C, "ensure_dirs"):
            monkeypatch.setattr(store.C, "ensure_dirs", lambda: None)
        assert Path(store.__file__).is_relative_to(folder)
    monkeypatch.setattr(phone, "get_profile", lambda: None)
    monkeypatch.setattr(phone.scholarship, "get_profile", lambda: None)
    monkeypatch.setattr(phone.activity, "get_profile", lambda: None)
    monkeypatch.setattr(phone.briefing, "_sources", phone.briefing._build_sources(lambda start, end: []))
    monkeypatch.setattr(phone, "_data", lambda now: {})
    assert phone._build(NOW, SINCE) == ([], [], {})


def test_values_kept_in_two_places_agree():
    """서버 주소와 울리는 시각 — 한쪽만 바꾸면 말없이 어긋난다."""
    server = (C.PROJECT_ROOT / "server" / "wrangler.jsonc").read_text(encoding="utf-8")
    config = (C.C5_AGENT_DIR / "phone" / "config.py").read_text(encoding="utf-8")
    public, = re.findall(r'"PUBLIC_URL":\s*"([^"]+)"', server)
    assert f'or "{public}")' in config
    limits = (C.PROJECT_ROOT / "server" / "src" / "routes" / "phones.ts").read_text(encoding="utf-8")
    assert f"const MAX_NOTICES = {P.MAX_ITEMS};" in limits
    assert f"export const KEEP_DAYS = {P.KEEP.days};" in (C.PROJECT_ROOT / "server" / "src" / "notices.ts").read_text(encoding="utf-8")
    from activity import config as f12
    from scholarship import config as f11
    assert f11.ALERT_TIME == f12.ALERT_TIME == f"{P.OPPORTUNITY_HOUR:02d}:00"


def test_every_notice_kind_belongs_to_a_pick():
    """알림의 종류를 새로 만들고 고를 수 있는 종류에 넣지 않으면 휴대폰에는 영영 가지 않는다."""
    types = (C.PROJECT_ROOT / "univ_us_local" / "frontend" / "src" / "lib" / "types.ts").read_text(encoding="utf-8")
    line, = re.findall(r"interface AppNotification \{\s*id: string;\s*kind: ([^;]+);", types)
    from phone.picks import PICK_OF           # type: ignore[import-not-found]
    assert set(re.findall(r'"(\w+)"', line)) == set(PICK_OF)


def test_status_says_how_many_phones_and_uploads_last():
    assert {"/api/phone", "/api/phone/picks", "/api/phone/code", "/api/phone/allow", "/api/phone/test",
            "/api/phone/{phone_id}"} <= main.app.openapi()["paths"].keys()
    source = Path(main.__file__).read_text(encoding="utf-8")
    body = source[source.index("def get_status()"):source.index('@app.post("/api/update/dismiss")')]
    assert re.findall(r'^        "(\w+)":', body, re.M)[-1] == "phone"      # 앞의 기능들이 배달한 알림까지 같이 올라가게


# ---------------------------------------------------------------- 앱을 켜지 않은 동안의 예약 수집

@pytest.fixture
def collector(tmp_path, monkeypatch):
    """run_module 이 부를 가짜 수집기 — 인자로 받은 종료 코드로 끝난다."""
    (tmp_path / "fake_collector.py").write_text("import sys\nsys.exit(int(sys.argv[-1]))\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    sent = []
    monkeypatch.setattr(phone, "after_collect", lambda: sent.append(True))
    return sent


def linked(monkeypatch, yes=True):
    monkeypatch.setattr(phone.c5.service, "linked", lambda: yes)


def test_scheduled_run_tells_the_phone(collector, monkeypatch):
    linked(monkeypatch)
    assert desktop.run_module("fake_collector", ["tick", "4"]) == 4       # 수집의 결과는 그대로
    assert collector == [True]


def test_other_runs_and_no_phone_send_nothing(collector, monkeypatch):
    linked(monkeypatch)
    assert desktop.run_module("fake_collector", ["sync", "0"]) == 0
    linked(monkeypatch, yes=False)
    assert desktop.run_module("fake_collector", ["tick", "0"]) == 0
    assert collector == []


def test_failing_to_send_does_not_fail_the_collection(collector, monkeypatch, capsys):
    linked(monkeypatch)

    def broken():
        raise RuntimeError("인터넷이 없다")
    monkeypatch.setattr(phone, "after_collect", broken)
    assert desktop.run_module("fake_collector", ["tick", "0"]) == 0
    assert "인터넷이 없다" in capsys.readouterr().err


def test_after_collect_delivers_first(monkeypatch):
    steps = []
    monkeypatch.setattr(phone.eclass_data, "deliver", lambda: steps.append("배달"))
    monkeypatch.setattr(phone.exams, "sync", lambda: steps.append("시험"))
    monkeypatch.setattr(phone.c5.service, "sync", lambda build: steps.append("올리기"))
    phone.after_collect()
    assert steps == ["배달", "시험", "올리기"]


def test_a_moved_exam_reaches_the_phone_once(tmp_path, monkeypatch):
    """새벽 수집이 연기 공지를 가져왔다 — 바뀐 시험일이 알림 센터에 들어간 뒤에 올라가고, 아침에 앱을 켜도 또 알리지 않는다.
    전에는 휴대폰에 올릴 시험 목록을 만들며 바뀐 날짜를 읽어 버려, 휴대폰에도 앱에도 알림이 없었다 (2026-12-31)."""
    from bachelor import store as f1store     # type: ignore[import-not-found]
    f5 = phone.exams.f5
    for store, name in ((f1store, "f1"), (f5.store, "f5")):
        monkeypatch.setattr(store.C, "DATA_DIR", tmp_path / name)
        monkeypatch.setattr(store.C, "DB_PATH", tmp_path / name / "test.db")
    monkeypatch.setattr(f5.C, "F1_DB", tmp_path / "없음.db")
    monkeypatch.setattr(f5.C, "ECLASS_ROOT", tmp_path)
    monkeypatch.setattr(f5.C, "ECLASS_MANIFEST", tmp_path / "manifest.json")
    monkeypatch.setattr(phone.exams.eclass_data, "load_all_courses", lambda: [])
    monkeypatch.setattr(phone.eclass_data, "deliver", lambda: 0)
    today = datetime.now()

    def board(*days):
        posts = {}
        for i, ahead in enumerate(days):
            when, title = today + timedelta(days=ahead), "중간고사 연기 안내" if i else "중간고사 안내"
            (tmp_path / f"{i}.md").write_text(f"# {title}\n\n## 본문\n\n일시: {when.month}월 {when.day}일 15:00\n", encoding="utf-8")
            posts[f"1:{i}"] = {"url": f"https://sel.jnu.ac.kr/{i}", "path": f"{i}.md", "title": title, "date": f"{today:%Y-%m-%d} 0{i}:00",
                               "course_id": "74245", "activity": "공지사항 게시판", "attachments": []}
        (tmp_path / "manifest.json").write_text(json.dumps({"files": {}, "posts": posts}, ensure_ascii=False), encoding="utf-8")

    def center():
        with f1store.connect() as con:
            return [r["title"] for r in con.execute("SELECT title FROM notifications WHERE kind = 'exam' ORDER BY id")]
    uploaded = []
    monkeypatch.setattr(phone.c5.service, "sync", lambda build: uploaded.append(center()))
    board(20)
    phone.after_collect()
    board(20, 27)
    phone.after_collect()
    assert len(uploaded) == 2 and uploaded[0] == [] and len(uploaded[1]) == 1 and "날짜가 바뀌었습니다" in uploaded[1][0]
    monkeypatch.setattr(f5.service.defaults, "ensure", lambda *a, **k: {})
    assert phone.exams.status()["available"] and center() == uploaded[1]
