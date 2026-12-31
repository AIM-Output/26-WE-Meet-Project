"""내장 모델 — 모델과 주고받는 글의 모양(llm.py) · 내려받기 · llama-server 띄우기(local_llm.py).

진짜 llama-server 나 모델 파일은 쓰지 않는다. 내려받기는 이 테스트가 띄운 127.0.0.1 파일 서버에서 받고,
llama-server 자리는 /health · /v1/chat/completions 만 흉내 내는 작은 파이썬 서버(FAKE_SERVER)가 맡는다.
진짜 파일을 받아 지금 이 OS 에서 돌려 보는 것은 check_local_llm.py (pytest 가 모으지 않는다 · 맥 자동 검사가 돌린다).
"""
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import EXT_OFF, Script, call, client


# ---------------------------------------------------------------- 보낼 때 · 받을 때 (AI 저장소 src/common.py 와 같은 규칙)

def test_tool_call_text_matches_training_format():
    from chat import llm
    # 이름 먼저 · 인자 키 정렬 · 줄바꿈 없음 · 한글 그대로 — common.tool_call_text 의 자가 점검 문자열과 같다
    assert llm.tool_call_text("list_events", {"to": "b", "from": "a"}) == \
        '<tool_call>{"name": "list_events", "arguments": {"from": "a", "to": "b"}}</tool_call>'
    assert llm.tool_call_text("update_event", '{"patch": {"start": "2026-09-05T20:00", "end": "2026-09-05T21:00"}, "id": "ev:1520"}') == \
        ('<tool_call>{"name": "update_event", "arguments": {"id": "ev:1520", '
         '"patch": {"end": "2026-09-05T21:00", "start": "2026-09-05T20:00"}}}</tool_call>')
    assert llm.tool_call_text("create_event", {"title": "발표 리허설"}) == \
        '<tool_call>{"name": "create_event", "arguments": {"title": "발표 리허설"}}</tool_call>'
    assert llm.tool_call_text("get_graduation", {}) == '<tool_call>{"name": "get_graduation", "arguments": {}}</tool_call>'


def test_wire_messages_flattens_assistant_tool_calls():
    from chat import llm
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "내일 회의 8시로"},
            {"role": "assistant", "tool_calls": [{"id": "call_1", "type": "function", "function": {
                "name": "list_events", "arguments": json.dumps({"to": "2026-11-03", "from": "2026-11-03"})}}]},
            {"role": "tool", "tool_call_id": "call_1", "content": '{"items": []}'}]
    wire = llm.wire_messages(msgs)
    assert wire == [{"role": "system", "content": "s"}, {"role": "user", "content": "내일 회의 8시로"},
                    {"role": "assistant", "content": '<tool_call>{"name": "list_events", "arguments": '
                                                     '{"from": "2026-11-03", "to": "2026-11-03"}}</tool_call>'},
                    {"role": "tool", "content": '{"items": []}'}]
    assert "tool_calls" in msgs[2]                              # 받은 목록은 바꾸지 않는다


def test_read_message_parses_tool_call_text():
    from chat import llm
    got = llm.read_message({"role": "assistant", "content":
                            '<tool_call>{"name": "navigate", "arguments": {"route": "/academic"}}</tool_call>'})
    assert got["content"] is None
    (tc,) = got["tool_calls"]
    assert tc["type"] == "function" and tc["function"]["name"] == "navigate"
    assert json.loads(tc["function"]["arguments"]) == {"route": "/academic"}
    # 생각 블록 · 줄바꿈이 섞여도 · 인자가 문자열이어도 · parameters 라고 써도
    assert llm.parse_tool_calls('<think>\n\n</think>\n\n<tool_call>\n{"name": "get_exams", "arguments": "{\\"upcoming\\": true}"}\n</tool_call>') == \
        [{"name": "get_exams", "arguments": {"upcoming": True}}]
    assert llm.parse_tool_calls('{"name": "run_sync", "parameters": {"source": "eclass"}}') == \
        [{"name": "run_sync", "arguments": {"source": "eclass"}}]
    two = llm.parse_tool_calls('<tool_call>{"name": "a", "arguments": {}}</tool_call>\n<tool_call>{"name": "b", "arguments": {"x": 1}}</tool_call>')
    assert [c["name"] for c in two] == ["a", "b"]


