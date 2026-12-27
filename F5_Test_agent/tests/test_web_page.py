"""공부 캘린더 화면(web/study_calendar.html) — 앱의 다른 화면과 같은 모습인지 (2026-12-27).
이 화면은 앱 빌드에 들어가지 않는 한 장짜리 파일이라, 앱의 색이나 그림을 고칠 때 따로 남기 쉽다."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web" / "study_calendar.html").read_text(encoding="utf-8")
FRONT = ROOT.parent / "univ_us_local" / "frontend" / "src"
GLOBALS = FRONT / "app" / "globals.css"
GUIDE = FRONT / "lib" / "guide" / "topics"


def _tokens(css: str) -> dict[str, str]:
    """`:root { --이름: 값; }` 의 이름과 값. 띄어쓰기·대소문자 차이는 같은 것으로 본다."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    root = re.search(r":root\s*\{(.*?)\}", css, re.S)[1]
    return {k: re.sub(r"\s+", "", v).lower() for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", root)}


def test_colours_are_the_apps():
    if not GLOBALS.exists():
        pytest.skip("앱 화면 폴더가 없다")
    app, page = _tokens(GLOBALS.read_text(encoding="utf-8")), _tokens(PAGE)
    shared = page.keys() & app.keys()
    assert len(shared) > 30                                     # 이름이 바뀌어 견줄 것이 없어지면 알아채게
    assert {k: page[k] for k in shared} == {k: app[k] for k in shared}


def test_every_picture_is_there():
    have = re.findall(r'<symbol id="([\w-]+)"', PAGE)
    assert len(have) == len(set(have))
    used = set(re.findall(r'<use href="#([\w-]+)"', PAGE))
    exam = re.findall(r'"(\w+)"', re.search(r"const EXAM = \{(.*?)\};", PAGE)[1])[::2] + ["etc"]
    used |= set(exam) | {f"{k}-s" for k in exam} | {f"{k}-s" for k in ("study", "review", "gap", "warn", "ok")}
    assert used == set(have)                                    # 없는 그림도, 안 쓰는 그림도 없다


def test_help_opens_a_place_in_the_guide():
    """머리줄의 물음표가 가리키는 주제와 자리가 사용 설명서에 있다 — 설명서 쪽 이름만 바뀌면 여기서 알아챈다."""
    if not GUIDE.exists():
        pytest.skip("앱 화면 폴더가 없다")
    topic, at = re.search(r'class="[^"]*\bhelp\b[^"]*" href="/guide\?topic=(\w+)&amp;at=(\w+)"', PAGE).groups()
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(GUIDE.glob("*.ts")))
    body = re.search(rf'\n  key: "{topic}",(.*?)\n\}};', text.replace("\r\n", "\n"), re.S)[1]
    assert f'id: "{at}"' in body


def test_nothing_from_outside_and_no_emoji():
    assert not re.findall(r'(?:src|href)="(?:https?:)?//|url\("?https?:|@import', PAGE)
    assert not re.findall("[\U0001F000-\U0001FAFF\u2600-\u27BF]", PAGE)
