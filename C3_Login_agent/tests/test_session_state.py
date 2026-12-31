"""새로 로그인할 때 싣는 쿠키(fresh_state) — 끝났을 수 있는 SSO 세션 쿠키만 빼고, 신뢰 기기·e클래스 쿠키는 남긴다.
남기면 'SSO 로그인'이 e클래스 첫 화면으로 되돌아오는 고리가 됐다 (2026-10-09). 쿠키 값은 가짜.
세션 파일(깨짐 · 저장 도중 꺼짐)과 세션 확인(로그인이 풀린 것 ↔ 서버에 닿지 못한 것)도 여기서 본다 (2026-12-31)."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


def _cookie(domain, name, expires=-1):
    return {"name": name, "value": "x", "domain": domain, "path": "/", "expires": expires,
            "httpOnly": True, "secure": True, "sameSite": "Lax"}


def test_fresh_state_drops_only_sso_session_cookies(monkeypatch, tmp_path):
    from login import config as C
    from login import session
    f = tmp_path / "storage_state.json"
    f.write_text(json.dumps({"cookies": [
        _cookie("idpm.jnu.ac.kr", "RathonSSO_TrustDevice_abc", 1_900_000_000),   # 신뢰 기기 — 남긴다
        _cookie("idpm.jnu.ac.kr", "WMONID", 1_900_000_000),
        _cookie(".jnu.ac.kr", "RathonSSO_SESSION"),                                # SSO 세션 — 뺀다
        _cookie(".jnu.ac.kr", "SSOValidate"),
        _cookie("sso.jnu.ac.kr", "ASP.NET_SessionId"),
        _cookie("sel.jnu.ac.kr", "MoodleSession"),                                 # e클래스 — 남긴다
    ], "origins": []}), encoding="utf-8")
    monkeypatch.setattr(C, "STATE_FILE", f)
    st = session.fresh_state()
    assert sorted(c["name"] for c in st["cookies"]) == ["MoodleSession", "RathonSSO_TrustDevice_abc", "WMONID"]
    assert st["origins"] == []
    assert len(json.loads(f.read_text(encoding="utf-8"))["cookies"]) == 6     # 저장 파일은 그대로


def test_fresh_state_without_file(monkeypatch, tmp_path):
    from login import config as C
    from login import session
    monkeypatch.setattr(C, "STATE_FILE", tmp_path / "none.json")
    assert session.fresh_state() is None


class _Site:
    """요청 창구 대역 — 세션 확인 주소가 무엇을 답하는가."""

    def __init__(self, status=200, location="", error=None):
        self.status, self.location, self.error = status, location, error

    def get(self, url, **kw):
        if self.error:
            raise self.error
        return SimpleNamespace(status=self.status, headers={"location": self.location})


@pytest.mark.parametrize(("site", "state"), [
    (_Site(200), "ok"),
    (_Site(303, "https://sel.jnu.ac.kr/my/courses.php"), "ok"),
    (_Site(303, "https://sel.jnu.ac.kr/login/index.php"), "expired"),
    (_Site(302, "https://sso.jnu.ac.kr/Idp/Login.aspx"), "expired"),
    (_Site(403), "expired"),
    (_Site(429), "unreachable"),
    (_Site(503), "unreachable"),
    (_Site(error=TimeoutError("Timeout 15000ms exceeded")), "unreachable"),
])
def test_server_trouble_is_not_an_expired_login(site, state):
    from login import session
    assert session.session_state(site) == state
    assert session.session_ok(site) is (state == "ok")


@pytest.mark.parametrize("content", [b"", b"\0" * 64, b'{"cookies": [{"name": "Mood', b"[]", b'"x"', b"\xff\xfe\x00"])
def test_damaged_session_file_counts_as_no_session(monkeypatch, tmp_path, content):
    from login import config as C
    from login import session
    f = tmp_path / "storage_state.json"
    f.write_bytes(content)
    monkeypatch.setattr(C, "STATE_FILE", f)
    assert session.fresh_state() is None
    assert session.refresh_via_sso(object()) is False      # 브라우저를 띄우다 오류로 끝나지 않고 다음 방법(무인 로그인)으로 넘어간다
    assert f.read_bytes() == content                       # 읽지 못한 파일을 지우거나 고치지는 않는다


def test_session_file_is_replaced_whole(monkeypatch, tmp_path):
    """쓰는 도중 꺼져도 전에 저장한 세션(신뢰 기기 쿠키)이 남는다."""
    from login import config as C
    from login import session
    f = tmp_path / "storage_state.json"
    f.write_text('{"cookies": [], "origins": [], "before": true}', encoding="utf-8")
    monkeypatch.setattr(C, "STATE_FILE", f)
    monkeypatch.setattr(C, "STATE_DIR", tmp_path)

    def cut_off(path):
        Path(path).write_text('{"cookies": [', encoding="utf-8")
        raise OSError("전원이 꺼짐")
    with pytest.raises(OSError):
        session.save_state(SimpleNamespace(storage_state=cut_off))
    assert json.loads(f.read_text(encoding="utf-8"))["before"] is True
    assert list(tmp_path.iterdir()) == [f]

    new = '{"cookies": [], "origins": []}'
    monkeypatch.setattr(session.time, "sleep", lambda s: None)
    with open(f, encoding="utf-8"):                        # Windows 는 읽는 쪽이 있으면 바꿔 끼우기를 막는다 — 그래도 저장은 된다
        session.save_state(SimpleNamespace(storage_state=lambda path: Path(path).write_text(new, encoding="utf-8")))
    assert f.read_text(encoding="utf-8") == new and list(tmp_path.iterdir()) == [f]
