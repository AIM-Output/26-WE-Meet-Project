"""앱 글꼴의 고정 주소(/fonts/pretendard.woff2) — 앱 빌드에 들어가지 않는 화면(F5 공부 캘린더)이 같은 글꼴을 쓴다 (2026-12-27).
화면 파일의 종류(Content-Type)도 여기서 본다."""
import mimetypes
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException  # noqa: E402

from app import main  # noqa: E402

BUILT = ("out", "_next", "static", "media", "PretendardVariable.0abc.woff2")          # 빌드하면 이름에 해시가 붙는다
PACKAGE = ("node_modules", "pretendard", "dist", "web", "variable", "woff2", "PretendardVariable.woff2")


def _put(root: Path, parts: tuple[str, ...]) -> Path:
    f = root.joinpath(*parts)
    f.parent.mkdir(parents=True)
    f.write_bytes(b"wOF2")
    return f


def test_built_font_first_then_package(tmp_path, monkeypatch):
    monkeypatch.setattr(main.C, "FRONTEND_OUT", tmp_path / "out")
    with pytest.raises(HTTPException) as e:                    # 빌드도 꾸러미도 없으면 404 — 화면은 시스템 글꼴로 보인다
        main.app_font()
    assert e.value.status_code == 404
    package = _put(tmp_path, PACKAGE)
    assert Path(main.app_font().path) == package
    built = _put(tmp_path, BUILT)
    font = main.app_font()
    assert Path(font.path) == built and font.media_type == "font/woff2"


def test_screen_files_keep_their_type_whatever_the_pc_says():
    """다른 프로그램이 레지스트리의 파일 종류를 바꿔 둔 PC — 그대로 쓰면 창이 모양 없이 뜬다."""
    for ext in (".css", ".js", ".txt", ".svg"):
        mimetypes.add_type("application/x-broken", ext)
    main._screen_types()
    assert {e: mimetypes.guess_type("x" + e)[0] for e in (".css", ".js", ".txt", ".svg", ".woff2")} == {
        ".css": "text/css", ".js": "text/javascript", ".txt": "text/plain", ".svg": "image/svg+xml", ".woff2": "font/woff2"}
