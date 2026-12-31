"""로그인 창 — 저장한 비밀번호는 창 하나에 한 번만 넣고, 알림창은 본인이 닫을 때까지 두고, 인터넷이 없으면 까닭을 알린다 (2026-12-31).
브라우저는 전부 대역이다: 진짜 로그인 화면에는 접속하지 않는다."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest


class Clock:
    """잠자기 대신 시계만 넘긴다."""

    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Page:
    """SSO 로그인 폼이 있는 화면. 제출하면 잠깐 사라졌다가(화면 넘어감) 다시 뜬다 — 비밀번호가 틀렸을 때의 모양."""

    def __init__(self, clock, goto_error=None, click_error=None):
        self.clock, self.goto_error, self.click_error = clock, goto_error, click_error
        self.url = "https://sso.jnu.ac.kr/Idp/Login.aspx"
        self.frames = [self]
        self.submitted = []

    def goto(self, url, **kw):
        if self.goto_error:
            raise self.goto_error

    def query_selector(self, selector):
        away = self.submitted and self.clock.now - self.submitted[-1] < 3
        return None if away else self

    def eval_on_selector(self, selector, js):
        return True

    def wait_for_selector(self, selector, **kw):
        return self

    def fill(self, selector, value):
        pass

    def is_visible(self):
        return True

    def click(self):
        self.submitted.append(self.clock.now)
        if self.click_error:
            raise self.click_error


@pytest.fixture
def window(monkeypatch, tmp_path):
    """interactive_login 을 대역 브라우저로 돌린다 → (종료 코드, 그 안에서 있었던 일)."""
    from login import config as C, session
    monkeypatch.setattr(C, "STATE_DIR", tmp_path)
    monkeypatch.setattr(C, "STATE_FILE", tmp_path / "storage_state.json")
    monkeypatch.setattr(session.auth, "load", lambda: {"username": "test-id", "password": "wrong-pw"})

    def run(logged_in_after=None, wait_s=60, **page_kw):
        clock = Clock()
        page = Page(clock, **page_kw)
        seen = SimpleNamespace(page=page, on={}, closed=False)
        context = SimpleNamespace(new_page=lambda: page, pages=[page], on=lambda event, fn: seen.on.update({event: fn}),
                                  storage_state=lambda path: open(path, "w").close())
        browser = SimpleNamespace(new_context=lambda **kw: context, is_connected=lambda: True,
                                  close=lambda: setattr(seen, "closed", True))
        p = SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kw: browser))
        monkeypatch.setattr(session, "sync_playwright", lambda: nullcontext(p))
        monkeypatch.setattr(session, "time", clock)
        start = clock.now
        monkeypatch.setattr(session, "session_ok",
                            lambda ctx: logged_in_after is not None and clock.now - start >= logged_in_after)
        return session.interactive_login(wait_s=wait_s), seen
    return run


def test_saved_password_is_typed_once_per_window(window):
    code, seen = window()
    assert code == 2 and len(seen.page.submitted) == 1      # 예전에는 폼이 다시 뜰 때마다 넣었다 — 1분에 스무 번


def test_alert_after_submit_does_not_cause_another_try(window):
    """누르자마자 알림창이 뜨면 누르기는 시간 초과로 끝난다 — 이미 제출한 것이다."""
    code, seen = window(click_error=TimeoutError("Timeout 30000ms exceeded"))
    assert code == 2 and len(seen.page.submitted) == 1


def test_alert_stays_until_the_student_closes_it(window):
    _, seen = window()
    calls = []
    dialog = SimpleNamespace(accept=lambda: calls.append("accept"), dismiss=lambda: calls.append("dismiss"))
    dialog.type = "alert"
    seen.on["dialog"](dialog)
    assert calls == []
    dialog.type = "beforeunload"
    seen.on["dialog"](dialog)
    assert calls == ["accept"]


@pytest.mark.parametrize("error", ["net::ERR_INTERNET_DISCONNECTED", "net::ERR_NAME_NOT_RESOLVED", "net::ERR_CONNECTION_REFUSED"])
def test_no_connection_is_told_apart(window, error):
    code, seen = window(goto_error=RuntimeError(f"Page.goto: {error} at https://sel.jnu.ac.kr/"))
    assert code == 3 and seen.closed and seen.page.submitted == []


def test_slow_login_page_keeps_the_window(window):
    code, seen = window(goto_error=TimeoutError("Page.goto: Timeout 30000ms exceeded."), logged_in_after=20)
    assert code == 0 and seen.closed