def test_read_message_keeps_text_and_server_tool_calls():
    from chat import llm
    assert llm.read_message({"role": "assistant", "content": "그건 도와드릴 수 없습니다."})["content"] == "그건 도와드릴 수 없습니다."
    assert llm.parse_tool_calls("졸업까지 32학점 남았습니다.") == []
    served = {"role": "assistant", "content": None, "tool_calls": [{"id": "x", "type": "function",
                                                                    "function": {"name": "navigate", "arguments": "{}"}}]}
    assert llm.read_message(served) is served                   # tool_calls 를 직접 주는 서버의 응답은 그대로
    # max_tokens 에서 잘린 도구 호출 — 태그를 사용자에게 보여 주지 않는다
    cut = llm.read_message({"role": "assistant", "content": '<tool_call>{"name": "create_event", "arguments": {"title": "스터'})
    assert cut["content"] == "" and not cut.get("tool_calls")


def test_event_brief_matches_training_shape():
    from chat.tools import event_brief
    ev = {"id": 7, "title": "팀 회의", "start": "2026-11-03T19:00:00", "end": "2026-11-03T20:00:00", "extendedProps": {"kind": "user"}}
    assert json.dumps(event_brief(ev), ensure_ascii=False) == \
        '{"id": "7", "title": "팀 회의", "kind": "user", "start": "2026-11-03T19:00", "end": "2026-11-03T20:00"}'
    assert event_brief({"id": "ac:1", "title": "개강", "start": "2026-11-05", "end": None, "extendedProps": {"kind": "academic"}}) == \
        {"id": "ac:1", "title": "개강", "kind": "academic", "start": "2026-11-05"}       # end 가 없으면 키를 뺀다


# ---------------------------------------------------------------- 바깥 서버 길 — 실제 HTTP 로 주고받는 모양

