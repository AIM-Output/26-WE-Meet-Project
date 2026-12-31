"""연결 · 볼 것 고르기 · 끊기 · 맞추기 — 서버는 흉내 낸 것."""
import http.server
import json
import threading
import time
from datetime import datetime, timedelta

import pytest

from phone import config as C
from phone import server, service, vault
from phone.server import Failed

REAL_CALL = server.call                                               # conftest 가 흉내로 바꾸기 전의 것

ITEM = {"id": "dl:1", "title": "과제"}
DATA = {"assignments": {"items": [{"title": "과제"}]}, "schedule": {"events": [{"title": "수업"}]}}
EMPTY = {"consented": False, "picks": [], "phones": [], "code": None, "sentAt": None, "error": None}


def build(items=(ITEM,), keep=(), data=DATA):
    """백엔드처럼 고른 종류의 자료만 내놓는다."""
    return lambda now, since: (list(items), list(keep), {pick: part for pick, part in data.items() if pick in since})


def state():
    return json.loads(C.STATE.read_text(encoding="utf-8"))


def rewind(**delta):
    """마지막으로 올린 때를 그만큼 앞으로 — 시간이 지난 것처럼."""
    s = state()
    s["sent"]["at"] = (datetime.fromisoformat(s["sent"]["at"]) - timedelta(**delta)).isoformat()
    C.STATE.write_text(json.dumps(s), encoding="utf-8")


# ---------------------------------------------------------------- 연결

def test_nothing_leaves_the_pc_before_agreeing(fake):
    assert service.view(live=True) == EMPTY
    service.sync(build())
    service.tick(build())
    for refused in (service.new_code, lambda: service.set_picks(["schedule"])):
        with pytest.raises(Failed) as e:
            refused()
        assert e.value.status == 409 and "동의" in e.value.message
    service.set_picks([], agree=True)                                 # 동의했어도 고른 것이 없으면 연결할 까닭이 없다
    with pytest.raises(Failed) as e:
        service.new_code()
    assert e.value.status == 409 and "골라" in e.value.message
    assert fake.calls == []


def test_code_then_allow_then_everything_picked_is_uploaded(fake):
    service.set_picks(["schedule", "assignments"], agree=True)
    assert fake.calls == []                                           # 연결하기 전에는 이 PC 에만 적는다
    code = service.new_code()
    assert code["url"] == f"{C.SERVER}/m/#c=AB2CD3EF"
    fake.waiting["waiting"] = {"name": "갤럭시", "check": "37"}
    seen = service.view(live=True)
    assert seen["code"]["waiting"] == {"name": "갤럭시", "check": "37"} and seen["phones"] == []
    service.sync(build())
    assert fake.sent() == []                                          # 허용하기 전에는 올리지 않는다

    view = service.allow("37")
    assert ("POST", "/v1/phones/allow", {"check": "37"}) in fake.calls and view["phones"][0]["name"] == "갤럭시"
    service.sync(build())
    assert fake.sent() == [{"picks": ["schedule", "assignments"], "items": [ITEM], "keep": [], "data": DATA}] and service.view()["sentAt"]


def test_rejecting_a_waiting_phone(fake):
    service.set_picks(["schedule"], agree=True)
    service.new_code()
    service.cancel_code()
    assert service.view(live=True)["code"] is None and not service.linked()


def test_last_phone_gone_stops_uploading_but_remembers_the_choice(connected):
    service.sync(build())
    assert service.disconnect("p1")["phones"] == []
    connected.calls.clear()
    service.sync(build())
    service.tick(build())
    view = service.view()
    assert connected.calls == [] and view["consented"] and view["picks"] == ["schedule", "assignments"] and view["sentAt"] is None


def test_phone_side_disconnect_is_noticed_from_the_next_answer(connected):
    connected.phones = []
    service.sync(build())
    assert not service.linked()


def test_forget_erases_both_sides(connected):
    service.sync(build())
    assert service.forget() == EMPTY
    assert not connected.registered and not C.STATE.exists()
    service.forget()                                                  # 이미 지웠으면 아무 일도 없다


