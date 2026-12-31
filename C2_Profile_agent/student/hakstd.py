"""학사정보시스템에서 가져오기 (C2-R04) — 학년·학적·소속·평점·이수학점.

**C3_Login_agent 의 .venv 로 실행한다** (playwright·bs4 와 SSO 로그인 세션이 거기 있다):
    ..\\C3_Login_agent\\.venv\\Scripts\\python -m student.hakstd --out state\\import.json [--interactive]
대시보드의 '학사정보시스템에서 가져오기' 버튼은 jobs.py 가 이렇게 띄우고, 결과 파일을 읽어 프로필에 '자동'으로 넣는다.

로그인: 저장된 세션(C3_Login_agent/state/storage_state.json) → 안 되면 C3_Login_agent 의 reauthenticate(쿠키 복구 →
저장된 자격증명으로 무인 로그인) → 그래도 안 되고 --interactive 면 창을 띄워 직접 로그인. 비밀번호는 C3_Login_agent 코드만 다룬다.

읽는 곳 (F11_Scholarship_agent/references/site-structure.md §4, 2026-09-13 실측)
    /Home/DashBoard   div.infotext  "이름 | 학번 | N 학년 | 재학 | 성별 | 주전공 : <단과대> / <학부>"   #Score "3.xx / 4.5"
    /web/Sung/Sung010 [조회] → table#…gvData (년도·학기·성적·학점·교과목상태) → 취득학점·이수 학기·직전 학기 학점
이름·학번 칸은 **읽지 않는다** — 정규식으로 학년·학적·주전공만 꺼낸다 (C2-D5).
종료 코드: 0 성공 · 1 읽은 항목 없음(형식 변경 의심) · 2 로그인 필요 · 3 학교 사이트에 연결하지 못함(인터넷 끊김)
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlparse

from . import config as C

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(C.C3_BROWSERS))

# 취득학점은 졸업요건(F2 calc)과 같은 규칙으로 센다 — 다르면 프로필과 졸업요건 화면의 학점이 어긋난다 (2026-12-31)
FAIL_GRADES = {"F", "NP", "U", "FA", "N"}                    # 들었지만 취득하지 못한 것 — 재수강이면 원래 학점도 무효
NOT_TAKEN = {"", "W", "I", "IP", "-", "미입력", "보류"}        # 철회했거나 아직 성적이 없는 것 — 들은 것으로 치지 않는다
DROP_WORDS = ("포기", "취소", "철회", "삭제")


class LoginRequired(RuntimeError):
    pass


def _soup(html: str):
    from bs4 import BeautifulSoup
    return BeautifulSoup(html, "html.parser")


def parse_dashboard(html: str) -> dict:
    soup = _soup(html)
    out: dict = {}
    info = soup.select_one("div.infotext")
    if info is not None:
        txt = info.get_text(" | ", strip=True)
        m = re.search(r"(\d)\s*학년", txt)
        if m:
            out["grade"] = int(m.group(1))
        m = re.search(r"\|\s*(재학|휴학|졸업유예|졸업|수료|제적)\s*\|", txt)
        if m:
            out["enrollment_status"] = m.group(1)
        m = re.search(r"주전공\s*[:：]\s*([^/|]+?)\s*/\s*([^|]+)", txt)
        if m:
            out["college"] = m.group(1).strip()
            out["department"] = m.group(2).strip()
    score = soup.select_one("#Score")
    if score is not None:
        m = re.search(r"(\d\.\d{1,2})\s*\|?\s*/\s*(4\.5|4\.3|4\.0)", score.get_text(" ", strip=True))
        if m:
            out["gpa"] = {"value": float(m.group(1)), "scale": float(m.group(2)), "basis": "전체"}
    return out


def _term_no(term: str) -> int:
    """한 해 안의 순서 — 1학기 · 하계 계절 · 2학기 · 동계 계절"""
    return 2 if re.search("하계|여름", term) else 4 if re.search("동계|겨울", term) else 3 if "2" in term else 1


def _norm(s: str) -> str:
    return re.sub(r"[\s·ㆍ\-_()\[\]]", "", s).upper()


def parse_grades(html: str) -> dict:
    """기이수성적 표 → 취득학점 · 이수 학기 · 직전 학기 학점. 재수강은 마지막 수강분만 센다 — 같은 과목은 학수번호(없으면 과목명+학점)로,
    학수번호가 바뀐 재수강은 '재이수' 칸에 적힌 예전 과목으로 알아본다."""
    table = _soup(html).select_one("table[id$=gvData]")
    if table is None:
        return {}
    heads = [th.get_text(" ", strip=True) for th in table.select("th")]
    idx = {h: i for i, h in enumerate(heads)}
    if not all(k in idx for k in ("년도", "학기", "성적", "학점")):
        return {}
    again = next((h for h in heads if h.startswith(("재이수", "재수강"))), "")
    per_term: dict[tuple[str, str], float] = defaultdict(float)
    last: dict = {}                                 # 과목 → (들은 때, 취득 학점, 학수번호, 과목명, '재이수' 칸에 적힌 것)
    for n, tr in enumerate(table.select("tr")):
        tds = [td.get_text(" ", strip=True) for td in tr.select("td")]
        if len(tds) < len(heads):
            continue
        year, term, grade, credit, status, name, code, retake = (tds[idx[h]].strip() if h in idx else "" for h in (
            "년도", "학기", "성적", "학점", "교과목상태", "교과목명", "교과목번호", again))
        # '학기 평점' 합계 행 (이 행 때문에 학점이 2배로 잡힌 적이 있다). 년도 칸이 빈 줄은 편입·학점인정일 수 있다 — 과목명이 있으면 센다
        if re.search(r"평점|합계|소계|누계", year + term) or not (name or re.fullmatch(r"\d{4}", year)):
            continue
        grade = grade.upper()
        if not re.fullmatch(r"\d+(\.\d+)?", credit) or grade in NOT_TAKEN or any(w in status for w in DROP_WORDS):
            continue
        got = 0.0 if grade in FAIL_GRADES else float(credit)
        if got and re.fullmatch(r"\d{4}", year):
            per_term[(year, term)] += got
        code, name = _norm(code), _norm(name)
        row = ((year, _term_no(term)), got, code, name, {_norm(x) for x in re.split(r"[/|,·]", retake)} - {""})
        key = code or ((name, float(credit)) if name else n)
        last[key] = max(last.get(key, row), row, key=lambda r: r[:2])
    if not per_term:
        return {}
    terms = sorted(per_term)
    regular = [t for t in terms if re.fullmatch(r"[12]\s*(?:학기)?", t[1])]     # 계절학기('하계 계절')는 이수 학기에 넣지 않는다
    total = sum(r[1] for r in last.values() if not any(o[0] > r[0] and o[4] & {r[2], r[3]} for o in last.values()))
    return {"earned_credits": total, "semesters_completed": len(regular) or len(terms),
            "last_semester_credits": per_term[regular[-1] if regular else terms[-1]]}


def offline(e: BaseException) -> str:
    """학교 사이트에 닿지 못해서 난 오류면 그 까닭, 아니면 '' (2026-12-31 — 인터넷이 끊겨도 '형식 변경 의심'이라고 했다)."""
    m = re.search(r"net::ERR_[A-Z_]+", str(e))
    if m:
        return m.group(0)
    return "시간 초과" if type(e).__name__ == "TimeoutError" and "goto" in str(e) else ""


# ── SSO ────────────────────────────────────────────────────

def _on_sso(url: str) -> bool:
    return any(h in url for h in C.SSO_HOSTS)


def _on_hakstd_login(url: str) -> bool:
    """학사정보시스템 자체 로그인 화면(/Main/Login.aspx, '내 학사행정 로그인' 버튼 하나) — 2026-09-28 실측.
    예전에는 곧장 SSO 로 보냈지만 지금은 이 화면에 먼저 머문다 → 여기에 있으면 아직 로그인 안 된 것."""
    return "hakstd.jnu.ac.kr" in url and "login.aspx" in url.lower()


def _settle(page, timeout_s: int = 25) -> bool:
    """SSO 리다이렉트가 끝나 학사정보시스템 안쪽(로그인 화면이 아닌 곳)에 도착하면 True."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        url = page.url
        if "hakstd.jnu.ac.kr" in url and not _on_sso(url) and not _on_hakstd_login(url):
            with contextlib.suppress(Exception):
                page.wait_for_load_state("networkidle", timeout=8_000)
            return True
        if _on_hakstd_login(url):
            return False
        with contextlib.suppress(Exception):
            if page.query_selector("#userPwd"):
                return False
        time.sleep(1)
    return False


