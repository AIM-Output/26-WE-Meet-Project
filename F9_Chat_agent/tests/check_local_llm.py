"""내장 모델을 **실제 파일로** 한 번 돌려 본다 — 지금 이 OS 에서 정말 되는지. pytest 가 모으지 않는다(이름이 test_ 로 시작하지 않는다).

    python tests/check_local_llm.py          llama-server 공식 묶음(약 20MB) + 시험용 아주 작은 모델(1.2MB)
                                             내려받기 → 지문 확인 → 압축 풀기 → 띄우기 → 답 하나 → 끄기 → 남은 것 정리
    python tests/check_local_llm.py --full   진짜 대화 모델(약 2.7GB)까지 받아 "내일 오후 3시에 팀 회의 잡아줘" → 일정 등록 미리보기
    --data <폴더>   받은 파일을 둘 자리 (기본은 임시 폴더 — 끝나면 지운다). 다시 돌리면 받아 둔 것을 쓴다
    --server-args "…"   llama-server 에 덧붙일 옵션 (예: GPU 가 없는 자동 검사 기계에서 "--device none")

언제 돌리나 — chat/local_llm.json 의 버전·주소를 바꿨을 때, 새 OS 를 넣었을 때. 맥은 .github/workflows/macos.yml 이 돌린다(팀에 맥이 없다).
앱의 코드(chat/local_llm.py · llm.py · service.py)를 그대로 부른다 — 여기서 따로 만든 길은 없다.
사용자 데이터는 쓰지 않는다: 빈 폴더에서 시작하고, 대화도 그 폴더의 새 DB 에 남는다.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

# llama.cpp 팀이 시험용으로 올려 둔 장난감 모델 — 커밋에 고정. 말이 되는 답은 하지 않는다(떠서 답이 오는지만 본다)
TINY = {"name": "stories260K", "file": "stories260K-f32.gguf", "bytes": 1185376,
        "url": "https://huggingface.co/ggml-org/test-model-stories260K/resolve/479896ec924af6d40fd419ab8f4d1eb2101de00d/stories260K-f32.gguf",
        "sha256": "270cba1bd5109f42d03350f60406024560464db173c0e387d91f0426d3bd256d"}
ASK = "내일 오후 3시에 팀 회의 잡아줘"
T0 = time.monotonic()


def say(text: str) -> None:
    print(f"[{time.monotonic() - T0:6.1f}초] {text}", flush=True)


def wait_download(L, limit: float) -> dict:
    end, shown = time.monotonic() + limit, ""
    while time.monotonic() < end:
        st = L.status()
        if st["state"] != "downloading":
            return st
        p = st["progress"]
        now = f"{p['what']} {p['done'] * 10 // p['total'] * 10 if p['total'] else 0}%"
        if now != shown:
            say(f"  받는 중 — {now}")
            shown = now
        time.sleep(0.3)
    raise SystemExit("내려받기가 시간 안에 끝나지 않았습니다")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--data", default="")
    ap.add_argument("--server-args", default="")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    root = Path(a.data) if a.data else Path(tempfile.mkdtemp(prefix="f9check_"))
    # 앱 데이터 폴더처럼 길고, 공백과 한글이 든 자리에서 — 사용자 이름이 한글인 PC · 맥의 'Application Support'
    data = root / "Application Support" / "유니버스 사용자" / "F9_Chat_agent" / "data"
    for k in list(os.environ):
        if k.startswith(("F9_", "LLM_MAIN_")):
            del os.environ[k]
    os.environ["F9_DATA_DIR"] = str(data)
    for k in ("F9_LLM_BASE_URL", "F9_LLM_API_KEY", "F9_LLM_MODEL", "LLM_MAIN_BASE_URL", "LLM_MAIN_API_KEY", "LLM_MAIN_MODEL",
              "F9_LLM", "F9_LOCAL_LLM", "F9_MODEL_FILE", "F9_LLAMA_SERVER", "F9_MODEL_URL"):
        os.environ[k] = ""                               # 저장소의 .env 를 따라가지 않게 (빈 값도 '정한 것'이다)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from chat import api, llm, service, store
    from chat import local_llm as L

    m = json.loads(L.MANIFEST_FILE.read_text(encoding="utf-8"))
    if not a.full:
        m["model"] = TINY
    m["args"] = [*m.get("args", []), *shlex.split(a.server_args)]
    data.mkdir(parents=True, exist_ok=True)
    mf = data.parent / "check_local_llm.json"
    mf.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    L.MANIFEST_FILE = mf
    L.manifest.cache_clear()

    ok = False
    try:
        say(f"{L.platform_key()} · llama-server {m['server']['version']} · 모델 {m['model']['file']}")
        assert L.blocker() is None, L.blocker()
        L.start_download()
        st = wait_download(L, 3600 if a.full else 600)
        assert st["state"] == "ready", st
        exe = L.server_exe()
        say(f"받아서 풀었습니다 — {exe}")

        L.ensure_running()
        say("llama-server 가 떴습니다")
        if a.full:
            with store.connect() as con:
                out = service.turn(con, api.configure(None), ASK)
                want = (service.now_of(api.configure(None)) + timedelta(days=1)).strftime("%Y-%m-%dT15:00")
            card = next((x for x in out["messages"] if x.get("role") == "preview"), None)
            say(f"'{ASK}' → {json.dumps(card or out, ensure_ascii=False)}")
            assert card and card["kind"] == "create" and str(card["start"]).startswith(want) and "회의" in card["title"], (want, out)
        else:
            got = llm.complete([{"role": "user", "content": "Once upon a time"}], [])
            say(f"답이 왔습니다 — {str(got.get('content') or '')[:60]!r}")
            assert isinstance(got.get("content"), str) and got["content"].strip()

        proc = L._srv["proc"]
        L.stop()
        assert proc.poll() is not None and not (L.base_dir() / "server.pid").exists()
        say("껐습니다")

        if sys.platform != "win32" and not a.full:       # 앱이 강제로 끝난 것처럼 — 쥐고 있던 것을 잊고, 켤 때 하는 정리를 부른다
            L.ensure_running()
            proc = L._srv["proc"]
            L._srv.update(proc=None, port=None, key=None)
            assert (L.base_dir() / "server.pid").read_text(encoding="utf-8").strip() == str(proc.pid)
            api.on_launch()
            assert proc.wait(timeout=15) is not None
            say("남아 있던 llama-server 를 켤 때 정리했습니다")
        ok = True
        return 0
    finally:
        if not ok:
            log = L.base_dir() / "server.log"
            if log.is_file():
                print("---- server.log\n" + "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]), flush=True)
        L.stop()
        if not a.data:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