def test_forget_changes_nothing_when_the_server_is_unreachable(connected):
    connected.down = True
    with pytest.raises(Failed):
        service.forget()
    assert service.linked()


def test_server_that_forgot_this_pc(connected):
    connected.registered = False
    with pytest.raises(Failed) as e:
        service.test()
    assert e.value.code == "unlinked" and "다시 연결" in e.value.message and not service.linked()
    assert service.view(live=True)["phones"] == []                    # 화면은 오류 없이 처음 모습으로


def locked(monkeypatch):
    """열쇠는 있는데 읽지 못하는 PC."""
    def get():
        raise vault.Unreadable("OSError: [WinError 87]")
    monkeypatch.setattr(vault, "get", get)


def test_a_key_that_cannot_be_read_does_not_lose_the_link(connected, monkeypatch):
    """금고가 잠겼거나 다른 Windows 계정의 것이다 — 연결은 그대로 두고 까닭을 말한다. 끊거나 지운 척하지 않는다 (2026-12-31)."""
    service.sync(build())
    connected.calls.clear()
    locked(monkeypatch)
    view = service.view(live=True)
    assert view["phones"] and view["consented"] and view["picks"] and "읽지 못했습니다" in view["error"]
    rewind(minutes=31)
    before = state()
    for refused in (service.forget, service.test, lambda: service.disconnect("p1"), lambda: service.set_picks(["schedule"]),
                    lambda: service.sync(build())):
        with pytest.raises(Failed) as e:
            refused()
        assert e.value.code == "key" and "PC를 다시 켠" in e.value.message
    assert state() == before and connected.calls == [] and connected.kept == DATA
    monkeypatch.setattr(vault, "get", lambda: "k" * 43)               # 다시 읽히면 하던 대로 이어진다
    service.sync(build())
    assert service.linked() and service.view(live=True)["error"] is None


def test_a_new_link_is_the_way_out_of_a_key_that_stays_unreadable(connected, monkeypatch):
    """한 번 못 읽은 것만으로 쓰던 연결을 버리지 않지만, 끝내 못 읽어도 새로 연결할 수 있다."""
    def create():
        monkeypatch.setattr(vault, "get", lambda: "n" * 43)
        connected.phones, connected.registered = [], False            # 서버에게는 처음 보는 PC 다
        return "n" * 43
    service.sync(build())
    locked(monkeypatch)
    monkeypatch.setattr(vault, "create", create)
    with pytest.raises(Failed) as e:
        service.new_code()
    assert e.value.code == "key" and service.linked() and service.view()["error"] == e.value.message
    assert service.new_code()["code"] == "AB2CD3EF"
    assert service.view(live=True)["phones"] == [] and service.view()["error"] is None
    service.allow("12")
    service.sync(build())
    assert service.linked() and connected.kept == DATA


def test_one_failed_read_does_not_throw_the_link_away(connected, monkeypatch):
    locked(monkeypatch)
    with pytest.raises(Failed):
        service.new_code()
    monkeypatch.setattr(vault, "get", lambda: "k" * 43)
    monkeypatch.setattr(vault, "create", lambda: pytest.fail("새 열쇠를 만들면 앞의 연결이 없어진다"))
    assert service.new_code()["code"] and service.view(live=True)["phones"]


def test_agreeing_again_with_an_unreadable_key_is_not_a_dead_end(connected, monkeypatch):
    locked(monkeypatch)
    monkeypatch.setattr(C, "CONSENT_VERSION", "2099-01-01")
    codes = []
    for _ in range(2):
        with pytest.raises(Failed) as e:
            service.set_picks(["schedule"], agree=True)
        codes.append(e.value.code)
    assert codes == ["key", "unlinked"]
    assert service.set_picks(["schedule"], agree=True)["consented"] and service.view()["phones"] == []


def test_a_key_that_cannot_be_saved_is_told_in_a_sentence(fake, monkeypatch):
    def create():
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(vault, "create", create)
    service.set_picks(["schedule"], agree=True)
    with pytest.raises(Failed) as e:
        service.new_code()
    assert "저장하지 못했습니다" in e.value.message and fake.calls == []