def _enter(page, timeout_s: int = 30) -> bool:
    """대시보드로 가서 로그인 화면이면 '내 학사행정 로그인'을 눌러 SSO 세션으로 들어간다.
    SSO 세션이 끝나 SSO 로그인 폼이 뜨면 C3 의 sso_continue(저장된 자격증명)로 그 자리에서 넘긴다 — e클래스 세션만 살아 있으면
    C3 reauthenticate 가 '성공'이라 답해도 여기는 계속 로그인 화면이었다(2026-10-08 팀원 PC)."""
    page.goto(C.HAKSTD_DASHBOARD, wait_until="load", timeout=60_000)
    if _settle(page):
        return True
    if _on_hakstd_login(page.url):
        with contextlib.suppress(Exception):
            page.click("#btnLogin", timeout=10_000)
            page.wait_for_load_state("load", timeout=30_000)
        if _settle(page, timeout_s):
            return True
    lm = _c3_login()
    if lm is not None and hasattr(lm, "sso_continue") and _on_sso(page.url):
        try:
            passed = lm.sso_continue(page)
        except Exception:                                   # noqa: BLE001 — 여기서 실패해도 아래 재인증·로그인 창으로 이어진다
            passed = False
        if passed:
            print("  학교 로그인 화면이 나와 저장해 둔 아이디로 로그인합니다")
            if _on_hakstd_login(page.url):                   # SSO 가 학사정보시스템 로그인 화면으로 돌려보낸 경우
                with contextlib.suppress(Exception):
                    page.click("#btnLogin", timeout=10_000)
                    page.wait_for_load_state("load", timeout=30_000)
            if _settle(page, timeout_s):
                return True
    print(f"  학사정보시스템에 들어가지 못함 — 멈춘 곳: {_where(page.url)}")
    return False


