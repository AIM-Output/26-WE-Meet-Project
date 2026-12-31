"""설치 프로그램(desktop/src-tauri)이 앱 코드와 어긋나지 않는지 — 설치 파일을 만들지 않고 글자만 맞춰 본다."""
import importlib.util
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


def _installer() -> tuple[dict, str]:
    """설치 설정(tauri.conf.json 의 bundle)과 설치 프로그램에 더한 동작(hooks.nsh, 주석 줄은 빼고)."""
    bundle = json.loads((TAURI / "tauri.conf.json").read_text(encoding="utf-8"))["bundle"]
    raw = (TAURI / bundle["windows"]["nsis"]["installerHooks"]).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "BOM 이 없으면 NSIS 가 한글을 시스템 코드 페이지로 읽는다"
    return bundle, re.sub(r"^\s*;.*\n", "", raw.decode("utf-8-sig").replace("\r\n", "\n"), flags=re.M)


def test_uninstall_removes_every_scheduled_task():
    """앱을 지우면 예약 실행도 지운다 — 작업 이름을 바꾸고 여기를 안 고치면 없어진 앱을 몇 시간마다 계속 부른다."""
    removed = set(re.findall(r'/Delete /F /TN "([^"]+)"', _installer()[1]))
    assert removed == {_task_name(C.F1_AGENT_DIR, "bachelor"), _task_name(C.F6_AGENT_DIR, "eclass")}


def test_install_empties_the_previous_program_folder():
    """덮어 깔기 전에 앞 버전의 프로그램 폴더를 비운다 — 새 버전에서 없앤 파일이 남으면 앱이 그것을 읽는다.
    폴더 · 실행 파일 이름이 묶는 쪽과 어긋나면 말없이 안 비우게 되고, 지우는 곳이 넓어지면 남의 파일까지 지운다."""
    bundle, hooks = _installer()
    spec = (SIDECAR / "univus-backend.spec").read_text(encoding="utf-8")
    (src, dest), = bundle["resources"].items()
    name, = set(re.findall(r'\bname="([^"]+)"', spec))
    assert src == f"../sidecar/dist/{name}/"
    folder = "$INSTDIR\\" + dest.rstrip("/")
    assert [line.strip() for line in re.findall(r"^\s*(?:Delete|RMDir)\b.*$", hooks, re.M)] == [f'Delete "{folder}\\{name}.exe"', f'RMDir /r "{folder}"']   # 지우는 것은 이 둘뿐
    assert "contents_directory" not in spec and 'f"univus/{a}"' in spec                    # 묶은 앱 안의 자리 = _internal\univus (우리 폴더인지 이것으로 알아본다)
    install = re.search(r"^!macro NSIS_HOOK_PREINSTALL\n(.*?)^!macroend", hooks, re.M | re.S).group(1)
    ours = f'${{If}} ${{FileExists}} "{folder}\\_internal\\univus\\*.*"\n  ${{OrIf}} ${{FileExists}} "{folder}\\{name}.exe"\n'
    app, clear, server = (install.index(s) for s in (                                      # 우리 폴더인지 보고 → 앱부터 끝내고 → 비우고 → 남은 서버를 끝낸다
        'CheckIfAppIsRunning "$INSTDIR\\${MAINBINARYNAME}.exe"', "!insertmacro UNIVUS_CLEAR_SIDECAR", f'CheckIfAppIsRunning "{folder}\\{name}.exe"'))
    assert install.strip().startswith(ours)
    assert app < clear < server < install.rindex("!insertmacro UNIVUS_CLEAR_SIDECAR")


def test_start_at_login_survives_an_update():
    """새 버전을 깔 때 기본값('설치하기 전에 제거하기')이면 앞 버전의 제거 프로그램이 '로그인할 때 실행' 등록까지 지운다 → 적어 두었다가 되돌린다.
    등록 이름은 제품 이름이다 — 어긋나면 말없이 아무 일도 안 한다."""
    hooks = _installer()[1]
    product = json.loads((TAURI / "tauri.conf.json").read_text(encoding="utf-8"))["productName"]
    main = (TAURI / "src" / "main.rs").read_text(encoding="utf-8")
    assert "tauri_plugin_autostart::init(" in main and ".app_name(" not in main           # 이름을 따로 주지 않는다 = 제품 이름으로 등록한다
    assert re.findall(r'(\w+RegStr) .*?"\$\{UNIVUS_RUN_KEY\}" "([^"]+)"', hooks) == [("ReadRegStr", product), ("ReadRegStr", product), ("WriteRegStr", product)]
    remember = re.search(r"^!define MUI_CUSTOMFUNCTION_GUIINIT (\w+)$", hooks, re.M).group(1)     # 제거 프로그램이 돌기 전 — 설치 창이 뜰 때
    assert re.search(rf"^Function {remember}\n\s*ReadRegStr", hooks, re.M)
    assert "WriteRegStr" in re.search(r"^!macro NSIS_HOOK_POSTINSTALL\n(.*?)^!macroend", hooks, re.M | re.S).group(1)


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


def test_screens_are_built_with_the_locked_packages(monkeypatch, tmp_path):
    """화면 꾸러미의 목록이 바뀌었는데 옛 판이 깔려 있으면 다시 깔고 나서 만든다 — 아니면 시험하지 않은 판이 설치 파일에 들어간다."""
    spec = importlib.util.spec_from_file_location("sidecar_build", SIDECAR / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    monkeypatch.setattr(build, "FRONTEND", tmp_path)
    monkeypatch.setattr(build.shutil, "which", lambda name: name)
    monkeypatch.setattr(build, "_run", lambda cmd, cwd: ran.append(" ".join(cmd)) or 0)
    next2, only_mac = {"node_modules/next": {"version": "2.0"}}, {"node_modules/only-on-mac": {"version": "1.0", "optional": True}}

    def installs(locked: dict, installed: dict | None) -> bool:
        ran.clear()
        (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {"": {"name": "frontend"}, **locked}}), encoding="utf-8")
        (tmp_path / "node_modules").mkdir(exist_ok=True)
        if installed is not None:                                           # npm 이 다 깔고 나서 적어 두는 목록
            (tmp_path / "node_modules" / ".package-lock.json").write_text(json.dumps({"packages": installed}), encoding="utf-8")
        assert build.build_frontend() == 0 and ran[-1] == "npm run build"
        return ran[:-1] == ["npm ci"]

    ran: list[str] = []
    assert installs(next2, None)                                            # 깔다 만 폴더
    assert not installs({**next2, **only_mac}, next2)                       # 다른 OS 용 꾸러미는 없어도 된다
    assert installs(next2, {"node_modules/next": {"version": "1.9"}})       # 옛 판
    assert installs({**next2, "node_modules/added": {"version": "1.0"}}, next2)


def test_licenses_are_made_before_packing():
    """설명서의 '오픈소스 고지'가 여는 파일 — 화면을 만든 뒤, 묶기 전에 만들어야 설치본에 들어간다."""
    build = (SIDECAR / "build.py").read_text(encoding="utf-8")
    assert build.index("build_frontend()) != 0") < build.index('"notices.py"') < build.index('"PyInstaller"')
    home = (C.ROOT / "frontend" / "src" / "components" / "guide" / "GuideHome.tsx").read_text(encoding="utf-8")
    assert 'href="/licenses.txt"' in home and '"licenses.txt"' in (SIDECAR / "notices.py").read_text(encoding="utf-8")