def test_unreachable_server_shows_what_is_known(connected):
    connected.down = True
    view = service.view(live=True)
    assert view["phones"][0]["name"] == "갤럭시" and "인터넷" in view["error"]
    assert service.view()["error"] is None                            # 적어 두지는 않는다 — 다음 맞추기가 다시 본다


def test_new_consent_text_pauses_uploads(connected, monkeypatch):
    monkeypatch.setattr(C, "CONSENT_VERSION", "2099-01-01")
    service.sync(build())
    assert connected.sent() == [] and not service.view()["consented"] and service.view()["phones"]
    service.set_picks(["schedule"], agree=True)                       # 다시 동의하면 연결은 그대로 이어진다
    service.sync(build())
    assert connected.sent()[-1]["data"] == {"schedule": DATA["schedule"]} and service.linked()


# ---------------------------------------------------------------- 볼 것 고르기

def test_turning_off_erases_it_on_the_server_first(connected):
    service.sync(build())
    assert set(connected.kept) == {"schedule", "assignments"}
    assert service.set_picks(["schedule"])["picks"] == ["schedule"]
    assert connected.sent()[-1] == {"picks": ["schedule"]} and set(connected.kept) == {"schedule"}
    service.sync(build())
    assert connected.sent()[-1]["picks"] == ["schedule"] and set(connected.sent()[-1]["data"]) == {"schedule"}


def test_turning_off_changes_nothing_when_the_server_is_unreachable(connected):
    connected.down = True
    with pytest.raises(Failed):
        service.set_picks(["schedule"])
    assert service.view()["picks"] == ["schedule", "assignments"]     # 지우지 못했는데 꺼진 것으로 보이지 않는다


def test_turning_everything_off_keeps_the_phone(connected):
    service.sync(build())
    assert service.set_picks([])["phones"]
    service.sync(build(items=()))
    assert connected.kept == {} and connected.sent()[-1] == {"picks": [], "items": [], "keep": [], "data": {}} and service.linked()


def test_turning_back_on_uploads_again(connected):
    service.sync(build())
    service.set_picks(["schedule"])
    service.set_picks(["schedule", "assignments"])
    service.sync(build())
    assert connected.kept == DATA                                     # 바뀐 것이 없어도 서버에는 없으니 다시 올린다


def test_each_pick_starts_when_it_was_picked(connected):
    s = state()
    s["since"] = "2026-12-01T12:00:00"
    s["picks"] = {"schedule": "2026-11-20T09:00:00", "assignments": "2026-12-05T09:00:00"}
    C.STATE.write_text(json.dumps(s), encoding="utf-8")
    seen = {}
    service.sync(lambda now, since: seen.update(since) or ([], [], {}))
    assert seen == {"schedule": datetime(2026, 12, 1, 12), "assignments": datetime(2026, 12, 5, 9)}
    service.set_picks(["schedule", "assignments", "exams"])
    assert state()["picks"]["assignments"] == "2026-12-05T09:00:00" and state()["picks"]["exams"] > "2026-12-05"


def test_choice_changed_while_collecting(connected):
    """모으는 사이에 끈 것은 올라가지 않는다."""
    def slow(now, since):
        if "assignments" in since:
            service.set_picks(["schedule"])
        return build()(now, since)
    service.sync(slow)
    assert connected.sent() == [{"picks": ["schedule"]}, {"picks": ["schedule"], "items": [ITEM], "keep": [], "data": {"schedule": DATA["schedule"]}}]


def test_choice_changed_by_the_app_while_the_collector_sends(connected, monkeypatch):
    """예약 수집은 다른 프로세스다 — 끄기 전의 것이 뒤늦게 올라갔어도 곧바로 바로잡는다."""
    real, first = connected.__class__.__call__, []

    def call(self, method, path, key, body=None):
        out = real(self, method, path, key, body)
        if path.endswith("/sync") and not first:
            first.append(True)
            s = state()
            s["picks"].pop("assignments")
            s["sent"] = {"at": "2026-12-31T09:00:00"}
            C.STATE.write_text(json.dumps(s), encoding="utf-8")
        return out
    monkeypatch.setattr(connected.__class__, "__call__", call)
    service.sync(build())
    assert [body["picks"] for body in connected.sent()] == [["schedule", "assignments"], ["schedule"]] and set(connected.kept) == {"schedule"}