def _where(url: str) -> str:
    """로그에 남길 위치 — 호스트와 경로만 (쿼리에는 세션 값이 들어 있을 수 있다)."""
    u = urlparse(url or "")
    return f"{u.netloc}{u.path}" or "(빈 화면)"


def _c3_login():
    if not (C.C3_AGENT_DIR / "login" / "__init__.py").exists():
        return None
    if str(C.C3_AGENT_DIR) not in sys.path:
        sys.path.insert(0, str(C.C3_AGENT_DIR))
    try:
        import login          # C3_Login_agent/login (포털 자동 로그인 — 그쪽 config 가 자기 폴더 기준 경로를 쓴다)
        return login
    except Exception:
        return None


def _find_hakstd_page(context):
    """로그인이 끝난 학사정보 탭. SSO 가 새 탭을 열었을 수도 있으므로 전체를 확인한다."""
    for page in reversed(context.pages):
        if not page.is_closed() and urlparse(page.url).hostname == urlparse(C.HAKSTD_BASE).hostname:
            if not _on_hakstd_login(page.url) and not _on_sso(page.url):
                return page
    return None


def _wait_hakstd_page(context, browser, timeout_s: float = 600):
    """본인의 로그인을 기다리면서 Playwright 의 주소 변경·새 탭 이벤트도 처리한다."""
    deadline = time.monotonic() + timeout_s
    while browser.is_connected():
        found = _find_hakstd_page(context)
        if found is not None:
            return found
        remaining = deadline - time.monotonic()
        pages = context.pages
        if remaining <= 0 or not pages:
            return None
        # time.sleep + page.url 만으로는 sync Playwright 의 이벤트 루프가 돌지 않아
        # 로그인 뒤에도 이전 URL 을 계속 보게 된다. 이 호출로 이벤트를 전달받는다.
        with contextlib.suppress(Exception):
            pages[-1].wait_for_timeout(min(250, remaining * 1000))
    return None


def _saved(path) -> dict | None:
    """저장해 둔 세션 내용. 없거나 깨졌으면 None — 경로째 넘기면 깨진 파일에서 오류가 나 다시 로그인하는 데까지 가지 못한다 (2026-12-31)."""
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) else None


