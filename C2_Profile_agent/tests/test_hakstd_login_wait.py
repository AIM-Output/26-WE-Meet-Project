"""로그인 완료를 알리는 브라우저 이벤트와 새 탭을 놓치지 않아야 한다. 저장된 세션 파일이 깨졌으면 다시 로그인한다."""
import json
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from student import config as C, hakstd


@pytest.fixture
def browser_case(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(hakstd, "time", SimpleNamespace(monotonic=lambda: clock.now))
    context = SimpleNamespace(pages=[])
    browser = SimpleNamespace(is_connected=lambda: True)

    class Page:
        def __init__(self, url, on_wait=None):
            self.url = url
            self.on_wait = on_wait

        def is_closed(self):
            return self not in context.pages

        def wait_for_timeout(self, ms):
            assert 0 < ms <= 250
            clock.now += ms / 1000
            if self.on_wait:
                callback, self.on_wait = self.on_wait, None
                callback()

    return context, browser, Page, clock


def test_detects_same_tab_navigation_only_after_events_are_pumped(browser_case):
    context, browser, Page, _ = browser_case
    page = Page("https://sso.jnu.ac.kr/login")
    page.on_wait = lambda: setattr(page, "url", "https://hakstd.jnu.ac.kr/Home/DashBoard")
    context.pages.append(page)
    assert hakstd._wait_hakstd_page(context, browser, timeout_s=1) is page


def test_uses_authenticated_popup_instead_of_original_login_tab(browser_case):
    context, browser, Page, _ = browser_case
    popup = Page("https://hakstd.jnu.ac.kr/web/Sung/Sung010")
    page = Page("https://hakstd.jnu.ac.kr/Main/Login.aspx", lambda: context.pages.append(popup))
    context.pages.append(page)
    assert hakstd._wait_hakstd_page(context, browser, timeout_s=1) is popup


def test_returns_when_all_tabs_are_closed_during_wait(browser_case):
    context, browser, Page, _ = browser_case
    context.pages.append(Page("https://sso.jnu.ac.kr/login", context.pages.clear))
    assert hakstd._wait_hakstd_page(context, browser, timeout_s=1) is None


@pytest.mark.parametrize("url", [
    "https://hakstd.jnu.ac.kr/Main/Login.aspx",
    "https://sso.jnu.ac.kr/login",
    "https://example.test/?next=https://hakstd.jnu.ac.kr/Home/DashBoard",
])
def test_times_out_without_treating_login_or_other_hosts_as_success(browser_case, url):
    context, browser, Page, clock = browser_case
    context.pages.append(Page(url))
    assert hakstd._wait_hakstd_page(context, browser, timeout_s=1) is None
    assert clock.now == 1


def test_broken_session_file_leads_to_a_new_login(monkeypatch, tmp_path):
    """저장하다 PC 가 꺼져 반쪽만 남은 세션 파일 — 예전에는 브라우저를 여는 자리에서 오류로 끝나 가져오기가 계속 실패했다 (2026-12-31)."""
    for name in ("HAKSTD_STATE", "C3_STATE"):
        monkeypatch.setattr(C, name, tmp_path / f"{name}.json")
        (tmp_path / f"{name}.json").write_text('{"cookies": [{"name', encoding="utf-8")
    monkeypatch.setattr(C, "STATE_DIR", tmp_path)
    good, opened = {"cookies": [{"name": "SSO", "value": "1"}], "origins": []}, []

    def new_context(user_agent, storage_state=None):
        opened.append(storage_state)
        return SimpleNamespace(new_page=lambda: "page", storage_state=lambda path: None)

    browser = SimpleNamespace(new_context=new_context, close=lambda: None)
    p = SimpleNamespace(chromium=SimpleNamespace(launch=lambda headless: browser))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(sync_playwright=lambda: nullcontext(p)))
    monkeypatch.setattr(hakstd, "_enter", lambda page: True)

    def reauthenticate(_):
        C.C3_STATE.write_text(json.dumps(good), encoding="utf-8")
        return True

    monkeypatch.setattr(hakstd, "_c3_login", lambda: SimpleNamespace(reauthenticate=reauthenticate))
    with hakstd.hakstd_page() as page:
        assert page == "page"
    assert opened == [good]
