"""화면에 나오는 글에는 기능 번호(F1 · C2 · F5-R11 · F6_Eclass_agent …)를 쓰지 않는다 (2026-12-27 사용자 요청).

번호는 코드와 문서의 분류일 뿐 사용자에게는 뜻이 없다. 서버가 보내는 안내 · 오류 · 알림 · 실행 기록은 화면에 그대로 나온다.
주석과 문서 문자열에는 써도 된다. 화면에 나오지 않는 글은 아래에 까닭과 함께 적어 둔다. 화면 코드(ts · tsx)는 frontend/tests/plain-words.test.mjs 가 본다."""
import ast
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config as C  # noqa: E402

ROOT = C.PROJECT_ROOT
CODE = re.compile(r"(?<![A-Za-z0-9_])(?:C0_|C[1-4](?![0-9A-Za-z])|F(?:1[0-7]|[1-9])(?![0-9A-Za-z]))")      # C0 는 성적이다
HANGUL = re.compile(r"[가-힣]")

# 화면에 나오지 않는 글
NOT_SHOWN = {
    "F7_Task_agent/tasks/sources.py": "명령줄에서 혼자 돌릴 때만 쓴다 — 앱에서는 main.py 가 다른 기능을 이어 준다",
    "F8_Plan_agent/placement/sources.py": "위와 같음",
    "C2_Profile_agent/student/master_audit.py": "학과 목록을 점검하는 명령줄 도구",
}
SKIP_DIRS = {"tests", "__pycache__", ".venv", "data", "state", "references"}
API_DOC_ARGS = {"tags"}                           # FastAPI 문서의 묶음 이름 — /docs 는 열어 두지 않는다


def sources() -> list[Path]:
    folders = sorted(p for p in ROOT.glob("[CF][0-9]*_agent") if p.is_dir()) + [ROOT / "univ_us_local" / "backend"]
    files = [f for d in folders for f in d.rglob("*.py")]
    return [f for f in files if not SKIP_DIRS & set(f.relative_to(ROOT).parts) and f.name != "__main__.py"     # __main__ = 명령줄 도움말
            and f.relative_to(ROOT).as_posix() not in NOT_SHOWN]