@contextlib.contextmanager
def hakstd_page(interactive: bool = False):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        state = {"browser": None, "ctx": None, "page": None}

        def open_(storage: dict | None, headed: bool = False) -> bool:
            state["browser"] = p.chromium.launch(headless=not headed)
            kw = {"user_agent": C.USER_AGENT}
            if storage:
                kw["storage_state"] = storage
            state["ctx"] = state["browser"].new_context(**kw)
            state["page"] = state["ctx"].new_page()
            entered = _enter(state["page"])
            if not entered:
                # 원래 로그인 탭은 그대로이고 다른 탭에서 SSO 가 끝난 경우.
                found = _wait_hakstd_page(state["ctx"], state["browser"], timeout_s=0.5)
                if found is not None:
                    state["page"] = found
                    return True
            return entered

        def close() -> None:
            if state["browser"]:
                with contextlib.suppress(Exception):
                    state["browser"].close()
            state["browser"] = None

        ok = False
        for path in (C.HAKSTD_STATE, C.C3_STATE):
            if saved := _saved(path):
                if open_(saved):
                    ok = True
                    break
                close()
        if not ok:
            lm = _c3_login()
            if lm is not None and hasattr(lm, "reauthenticate"):
                print("  학교 로그인이 풀려 다시 로그인합니다")
                if lm.reauthenticate(p) and (saved := _saved(C.C3_STATE)):
                    ok = open_(saved)
                    if not ok:
                        close()
        if not ok and interactive:
            print("  로그인 창을 엽니다 — 직접 로그인하세요 (학사정보시스템 화면이 뜨면 자동으로 이어집니다)", flush=True)
            close()
            # C3 세션에서 시작한다 — 신뢰 기기 쿠키가 있으면 아이디·비밀번호만으로 끝난다(빈 창이면 휴대폰 인증부터 다시).
            # 끝났을 수 있는 SSO 세션 쿠키는 뺀 것(fresh_state)으로 — 남기면 SSO 가 로그인 화면으로 되돌려 보내는 고리가 된다
            lm = _c3_login()
            fresh = lm.fresh_state() if lm is not None and hasattr(lm, "fresh_state") else None
            ok = open_(fresh, headed=True)
            if not ok:
                found = _wait_hakstd_page(state["ctx"], state["browser"])
                if found is not None:
                    state["page"] = found
                    ok = True
            if ok:
                print("  학사정보시스템 로그인 완료 — 항목을 읽습니다", flush=True)
        if not ok:
            close()
            raise LoginRequired("학사정보시스템 로그인이 필요합니다 — '로그인 창 열기'로 가져오세요")
        C.STATE_DIR.mkdir(parents=True, exist_ok=True)
        try:
            yield state["page"]
        finally:
            with contextlib.suppress(Exception):
                state["ctx"].storage_state(path=str(C.HAKSTD_STATE))
            close()


def fetch(interactive: bool = False) -> dict:
    data: dict = {}
    with hakstd_page(interactive) as page:
        if not urlparse(page.url).path.lower().startswith("/home/dashboard"):     # 로그인 뒤 첫 화면이 대시보드가 아닐 수 있다
            page.goto(C.HAKSTD_DASHBOARD, wait_until="load", timeout=60_000)
            _settle(page, 20)
        data.update(parse_dashboard(page.content()))
        page.goto(C.HAKSTD_GRADES, wait_until="load", timeout=60_000)
        if _settle(page, 20):
            with contextlib.suppress(Exception):
                page.click("input[id$=ibtnSearch]", timeout=10_000)
                page.wait_for_load_state("networkidle", timeout=20_000)
            data.update(parse_grades(page.content()))
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(C.IMPORT_OUT))
    ap.add_argument("--interactive", action="store_true")
    a = ap.parse_args(argv)
    print(f"======== {datetime.now():%Y-%m-%d %H:%M:%S} 학사정보시스템 가져오기 ========")
    try:
        data = fetch(a.interactive)
    except LoginRequired as e:
        print(f"  {e}")
        return 2
    except Exception as e:                      # noqa: BLE001
        cause = offline(e)
        if not cause:
            raise
        print(f"  학사정보시스템에 연결하지 못함 — {cause}")
        return 3
    print(f"  읽은 항목: {', '.join(sorted(data)) or '없음'}")          # 값은 로그에 남기지 않는다
    if not data:
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"fetchedAt": datetime.now().isoformat(timespec="seconds"), "data": data}, f, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