# ---------------------------------------------------------------- 맞추기

def test_uploads_only_what_changed(connected):
    service.sync(build())
    service.sync(build())
    assert len(connected.sent()) == 1                                 # 바뀐 것이 없다
    picks = ["schedule", "assignments"]
    more = build([ITEM, {"id": "dl:2"}], ["academic"])
    service.sync(more)
    assert connected.sent()[-1] == {"picks": picks, "items": [ITEM, {"id": "dl:2"}], "keep": ["academic"], "data": {}}
    moved = {**DATA, "schedule": {"events": []}}
    service.sync(build([ITEM, {"id": "dl:2"}], ["academic"], moved))
    assert connected.sent()[-1] == {"picks": picks, "data": {"schedule": {"events": []}}}
    service.sync(build([ITEM, {"id": "dl:2"}], ["academic"], {"schedule": {"events": []}}))
    assert len(connected.sent()) == 3                                 # 과제를 못 읽었다 — 서버의 것을 그대로 둔다
    rewind(minutes=31)
    service.sync(build([ITEM, {"id": "dl:2"}], ["academic"], moved))
    assert connected.sent()[-1] == {"picks": picks, "data": {}}       # '그대로'라는 연락
    s = state()
    s["sent"]["day"] = "2026-01-01"
    C.STATE.write_text(json.dumps(s), encoding="utf-8")
    service.sync(build([ITEM, {"id": "dl:2"}], ["academic"], moved))
    assert connected.sent()[-1]["items"] and set(connected.sent()[-1]["data"]) == set(picks)      # 날이 바뀌면 전부 다시


def test_since_is_the_first_phone(connected):
    first = state()["since"]
    connected.phones.append({"id": "p2", "name": "아이폰"})
    service.view(live=True)
    assert state()["since"] == first and len(service.view()["phones"]) == 2


def test_disconnecting_while_uploading_does_not_bring_it_back(connected, monkeypatch):
    def slow(now, since):
        service.disconnect("p1")
        return [ITEM], [], {}
    service.sync(slow)
    assert not service.linked()


def wait_idle():
    for _ in range(200):
        if not service._working:
            return
        time.sleep(0.01)
    raise AssertionError("맞추기가 끝나지 않는다")


def test_tick_works_in_the_background_about_once_a_minute(connected):
    for _ in range(5):
        service.tick(build())
        wait_idle()
    assert len(connected.sent()) == 1


def test_new_choice_does_not_wait_for_the_next_minute(connected):
    """보내는 중에 고르기를 바꾸면 끝나는 대로 한 번 더 — 1분을 기다리게 하지 않는다."""
    going, go = threading.Event(), threading.Event()

    def slow(now, since):
        going.set()
        go.wait(5)
        return build()(now, since)
    service.tick(slow)
    assert going.wait(5)
    service.set_picks(["schedule", "assignments", "exams"])
    service.tick(slow)                                                # 이미 돌고 있어 새로 띄우지 않는다
    go.set()
    wait_idle()
    assert connected.sent()[-1]["picks"] == ["schedule", "assignments", "exams"] and connected.sent()[-1]["data"] == DATA


def test_trouble_is_remembered_and_cleared(connected, monkeypatch, capsys):
    connected.down = True
    service.tick(build())
    wait_idle()
    assert "인터넷" in service.view()["error"]
    connected.down = False
    monkeypatch.setattr(service, "_next", 0.0)

    def broken(now, since):
        raise RuntimeError("DB 가 잠겼다")
    service.tick(broken)
    wait_idle()
    assert "DB" not in service.view()["error"]                        # 화면에는 학생의 말로
    monkeypatch.setattr(service, "_next", 0.0)
    service.tick(build())
    wait_idle()
    assert service.view()["error"] is None and service.view()["sentAt"]


