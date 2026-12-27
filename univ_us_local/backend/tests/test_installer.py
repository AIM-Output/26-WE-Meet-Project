"""설치 프로그램(desktop/src-tauri)이 앱 코드와 어긋나지 않는지 — 설치 파일을 만들지 않고 글자만 맞춰 본다."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402

TAURI = C.PROJECT_ROOT / "desktop" / "src-tauri"
SIDECAR = C.PROJECT_ROOT / "desktop" / "sidecar"


def _task_name(folder: Path, package: str) -> str:
    return re.search(r'^TASK_NAME = "([^"]+)"', (folder / package / "config.py").read_text(encoding="utf-8"), re.M).group(1)


def test_uninstall_removes_every_scheduled_task():
    """앱을 지우면 예약 실행도 지운다 — 작업 이름을 바꾸고 여기를 안 고치면 없어진 앱을 몇 시간마다 계속 부른다."""
    conf = json.loads((TAURI / "tauri.conf.json").read_text(encoding="utf-8"))
    raw = (TAURI / conf["bundle"]["windows"]["nsis"]["installerHooks"]).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "BOM 이 없으면 NSIS 가 한글을 시스템 코드 페이지로 읽는다"
    removed = set(re.findall(r'/Delete /F /TN "([^"]+)"', raw.decode("utf-8-sig")))
    assert removed == {_task_name(C.F1_AGENT_DIR, "bachelor"), _task_name(C.F6_AGENT_DIR, "eclass")}


def test_licenses_are_collected_from_what_is_shipped(monkeypatch):
    """공개 소프트웨어의 저작권 고지 — 묶이는 것은 모두 라이선스 글까지, 개발용은 빼고, 같은 글은 한 번만."""
    monkeypatch.syspath_prepend(str(SIDECAR))
    import notices

    items = {i.name.lower(): i for i in notices.server()}
    both = {"fastapi", "starlette", "uvicorn", "playwright", "lxml", "pypdf", "certifi", "requests", "beautifulsoup4", "olefile", "pyinstaller"}   # 두 OS 에 다 묶이는 것
    assert both | {"python"} <= set(items)
    assert not {"pytest", "httpx", "pip"} & set(items)
    assert [n for n in both if not items[n].texts or items[n].license == "(글 참고)"] == []
    text = notices.render([("로컬 서버", [notices.Item("가", "1.0", "MIT", "https://a", ["같은  글"]), notices.Item("나", "2.0", "MIT", "", ["같은 글"])]), ("앱 껍데기", [])])
    assert "- 가 1.0 — MIT — https://a\n- 나 2.0 — MIT\n" in text and text.count("같은  글") == 1 and "가, 나" in text
    assert "앱 껍데기 (" not in text


def test_version_is_packed_where_the_app_reads_it():
    """새 버전 안내(app/updates.py)가 견주는 지금 버전 — 설치본에 빠지면 아무 말 없이 안내만 사라진다. 묶은 뒤에는 --self-check 가 다시 본다."""
    spec = (SIDECAR / "univus-backend.spec").read_text(encoding="utf-8")
    assert '"desktop" / "src-tauri" / "tauri.conf.json"), "univus/desktop/src-tauri")' in spec


def test_licenses_are_made_before_packing():
    """설명서의 '오픈소스 고지'가 여는 파일 — 화면을 만든 뒤, 묶기 전에 만들어야 설치본에 들어간다."""
    build = (SIDECAR / "build.py").read_text(encoding="utf-8")
    assert build.index("build_frontend()) != 0") < build.index('"notices.py"') < build.index('"PyInstaller"')
    home = (C.ROOT / "frontend" / "src" / "components" / "guide" / "GuideHome.tsx").read_text(encoding="utf-8")
    assert 'href="/licenses.txt"' in home and '"licenses.txt"' in (SIDECAR / "notices.py").read_text(encoding="utf-8")