def shown_texts(path: Path) -> list[tuple[int, str]]:
    """코드 안의 글자 상수 (줄, 글) — 문서 문자열 · SQL · API 문서용 이름은 뺀다. f 문자열은 한 줄로 이어 본다."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skip.add(id(first.value))
        elif isinstance(node, ast.Call):
            skip.update(id(n) for k in node.keywords if k.arg in API_DOC_ARGS for n in ast.walk(k.value))
        elif isinstance(node, ast.JoinedStr):
            skip.update(id(v) for v in node.values)
    out = []
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        if isinstance(node, ast.JoinedStr):
            out.append((node.lineno, "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append((node.lineno, node.value))
    return [(line, text) for line, text in out if HANGUL.search(text) and "CREATE TABLE" not in text]


def test_server_messages_have_no_feature_codes():
    files = sources()
    assert len(files) > 100
    bad = [f"{f.relative_to(ROOT).as_posix()}:{line} {' '.join(text.split())[:90]}" for f in files for line, text in shown_texts(f) if CODE.search(text)]
    assert bad == []


# 개발할 때 쓰는 말도 화면에 내지 않는다 (2026-12-27 사용자 요청) — 화면 쪽 목록은 frontend/tests/plain-words.test.mjs
#   세션 만료 → 로그인이 풀림 · 재인증 → 다시 로그인 · 자격증명 → 아이디와 비밀번호 · 작업 스케줄러 → 예약 실행 · 룰셋 → 졸업요건 기준 · LLM → AI
DEV = re.compile(r"백엔드|프론트 ?엔드|프론트 빌드|사이드카|LLM|룰셋|스냅샷|매핑|JSON(?!\.)|엔드포인트|데이터베이스|스케줄러|launchd|환경변수|분석 서비스|로컬 서버|세션|쿠키|토큰|파싱|크롤|재인증|자격증명|디버그|config\.")
DEV_OK = {
    "C0_Platform_agent/osenv/creds.py": "개발 환경에 꾸러미가 빠졌을 때만 — 묶인 앱에는 들어 있다",
    "C3_Login_agent/login/auth.py": "backend.log 에만 남는 기록",
    "C3_Login_agent/login/creds.py": "명령줄에서 혼자 돌릴 때만",
    "F1_Bachelor_agent/bachelor/llm.py": "모델에 보내는 지시문",
    "F9_Chat_agent/chat/external_turn.py": "모델에 돌려주는 도구 결과",
    "F9_Chat_agent/chat/privacy.py": "개인정보로 보이는 글을 찾는 규칙",
    "univ_us_local/backend/desktop.py": "backend.log 와 명령줄 도움말",
}


def test_server_messages_have_no_developer_words():
    bad = [f"{f.relative_to(ROOT).as_posix()}:{line} {' '.join(text.split())[:90]}" for f in sources() if f.relative_to(ROOT).as_posix() not in DEV_OK
           for line, text in shown_texts(f) if DEV.search(text)]
    assert bad == []
    assert all((ROOT / name).is_file() for name in DEV_OK)       # 파일을 옮기면 여기도 고친다


# 파이썬 밖에서 사용자가 보는 글 — 주석을 걷어 내고 한글이 든 줄만 본다
OTHER = ["F5_Test_agent/web/study_calendar.html", "desktop/splash/index.html", "desktop/src-tauri/src/main.rs",
         "F1_Bachelor_agent/register-task.ps1", "F6_Eclass_agent/register-task.ps1", "server/public/index.html"]
LINE = r"(?:^|(?<=\s))%s[^\n]*"
COMMENTS = {".html": r"<!--.*?-->|/\*.*?\*/|" + LINE % "//", ".rs": r"/\*.*?\*/|" + LINE % "//", ".ps1": r"<#.*?#>|" + LINE % "#"}


@pytest.mark.parametrize("name", OTHER)
def test_other_pages_have_no_feature_codes(name):
    path = ROOT / name
    text = re.sub(COMMENTS[path.suffix], "", path.read_text(encoding="utf-8-sig"), flags=re.S)
    assert HANGUL.search(text)                    # 주석만 걷어 냈는지 — 글이 남아 있어야 한다
    assert [line.strip()[:120] for line in text.splitlines() if HANGUL.search(line) and CODE.search(line)] == []
    shown = [line.strip()[:120] for line in text.splitlines() if HANGUL.search(line) and DEV.search(line)]
    if name != "server/public/index.html":        # 배포 웹은 앱이 아니다 — 받는 사람에게 구조를 설명하는 글이 있다
        assert shown == []


def test_the_check_itself_catches_codes(tmp_path):
    f = tmp_path / "x.py"
    f.write_text('"""F1 설명"""\nname = "대외활동"\na = f"{name}(F12) 수집을 기다립니다"\nb = "분량 없이 세울 수 없습니다 (F5-R11)"\nc = "C0 이하 과목"\n', encoding="utf-8")
    assert [line for line, text in shown_texts(f) if CODE.search(text)] == [3, 4]


def test_load_failure_says_what_to_do_without_folder_names(capsys, tmp_path):
    """기능 폴더를 붙이지 못했을 때 화면에는 할 일만 — 어느 폴더인지는 backend.log(stderr) 에."""
    folder = tmp_path / "F1_Bachelor_agent"
    shown = [C.load_failed("학사일정", folder), C.load_failed("학사일정", folder, RuntimeError("모듈 깨짐"))]
    assert not any(CODE.search(s) or "RuntimeError" in s for s in shown)
    assert "F1_Bachelor_agent" in capsys.readouterr().err