class _Json(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        self.server.seen.append((self.path, self.headers.get("Authorization"), body))
        out = json.dumps({"choices": [{"finish_reason": "stop", "message": self.server.reply}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


@pytest.fixture
def http_server():
    made = []

    def _make(handler, **attrs):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        for k, v in attrs.items():
            setattr(srv, k, v)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        made.append(srv)
        return srv, f"http://127.0.0.1:{srv.server_address[1]}"

    yield _make
    for srv in made:
        srv.shutdown()
        srv.server_close()


def test_complete_sends_training_text_and_reads_content_tool_call(http_server, monkeypatch):
    from chat import config as C
    from chat import llm
    srv, url = http_server(_Json, seen=[], reply={"role": "assistant", "content":
                                                  '<tool_call>{"name": "delete_event", "arguments": {"id": "1"}}</tool_call>'})
    monkeypatch.setattr(C, "LLM_BASE_URL", url + "/v1")
    monkeypatch.setattr(C, "LLM_API_KEY", "k")
    monkeypatch.setattr(C, "LLM_MODEL", "univus-f9")
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "수요일 스터디 지워줘"},
            {"role": "assistant", "tool_calls": [{"id": "call_1", "type": "function", "function": {
                "name": "list_events", "arguments": '{"from": "2026-11-04", "to": "2026-11-04"}'}}]},
            {"role": "tool", "tool_call_id": "call_1", "content": '{"items": [{"id": "1", "title": "스터디", "kind": "user", "start": "2026-11-04"}]}'}]
    got = llm.complete(msgs, [{"type": "function", "function": {"name": "delete_event"}}])
    assert got["tool_calls"][0]["function"] == {"name": "delete_event", "arguments": '{"id": "1"}'}
    (path, auth, body), = srv.seen
    assert path == "/v1/chat/completions" and auth == "Bearer k"
    assert (body["temperature"], body["max_tokens"], body["stream"], body["model"]) == (0, 256, False, "univus-f9")
    assert body["messages"][2] == {"role": "assistant", "content":
                                   '<tool_call>{"name": "list_events", "arguments": {"from": "2026-11-04", "to": "2026-11-04"}}</tool_call>'}
    assert body["messages"][3] == {"role": "tool", "content": msgs[3]["content"]}


# ---------------------------------------------------------------- 내려받기

class _Files(BaseHTTPRequestHandler):
    """Range 를 받는 파일 서버. server.cut[path] = n 이면 그 요청만 n 바이트에서 끊는다(내려받다 끊김 흉내)."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        data = self.server.files.get(self.path)
        rng = self.headers.get("Range")
        self.server.seen.append((self.path, rng))
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        start = int(rng.split("=")[1].split("-")[0]) if rng else 0
        body = data[start:]
        self.send_response(206 if rng else 200)
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        cut = self.server.cut.pop(self.path, None)
        self.wfile.write(body if cut is None else body[:cut])


FAKE_SERVER = r'''
import json, os, socket, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
socket.getfqdn = lambda name="": name or "localhost"      # 맥에서는 이것이 몇 초씩 걸려 '준비되지 않음'이 된다 (conftest.py)
if os.environ.get("FAKE_FAIL"):
    print("error: failed to load model", flush=True)
    sys.exit(3)
port = int(sys.argv[sys.argv.index("--port") + 1])
key = os.environ.get("LLAMA_API_KEY", "")
mode = os.environ.get("FAKE_MODE", "")
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _send(self, code, obj):
        out = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
    def do_GET(self):
        self._send(200 if self.path == "/health" else 404, {"status": "ok"})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        if self.headers.get("Authorization") != "Bearer " + key or not key:
            return self._send(401, {"error": "key"})
        with open(os.environ["FAKE_SEEN"], "w", encoding="utf-8") as f:
            json.dump({"argv": sys.argv[1:], "body": body}, f, ensure_ascii=False)
        if mode == "err500":
            return self._send(500, {"error": "failed to decode"})
        if mode == "hang":
            __import__("time").sleep(60)
        self._send(200, {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content":
                   '<tool_call>{"name": "navigate", "arguments": {"route": "/academic"}}</tool_call>'}}]})
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _targz(files: dict, links: dict = {}) -> bytes:                # noqa: B006 — 읽기만 한다
    """맥 묶음처럼 — 폴더 하나 안에 실행 파일과 라이브러리, 버전 없는 이름은 링크."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            t.addfile(info, io.BytesIO(data))
        for name, to in links.items():
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, to
            t.addfile(info)
    return buf.getvalue()


def _wait(cond, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def local(tmp_path, monkeypatch, http_server):
    """내장 모델 길을 켠다 — 임시 DATA_DIR · 임시 local_llm.json(127.0.0.1 파일 서버를 가리킨다)."""
    from chat import config as C
    from chat import local_llm as L
    model = os.urandom(300_000)
    bundle = _zip({"llama-server.exe": b"not a real server", "ggml.dll": b"x" * 1000})
    files = {"/model.gguf": model, "/server.zip": bundle}
    srv, url = http_server(_Files, files=files, seen=[], cut={})
    manifest = {"model": {"name": "test-model", "file": "test-model.gguf", "url": url + "/model.gguf",
                          "bytes": len(model), "sha256": hashlib.sha256(model).hexdigest()},
                "server": {"version": "t1", "builds": {L.platform_key(): {
                    "url": url + "/server.zip", "bytes": len(bundle), "sha256": hashlib.sha256(bundle).hexdigest(),
                    "exe": "llama-server.exe"}}},
                "args": ["--reasoning", "off", "-np", "1", "--cache-ram", "0", "--no-webui"]}
    mf = tmp_path / "local_llm.json"

    def write(m=manifest):
        mf.write_text(json.dumps(m), encoding="utf-8")
        L.manifest.cache_clear()

    write()
    monkeypatch.setattr(L, "MANIFEST_FILE", mf)
    monkeypatch.setattr(C, "DATA_DIR", tmp_path / "f9data")
    monkeypatch.setenv("F9_LOCAL_LLM", "")
    for k in ("F9_MODEL_FILE", "F9_LLAMA_SERVER", "F9_MODEL_URL", "F9_LLAMA_THREADS", "F9_LLAMA_CTX", "F9_LLAMA_IDLE"):
        monkeypatch.setenv(k, "")
    L._dl.update(thread=None, cancel=threading.Event(), what=None, done=0, total=0, error=None)
    L._srv.update(error=None)

    class Box:
        pass

    box = Box()
    box.L, box.C, box.srv, box.url, box.manifest, box.write, box.model, box.bundle = L, C, srv, url, manifest, write, model, bundle
    box.dir = tmp_path / "f9data" / "llm"
    yield box
    L._closing.clear()
    L.cancel_download()
    L.stop()
    L.manifest.cache_clear()


def _download(box):
    box.L.start_download()
    assert _wait(lambda: not box.L._downloading())
    return box.L.status()


def test_status_absent_then_download_makes_it_ready(local):
    L = local.L
    (local.dir / "model").mkdir(parents=True)
    (local.dir / "model" / "old-model.gguf").write_bytes(b"old")       # 옛 모델 · 옛 llama-server 가 남아 있던 PC
    (local.dir / "server" / "t0").mkdir(parents=True)
    (local.dir / "server" / "t0" / "llama-server.exe").write_bytes(b"old")
    assert L.status() == {"model": {"name": "test-model", "bytes": len(local.model)}, "state": "absent"}
    assert not L.usable() and L.blocker() is None and local.C.llm_mode() == "local" and not local.C.llm_configured()
    st = _download(local)
    assert st["state"] == "ready" and "error" not in st
    assert (local.dir / "model" / "test-model.gguf").read_bytes() == local.model
    assert (local.dir / "server" / "t1" / "llama-server.exe").is_file() and (local.dir / "server" / "t1" / ".ok").is_file()
    assert not list(local.dir.rglob("*.part"))                  # 받던 조각은 남기지 않는다
    assert sorted(p.name for p in (local.dir / "model").iterdir()) == ["test-model.gguf", "test-model.gguf.ok"]   # 옛 모델은 지운다
    assert [p.name for p in (local.dir / "server").iterdir()] == ["t1"]
    assert L.usable() and local.C.llm_configured()
    seen = list(local.srv.seen)
    L.start_download()                                          # 다 받았으면 다시 받지 않는다
    assert local.srv.seen == seen


def test_download_resumes_after_cut(local):
    L = local.L
    local.srv.cut["/model.gguf"] = 100_000                       # 첫 요청은 100,000 바이트에서 끊긴다
    st = _download(local)
    assert st["state"] == "absent" and st["error"] == L.TEXT["cut"]
    part = local.dir / "model" / "test-model.gguf.part"
    assert part.stat().st_size == 100_000                        # 받은 만큼은 남아 있다
    st = _download(local)
    assert st["state"] == "ready"
    assert ("/model.gguf", "bytes=100000-") in local.srv.seen    # 이어서 받았다
    assert (local.dir / "model" / "test-model.gguf").read_bytes() == local.model


def test_download_errors_are_sentences_without_codes(local, monkeypatch, capsys):
    del local.srv.files["/server.zip"]                               # 받는 곳에 파일이 없다
    assert _download(local)["error"] == "내려받는 곳이 응답하지 않습니다 — 잠시 뒤 다시 시도하세요"
    assert "HTTP 404" in capsys.readouterr().err

    def denied(*a, **k):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(local.L, "_get_server", denied)
    err = _download(local)["error"]
    assert "Permission" not in err and err.startswith("내려받은 파일을 저장하지 못했습니다")


def test_download_rejects_wrong_hash_and_wrong_size(local):
    L = local.L
    bad = json.loads(json.dumps(local.manifest))
    bad["model"]["sha256"] = "0" * 64
    local.write(bad)
    st = _download(local)
    assert st["state"] == "absent" and st["error"] == L.TEXT["hash"]
    assert not (local.dir / "model" / "test-model.gguf").exists() and not list((local.dir / "model").glob("*.part"))
    bad["model"]["sha256"] = local.manifest["model"]["sha256"]
    bad["model"]["bytes"] = len(local.model) - 10                # 적힌 크기보다 큰 파일
    local.write(bad)
    st = _download(local)
    assert st["error"] == L.TEXT["size"] and not L.usable()


def test_download_refuses_archive_that_escapes(local, tmp_path):
    L = local.L
    evil = _zip({"../../evil.txt": b"x", "llama-server.exe": b"y"})
    local.srv.files["/server.zip"] = evil
    bad = json.loads(json.dumps(local.manifest))
    bad["server"]["builds"][L.platform_key()].update(bytes=len(evil), sha256=hashlib.sha256(evil).hexdigest())
    local.write(bad)
    st = _download(local)
    assert st["error"] == L.TEXT["archive"] and not L.usable()
    assert not list(tmp_path.rglob("evil.txt")) and not list(local.dir.rglob("*.tmp"))


def _use_mac_bundle(box, monkeypatch, bundle):
    monkeypatch.setattr(box.L, "platform_key", lambda: "darwin-arm64")
    box.srv.files["/server.tar.gz"] = bundle
    m = json.loads(json.dumps(box.manifest))
    m["server"]["builds"] = {"darwin-arm64": {"url": box.url + "/server.tar.gz", "bytes": len(bundle),
                                              "sha256": hashlib.sha256(bundle).hexdigest(), "exe": "llama-t1/llama-server"}}
    box.write(m)


def test_mac_bundle_tar_gz_in_a_subfolder(local, monkeypatch):
    """맥 묶음은 tar.gz 이고 실행 파일이 폴더 하나 안에 있다 — 라이브러리의 짧은 이름(링크)까지 풀려야 뜬다."""
    lib = b"dylib" * 100
    _use_mac_bundle(local, monkeypatch, _targz(
        {"llama-t1/llama-server": (b"not a real server", 0o755), "llama-t1/libllama.0.0.1.dylib": (lib, 0o755)},
        {"llama-t1/libllama.0.dylib": "libllama.0.0.1.dylib", "llama-t1/libllama.dylib": "libllama.0.dylib"}))
    L = local.L
    assert L.status()["state"] == "absent" and L.blocker() is None
    st = _download(local)
    assert st["state"] == "ready", st
    root = local.dir / "server" / "t1"
    assert L.server_exe() == root / "llama-t1" / "llama-server" and L.server_exe().is_file() and (root / ".ok").is_file()
    assert (root / "llama-t1" / "libllama.0.dylib").read_bytes() == lib == (root / "llama-t1" / "libllama.dylib").read_bytes()
    if sys.platform != "win32":
        assert os.access(L.server_exe(), os.X_OK)
    assert L.usable() and local.C.llm_configured()


def test_mac_bundle_with_a_link_that_escapes_is_refused(local, monkeypatch, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("x", encoding="utf-8")
    _use_mac_bundle(local, monkeypatch, _targz({"llama-t1/llama-server": (b"y", 0o755)}, {"llama-t1/out": "../../../../secret.txt"}))
    st = _download(local)
    assert st["error"] == local.L.TEXT["archive"] and not local.L.usable()
    assert secret.read_text(encoding="utf-8") == "x" and not list(local.dir.rglob("*.tmp"))


def test_released_platforms_have_a_build_pinned_to_the_same_version():
    """앱을 내놓는 OS(.github/workflows/release.yml — Windows 64비트 · Apple 칩 맥)마다 받을 실행 파일이 있다.
    하나라도 빠지면 그 OS 에서는 대화가 '쓸 수 없습니다'로 잠긴다(2026-12-27 까지 맥이 그랬다)."""
    from chat import local_llm as L
    m = json.loads(L.MANIFEST_FILE.read_text(encoding="utf-8"))
    ver, builds = m["server"]["version"], m["server"]["builds"]
    assert {"win32-x64", "darwin-arm64"} <= set(builds)
    for key, b in builds.items():
        assert b["url"].startswith(f"https://github.com/ggml-org/llama.cpp/releases/download/{ver}/llama-{ver}-bin-"), key
        assert b["url"].endswith(".zip" if key.startswith("win32") else ".tar.gz"), key
        assert re.fullmatch(r"[0-9a-f]{64}", b["sha256"]) and b["bytes"] > 5_000_000, key
        assert b["exe"].rsplit("/", 1)[-1] == ("llama-server.exe" if key.startswith("win32") else "llama-server"), key
    assert len({b["sha256"] for b in builds.values()}) == len(builds)             # 다른 OS 의 값을 베껴 둔 것이 없다
    assert re.fullmatch(r"https://huggingface\.co/[\w.-]+/[\w.-]+/resolve/[0-9a-f]{40}/" + re.escape(m["model"]["file"]), m["model"]["url"])
    assert re.fullmatch(r"[0-9a-f]{64}", m["model"]["sha256"]) and m["model"]["bytes"] > 1_000_000_000


def test_unsupported_when_no_build_or_no_url(local):
    L = local.L
    m = json.loads(json.dumps(local.manifest))
    m["server"]["builds"] = {}
    local.write(m)
    assert L.status()["state"] == "unsupported" and L.status()["message"] == L.TEXT["no_build"]
    with pytest.raises(L.LocalError):
        L.start_download()
    m = json.loads(json.dumps(local.manifest))
    m["model"]["url"] = ""
    local.write(m)
    assert L.status()["message"] == L.TEXT["no_url"]
    m["model"]["url"] = "ftp://example.invalid/model.gguf"       # https(또는 127.0.0.1 의 http)만 받는다
    local.write(m)
    assert _download(local)["error"] == L.TEXT["no_url"]


def test_cancel_keeps_part_for_next_time(local):
    L = local.L
    gate = threading.Event()
    real = L._sha256

    def slow(path, total):                                      # 지문 계산에서 멈춰 세운다 — 그 사이 취소
        gate.wait(5)
        return real(path, total)

    L._sha256, keep = slow, L._sha256
    try:
        L.start_download()
        assert _wait(lambda: L.status().get("progress", {}).get("what") in ("server", "verify", "model"))
        L._dl["cancel"].set()
        gate.set()
        assert _wait(lambda: not L._downloading())
    finally:
        L._sha256 = keep
    st = L.status()
    assert st["state"] == "absent" and "error" not in st         # 취소는 오류가 아니다
    assert _download(local)["state"] == "ready"


# ---------------------------------------------------------------- llama-server 띄우기

@pytest.fixture
def served(local, tmp_path, monkeypatch):
    """모델·서버가 '준비된' 상태 + llama-server 자리에 가짜 서버."""
    script = tmp_path / "fake_llama_server.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    model = tmp_path / "m.gguf"
    model.write_bytes(b"gguf")
    seen = tmp_path / "seen.json"
    monkeypatch.setenv("F9_MODEL_FILE", str(model))
    monkeypatch.setenv("F9_LLAMA_SERVER", str(script))
    monkeypatch.setenv("FAKE_SEEN", str(seen))
    real = local.L.server_args
    monkeypatch.setattr(local.L, "server_args", lambda exe, m, port: [sys.executable, *real(exe, m, port)])
    local.seen = seen
    return local


def test_server_args_are_the_ones_the_model_was_scored_with(local, tmp_path, monkeypatch):
    args = local.L.server_args(tmp_path / "llama-server.exe", tmp_path / "m.gguf", 4321)
    assert args[:7] == [str(tmp_path / "llama-server.exe"), "-m", str(tmp_path / "m.gguf"), "--host", "127.0.0.1", "--port", "4321"]
    assert args[args.index("--reasoning") + 1] == "off"         # 프롬프트 끝의 빈 생각 블록 — 학습·재채점과 같게
    assert args[args.index("-c") + 1] == "8192" and args[args.index("--sleep-idle-seconds") + 1] == "600"
    assert "--api-key" not in args and "-t" not in args         # 키는 환경변수로 · 스레드는 llama-server 기본값
    monkeypatch.setenv("F9_LLAMA_THREADS", "4")
    monkeypatch.setenv("F9_LLAMA_IDLE", "0")
    args = local.L.server_args(tmp_path / "x", tmp_path / "m.gguf", 1)
    assert args[args.index("-t") + 1] == "4" and "--sleep-idle-seconds" not in args


def test_ensure_running_starts_once_and_complete_goes_through_it(served):
    from chat import llm
    L = served.L
    assert L.status()["state"] == "ready"
    base, key = L.ensure_running()
    assert base.startswith("http://127.0.0.1:") and base.endswith("/v1") and len(key) >= 24
    assert L.status()["state"] == "running"
    proc = L._srv["proc"]
    assert L.ensure_running() == (base, key) and L._srv["proc"] is proc      # 떠 있으면 다시 띄우지 않는다
    if sys.platform == "win32":
        assert L._srv["job"]                                                  # 사이드카가 죽으면 같이 끝나게 묶였다
    got = llm.complete([{"role": "system", "content": "s"}, {"role": "user", "content": "학사일정 열어줘"}], [{"type": "function"}])
    assert json.loads(got["tool_calls"][0]["function"]["arguments"]) == {"route": "/academic"}
    sent = json.loads(served.seen.read_text(encoding="utf-8"))
    assert sent["body"]["model"] == "univus-f9" and sent["body"]["messages"][1]["content"] == "학사일정 열어줘"
    assert "--reasoning" in sent["argv"] and key not in " ".join(sent["argv"])
    L.stop()
    assert proc.poll() is not None and L.status()["state"] == "ready"
    base2, key2 = L.ensure_running()                                          # 끈 뒤에는 새로 띄운다 (새 키)
    assert key2 != key and L._srv["proc"] is not proc


def test_kill_stale_only_ends_our_server(local, monkeypatch):
    """맥 — 앱이 강제로 끝난 뒤 남은 llama-server 를 켤 때 끈다. 번호가 다른 프로그램에 넘어갔으면 건드리지 않는다."""
    import osenv
    from chat import api
    L = local.L
    pidfile = local.dir / "server.pid"
    killed, path = [], {"now": ""}
    monkeypatch.setattr(L.sys, "platform", "darwin")
    monkeypatch.setattr(L.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr(osenv, "process_path", lambda pid: path["now"])

    def launch(now, text="4321"):
        local.dir.mkdir(parents=True, exist_ok=True)
        pidfile.write_text(text, encoding="utf-8")
        path["now"] = now
        api.on_launch()
        assert not pidfile.exists()

    launch("/Users/me/Library/Application Support/kr.univus.desktop/data/F9_Chat_agent/data/llm/server/b1/llama-b1/llama-server")
    assert killed == [(4321, 15)]
    launch("/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder")
    launch("")                                                                # 이미 끝난 프로세스
    launch(None)                                                              # ps 를 못 부름 — 모르는 것은 끄지 않는다
    launch("/x/llama-server", text="깨진 파일")
    assert killed == [(4321, 15)]
    api.on_launch()                                                           # 남은 것이 없으면 아무 일도 없다


def test_chat_turn_through_local_server(served, world):
    c = client(world.deps())                                    # Deps.chat 을 주지 않는다 → llm.complete → 내장 모델
    r = c.post("/api/chat", json={"text": "학사일정 열어줘"})
    assert r.status_code == 200
    m = r.json()["messages"][1]
    assert m["text"] == "학사일정 화면으로 이동할게요" and m["link"] == {"label": "학사일정 열기", "href": "/academic"}
    st = c.get("/api/chat/status").json()
    assert st["llmConfigured"] is True and st["local"]["state"] == "running" and st["model"] == "test-model"


def test_start_failure_says_what_to_do_and_logs_why(served, world, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_FAIL", "1")
    c = client(world.deps())
    r = c.post("/api/chat", json={"text": "안녕"})
    assert r.status_code == 502
    assert r.json()["detail"] == "대화 모델을 시작하지 못했습니다 — 메모리가 모자라면 그렇습니다. 쓰지 않는 프로그램을 닫고 다시 보내 주세요"
    assert "failed to load model" in capsys.readouterr().err         # 영어 로그(폴더 이름이 들어 있다)는 화면이 아니라 backend.log 로
    assert served.L._srv["proc"] is None
    assert c.get("/api/chat/model").json()["error"] == r.json()["detail"]


@pytest.mark.parametrize("mode", ["err500", "hang"])
def test_a_stuck_model_server_is_replaced_on_the_next_question(served, world, monkeypatch, mode):
    """프로세스는 살아 있는데 답을 못 한다 — 예전에는 앱을 다시 켤 때까지 '잠시 뒤 다시 보내 주세요'만 되풀이했다."""
    monkeypatch.setattr(served.C, "LOCAL_LLM_TIMEOUT", 1.0)
    monkeypatch.setenv("FAKE_MODE", mode)
    c = client(world.deps())
    r = c.post("/api/chat", json={"text": "안녕"})
    assert r.status_code == 502 and r.json()["detail"] == "대화 모델이 응답하지 않습니다 — 잠시 뒤 다시 보내 주세요"
    monkeypatch.setenv("FAKE_MODE", "")                              # 새로 뜬 것은 멀쩡하다
    monkeypatch.setattr(served.C, "LOCAL_LLM_TIMEOUT", 20.0)
    r = c.post("/api/chat", json={"text": "학사일정 열어줘"})
    assert r.status_code == 200 and r.json()["messages"][1]["link"]["href"] == "/academic"


def test_only_the_server_that_failed_is_stopped(served):
    L = served.L
    base, _ = L.ensure_running()
    L.drop("http://127.0.0.1:1/v1")                                  # 늦게 끝난 예전 요청 — 그 사이 새로 띄운 것은 그대로
    assert L._srv["proc"] is not None and L._srv["proc"].poll() is None
    L.drop(base)
    assert L._srv["proc"] is None


def test_quitting_in_the_middle_of_an_answer_ends_the_model_server(served, monkeypatch):
    from chat import llm
    L = served.L
    monkeypatch.setenv("FAKE_MODE", "hang")
    base, _ = L.ensure_running()
    proc, got = L._srv["proc"], []

    def ask():
        try:
            llm.complete([{"role": "user", "content": "안녕"}], [])
        except llm.LLMError as e:
            got.append(e)
    t = threading.Thread(target=ask, daemon=True)
    t.start()
    assert _wait(lambda: served.seen.exists())
    L.shutdown()
    t.join(10)
    assert not t.is_alive() and got and proc.poll() is not None      # 답을 기다리던 요청도 바로 끝난다
    with pytest.raises(L.LocalError):
        L.ensure_running()                                           # 끝나는 중에 다시 띄우지 않는다


def test_a_system_proxy_does_not_hide_the_model_on_this_pc(served, world, monkeypatch):
    for k in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(k, "http://127.0.0.1:1")                  # 손으로 켠 프록시 — 여기에는 아무도 없다
    for k in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(served.L, "START_TIMEOUT", 60.0)
    r = client(world.deps()).post("/api/chat", json={"text": "학사일정 열어줘"})
    assert r.status_code == 200 and r.json()["messages"][1]["link"]["href"] == "/academic"


# ---------------------------------------------------------------- API — 내려받기 전

def test_api_before_download(local, world):
    c = client(world.deps())
    st = c.get("/api/chat/status").json()
    assert st == {"available": True, "llmConfigured": False, "model": "test-model",
                  "local": {"model": {"name": "test-model", "bytes": len(local.model)}, "state": "absent"},
                  **EXT_OFF}                                  # 외부 AI 는 동의 전 — 내장 모델이 없다고 대신 켜지지 않는다
    r = c.post("/api/chat", json={"text": "내일 일정 뭐 있어?"})
    assert r.status_code == 503 and r.json()["detail"] == local.L.TEXT["absent"]
    assert c.get("/api/chat/messages").json()["messages"][0]["text"] == "내일 일정 뭐 있어?"     # 사용자 문장은 남는다
    r = c.post("/api/chat/model/download")
    assert r.status_code == 200 and r.json()["state"] in ("downloading", "ready")
    assert _wait(lambda: c.get("/api/chat/model").json()["state"] == "ready")
    assert c.get("/api/chat/status").json()["llmConfigured"] is True
    assert c.post("/api/chat/model/cancel").json()["state"] == "ready"


def test_api_model_routes_when_not_local(make, monkeypatch):
    c = make(Script(call("get_graduation")))                    # conftest: F9_LOCAL_LLM=off
    assert c.get("/api/chat/model").json() == {"state": "off"}
    assert c.post("/api/chat/model/download").status_code == 409
    assert c.post("/api/chat/model/cancel").json() == {"state": "off"}
    assert "local" not in c.get("/api/chat/status").json()
