"""모든 화면을 실제로 열어 본다 — 배포 전 점검 (맥 자동 검사 .github/workflows/macos.yml 도 부른다).

    desktop/sidecar/.venv 의 python desktop/check_screens.py [--engine webkit|msedge] [--app <사이드카 실행 파일>]
                                                             [--data <폴더>] [--shots <그림 폴더>] [--size 1280x820] [주소 …]

앱 창은 맥에서는 사파리와 같은 엔진(WebKit), Windows 에서는 에지와 같은 엔진이다 — 한쪽에서 되는 화면이 다른 쪽에서 깨질 수 있어
둘 다 연다. webkit 은 처음 한 번 `python -m playwright install webkit` 이 필요하다(앱이 쓰는 Chromium 과는 따로다).

화면마다 스크립트 오류 · 콘솔 오류 · 4xx/5xx · 비어 있는 화면 · 가로로 넘친 폭을 보고, 하나라도 있으면 1 로 끝난다.
--app 을 주지 않으면 저장소 소스로 서버를 띄운다(화면은 frontend/out — 먼저 npm run build).
--data 를 주지 않으면 빈 임시 폴더로 연다 = 처음 설치한 사람이 보는 화면. 자동 수집은 모두 끈다(학교 사이트에 접속하지 않는다).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "univ_us_local" / "frontend" / "out"
EXTRA = ["/study-calendar", "/guide?topic=courses", "/?new=1"]          # 폴더로 나뉘지 않는 화면 — 공부 캘린더 · 설명서 주제 · 일정 추가 창
OFF = {k: "off" for k in ("F1_TASKS", "F6_TASKS", "F2_AUTOSYNC", "F11_AUTOSYNC", "F12_AUTOSYNC", "UNIVUS_UPDATE_CHECK")}
MEASURE = """() => {
  const d = document.documentElement, wide = [];
  if (d.scrollWidth > d.clientWidth + 1)
    for (const e of document.querySelectorAll('body *')) {
      const q = e.getBoundingClientRect();
      if (q.width > 0 && q.right > d.clientWidth + 1) wide.push(e.tagName + '.' + String(e.className).slice(0, 60));
    }
  return { over: d.scrollWidth - d.clientWidth, wide: wide.slice(0, 3), text: document.body.innerText.trim().length,
           title: document.querySelector('h1')?.innerText ?? '', stopped: !!document.querySelector('[data-error-screen]') };
}"""


def routes() -> list[str]:
    """빌드된 화면 전부 — out 아래 index.html 이 있는 폴더 (새 화면을 만들면 저절로 들어온다)."""
    pages = sorted("/" + p.parent.relative_to(OUT).as_posix().strip(".") for p in OUT.rglob("index.html"))
    return [r for r in pages if not r.startswith(("/404", "/_"))] + EXTRA


class Server:
    """점검하는 동안만 도는 앱 서버 — 표준입력을 닫으면 스스로 끝난다. 서버 기록은 이번 것만 보려고 log_file 에 따로 받는다."""

    def __init__(self, app: str | None, data: str, log_file: Path) -> None:
        # --app 은 절대 경로로 바꿔 넘긴다 — Windows 는 'desktop/sidecar/…/univus-backend.exe' 처럼 슬래시로 적은 상대 경로의
        # 실행 파일을 찾지 못한다 (WinError 2). 릴리스(release.yml)와 DEVELOPMENT.md 가 그렇게 부른다.
        cmd = [str(Path(app).resolve())] if app else [sys.executable, "-X", "utf8", str(REPO / "univ_us_local" / "backend" / "desktop.py")]
        self.log: list[str] = []
        self.log_file = log_file
        self.p = subprocess.Popen([*cmd, "--dev", "--data-root", data, "--log", str(log_file), "--no-browser-install", "--exit-with-stdin"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, **OFF})
        threading.Thread(target=self._drain, args=(self.p.stderr,), daemon=True).start()
        for line in self.p.stdout:
            if line.startswith(b"UNIVUS_READY "):
                self.launch = json.loads(line[13:])["launchUrl"]
                threading.Thread(target=self._drain, args=(self.p.stdout,), daemon=True).start()
                return
        raise SystemExit("서버가 뜨지 않았습니다\n" + "\n".join(self.lines()[-30:]))

    def _drain(self, stream) -> None:
        for line in stream:
            self.log.append(line.decode("utf-8", "replace").rstrip())

    def lines(self) -> list[str]:
        wrote = self.log_file.read_text(encoding="utf-8", errors="replace").splitlines() if self.log_file.exists() else []
        return self.log + wrote

    def close(self) -> None:
        try:
            self.p.stdin.close()
            self.p.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()


def cancelled(message: str, base: str) -> bool:
    """다음 화면으로 넘어가며 취소된 요청 — WebKit 은 이것을 '접근 제한' 오류로 적는다. 우리 서버 주소라면 진짜 접근 제한일 수 없다."""
    return message.endswith("due to access control checks.") and base.split("//")[1] in message


def hung_up(log: list[str], at: int) -> bool:
    """서버 기록 at 줄의 Traceback 이 '받는 쪽이 연결을 끊었다' 는 기록인가 — 서버가 잘못한 것이 아니다.
    화면을 닫을 때 받던 응답이 끊기면 Windows 의 asyncio 가 남긴다
    (Exception in callback _ProactorBasePipeTransport._call_connection_lost … ConnectionResetError: [WinError 10054])."""
    lost = any("_call_connection_lost" in line for line in log[max(0, at - 2):at])
    said = next((line for line in log[at + 1:at + 40] if line[:1] not in ("", " ", "\t")), "")
    return lost and said.startswith(("ConnectionResetError", "ConnectionAbortedError"))


def watch(page, base: str) -> list[str]:
    """이 창에서 나는 스크립트 오류 · 콘솔 오류 · 4xx/5xx 가 쌓이는 목록."""
    bad: list[str] = []
    page.on("pageerror", lambda e: None if cancelled(str(e), base) else bad.append(f"스크립트 오류: {str(e)[:300]}"))
    page.on("console", lambda m: bad.append(f"콘솔: {m.text[:300]}") if m.type == "error" and not cancelled(m.text, base) else None)
    page.on("response", lambda r: bad.append(f"{r.status} {r.url.replace(base, '')[:160]}") if r.status >= 400 else None)
    return bad


def check(page, url: str, bad: list[str], wait: int) -> tuple[dict, list[str]]:
    page.goto(url, wait_until="load", timeout=30_000)
    page.wait_for_timeout(wait)
    m = page.evaluate(MEASURE)
    if m["text"] < 40:
        # 아직 그리는 중일 수 있다 — 화면 스크립트가 본문을 그리기 전에는 머리줄만 떠 있고, PC 가 바쁘면 그 사이가 길어진다.
        # 비었다고 세기 전에 더 기다려 다시 잰다 (그러지 않으면 멀쩡한 첫 화면이 '글자 28개' 로 걸린다).
        page.wait_for_timeout(4 * wait)
        m = page.evaluate(MEASURE)
    found = list(dict.fromkeys(bad))
    if m["over"] > 1:
        found.append(f"가로로 {m['over']}px 넘침: {m['wide']}")
    if m["stopped"]:
        found.append("'화면을 그리다 멈췄습니다' 가 나옴")
    if m["text"] < 40:
        found.append(f"화면이 비어 있음 (글자 {m['text']}개)")
    return m, found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", choices=["webkit", "msedge"], default="webkit" if sys.platform == "darwin" else "msedge")
    ap.add_argument("--app", help="묶은 사이드카 실행 파일 (기본: 저장소 소스)")
    ap.add_argument("--data", help="앱 데이터 폴더 (기본: 빈 임시 폴더)")
    ap.add_argument("--shots", help="화면마다 그림을 남길 폴더")
    ap.add_argument("--size", default="1280x820")
    ap.add_argument("--wait", type=int, default=1200, help="화면마다 자료가 그려지기를 기다리는 시간(ms)")
    ap.add_argument("route", nargs="*")
    a = ap.parse_args()
    width, height = (int(n) for n in a.size.split("x"))
    shots = Path(a.shots) if a.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    from playwright.sync_api import sync_playwright

    failed = 0
    with tempfile.TemporaryDirectory(prefix="univus-check-", ignore_cleanup_errors=True) as tmp:
        srv = Server(a.app, a.data or str(Path(tmp) / "data"), Path(tmp) / "server.log")
        base = srv.launch.split("/desktop/")[0]
        try:
            with sync_playwright() as p:
                b = p.webkit.launch() if a.engine == "webkit" else p.chromium.launch(channel="msedge")
                ctx = b.new_context(viewport={"width": width, "height": height}, locale="ko-KR", timezone_id="Asia/Seoul")
                first = ctx.new_page()
                first.goto(srv.launch, wait_until="load")           # 한 번 쓰는 코드 → 세션 쿠키. 쿠키는 창이 아니라 ctx 에 남는다
                first.close()
                for r in a.route or routes():
                    # 화면마다 새 창에서 연다 — 한 창으로 차례로 열면, 떠나는 화면이 마침 스스로 다른 화면으로 넘어가던 참일 때
                    # (빈 데이터의 첫 화면 → 첫 설정) 그 이동과 다음 goto 가 부딪친다. WebKit 은 goto 가 시작되면 떠나는 화면이
                    # 보내 둔 요청을 끊고, 화면(Next)은 이동용 자료가 끊기면 그 주소를 통째로 다시 열어서 goto 를 밀어낸다
                    # ("Navigation to … is interrupted by another navigation to …/onboarding/?step=1" — 2026-12-28 맥 자동 검사에서 때에 따라).
                    page = ctx.new_page()
                    m, found = check(page, base + r, watch(page, base), a.wait)
                    failed += bool(found)
                    print(f"{'문제' if found else '좋음'}  {r:30s} {m['title'][:30]}", flush=True)
                    for x in found:
                        print("        ·", x, flush=True)
                    if shots:
                        page.screenshot(path=str(shots / f"{r.strip('/').translate(str.maketrans('/?=', '__-')) or 'home'}.png"))
                    page.close()
                b.close()
        finally:
            srv.close()
        log = srv.lines()
    wrong = [i for i, line in enumerate(log) if line.startswith("Traceback") and not hung_up(log, i)]
    for i in wrong[:5]:
        print("서버 오류:", *log[i:i + 60], sep="\n    ")
    print(f"화면 {len(a.route or routes())}개 가운데 문제 {failed}개 · 서버 오류 {len(wrong)}개 ({a.engine})")
    return 1 if failed or wrong else 0


if __name__ == "__main__":
    sys.exit(main())