def test_broken_file_means_not_connected():
    C.STATE.parent.mkdir(parents=True, exist_ok=True)
    C.STATE.write_text("{", encoding="utf-8")
    assert not service.linked() and service.view()["phones"] == []


# ---------------------------------------------------------------- 요청 하나

@pytest.fixture
def web(monkeypatch):
    """진짜 HTTP — 답을 정해 두는 작은 서버."""
    answer, seen = {}, {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(path=self.path, headers=dict(self.headers), body=self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            self.send_response(answer["status"])
            if "length" in answer:
                self.send_header("Content-Length", str(answer["length"]))
            self.end_headers()
            self.wfile.write(answer["body"])

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(C, "SERVER", f"http://127.0.0.1:{httpd.server_port}")
    yield answer, seen
    httpd.shutdown()


def test_real_request(web):
    answer, seen = web
    answer.update(status=200, body='{"ok": "예"}'.encode())
    assert REAL_CALL("POST", "/v1/x", "열쇠".encode().hex(), {"title": "과제"}) == {"ok": "예"}
    assert seen["path"] == "/v1/x" and json.loads(seen["body"]) == {"title": "과제"}
    assert seen["headers"]["Authorization"].startswith("Bearer ") and seen["headers"]["User-Agent"] == "UnivUs"


@pytest.mark.parametrize("status, body, code", [
    (409, '{"error": {"code": "too_many_phones", "message": "다섯 대까지"}}', "too_many_phones"),
    (502, "<html>점검 중</html>", "server"),
    (200, "<html>와이파이 로그인</html>", "offline"),
])
def test_odd_answers(web, status, body, code):
    web[0].update(status=status, body=body.encode())
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/x", "k")
    assert e.value.code == code and e.value.message


@pytest.mark.parametrize("status, code", [(200, "offline"), (500, "server")])
def test_an_answer_that_breaks_off(web, status, code):
    """답을 받다가 끊겼다 — 와이파이가 바뀌는 순간, 노트북을 덮는 순간 (2026-12-31)."""
    web[0].update(status=status, body=b'{"phones": [', length=4000)
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/x", "k")
    assert e.value.code == code


@pytest.mark.parametrize("status, code, text", [
    (400, "invalid_field", "data.schedule: 너무 큽니다"),
    (400, "invalid_json", "요청 본문이 JSON 이 아닙니다"),
    (401, "unauthorized", "인증 토큰이 없거나 형식이 맞지 않습니다"),
    (404, "not_found", "없는 주소입니다"),
    (413, "payload_too_large", "요청이 너무 큽니다"),
])
def test_what_the_server_tells_the_app_stays_in_the_log(web, capsys, status, code, text):
    web[0].update(status=status, body=json.dumps({"error": {"code": code, "message": text}}).encode())
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/x", "k")
    assert e.value.code == code and e.value.message == "서버가 요청을 받지 않았습니다. 유니버스가 최신 버전인지 확인해 주세요"
    assert text in capsys.readouterr().err


@pytest.mark.parametrize("status, code, text", [
    (409, "too_many_phones", "휴대폰은 5대까지 연결할 수 있습니다. 쓰지 않는 것을 먼저 끊어 주세요"),
    (429, "too_many_requests", "잠시 뒤에 다시 해 주세요"),
    (500, "internal_error", "서버 오류입니다. 잠시 후 다시 시도해 주세요"),
])
def test_what_the_server_tells_people_is_shown_as_it_is(web, capsys, status, code, text):
    web[0].update(status=status, body=json.dumps({"error": {"code": code, "message": text}}).encode())
    with pytest.raises(Failed) as e:
        REAL_CALL("POST", "/v1/x", "k")
    assert (e.value.code, e.value.message, e.value.status) == (code, text, status) and not capsys.readouterr().err


def test_no_server(monkeypatch):
    monkeypatch.setattr(C, "SERVER", "http://127.0.0.1:9")
    with pytest.raises(Failed) as e:
        REAL_CALL("GET", "/v1/phones", "k")
    assert e.value.code == "offline"
