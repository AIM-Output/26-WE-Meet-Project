"""대시보드에서 수집 띄우기 — `-m scholarship sync` 를 백그라운드로 실행하고 진행 상태를 알려 준다. 표준 라이브러리만.

수집은 자식 프로세스(지금 도는 python / 묶인 앱 실행 파일 — osenv.module_cmd)에서 돈다.
새 예약 작업(작업 스케줄러·launchd)은 만들지 않는다 — 앱이 떠 있는 동안 06:00·18:00 이 지나면 /api/status 가
maybe_autosync 로 한 번 띄우고, 앱이 꺼져 있었으면 켜졌을 때 따라잡는다 (트레이에 숨어 있어도 돈다).
접속하지 못한 원천은 30분 뒤에 다시 읽고, 소속을 바꾸거나 새로 켠 원천은 다음 주기를 기다리지 않고 바로 읽는다 (plan).
"""
from __future__ import annotations

import json
import subprocess
import threading
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from . import config as C

_lock = threading.Lock()
# 수집을 부른 까닭 — 명령줄(__main__ --by)이 받는 값. 여기 없는 말로 부르면 자식이 뜨자마자 죽는다(코드 2)
BY = ("manual", "button", "schedule", "catchup", "retry", "profile")
_state: dict[str, Any] = {"running": False, "started_at": None, "finished_at": None, "exit_code": None, "by": None}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _read_json(path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sync_state() -> dict:
    """{running, started_at, finished_at, exit_code, by, results}"""
    with _lock:
        mine = dict(_state)
    if mine["running"]:
        return {**mine, "results": None}
    lock = _read_json(C.LOCK_FILE)
    if isinstance(lock, dict) and isinstance(lock.get("pid"), int) and C.pid_alive(lock["pid"]):
        return {"running": True, "started_at": lock.get("started_at"), "finished_at": None, "exit_code": None,
                "by": "external", "results": None}
    last = _read_json(C.LAST_RUN_FILE)
    if isinstance(last, dict) and (last.get("started_at") or "") >= (mine["started_at"] or ""):
        return {"running": False, "started_at": last.get("started_at"), "finished_at": last.get("finished_at"),
                "exit_code": last.get("exit_code"), "by": last.get("by"), "results": last.get("sources"),
                "offline": bool(last.get("offline")), "aborted": bool(last.get("aborted"))}
    return {**mine, "results": None}


def last_full() -> Optional[str]:
    """켜진 원천을 모두 읽은 마지막 수집의 시각 — 한두 곳만 읽은 것(다시 시도 · 방금 켠 원천)은 치지 않는다."""
    last = _read_json(C.LAST_RUN_FILE)
    return (last.get("full_started_at") or last.get("started_at")) if isinstance(last, dict) else None


def _command(keys: Optional[list[str]], profile: Optional[dict], by: str) -> list[str]:
    extra = ["--by", by]
    p = profile or {}
    for flag, key in (("--college", "college"), ("--dept", "department"), ("--major", "major")):
        if p.get(key):
            extra += [flag, str(p[key])]
    for k in keys or []:
        extra += ["--source", k]
    return C.module_cmd("scholarship", "sync", *extra)


def _run(cmd: list[str]) -> None:
    try:
        code = C.run_group(cmd, C.SYNC_TIMEOUT_MIN * 60, cwd=str(C.ROOT), creationflags=NO_WINDOW)   # 시간 초과·앱 종료 때 그룹째 끈다
    except subprocess.TimeoutExpired:
        code = -1
    except Exception:                                    # noqa: BLE001 — 띄우지 못함 — 이유는 sync.log 에
        code = -2
    with _lock:
        _state.update(running=False, finished_at=datetime.now().isoformat(timespec="seconds"), exit_code=code)


def start_sync(keys: Optional[list[str]] = None, profile: Optional[dict] = None, by: str = "button") -> dict:
    st = sync_state()
    if st["running"]:
        return {**st, "already_running": True}
    with _lock:
        if _state["running"]:
            return {**dict(_state), "already_running": True}
        _state.update(running=True, started_at=datetime.now().isoformat(timespec="seconds"), finished_at=None,
                      exit_code=None, by=by)
    threading.Thread(target=_run, args=(_command(keys, profile, by),), daemon=True).start()
    return sync_state()


def last_slot(now: datetime) -> datetime:
    """가장 최근에 지난 수집 시각(06:00·18:00)."""
    cands = []
    for day in (now.date(), now.date() - timedelta(days=1)):
        for s in C.SYNC_SLOTS:
            h, m = (int(x) for x in s.split(":"))
            t = datetime.combine(day, datetime.min.time()).replace(hour=h, minute=m)
            if t <= now:
                cands.append(t)
    return max(cands)


_tries: dict[str, Any] = {"slot": None, "n": 0}          # 이번 주기에 접속 문제로 다시 해 본 횟수
_asked: dict[str, str] = {}                              # 바로 읽어 달라고 한 원천 → 그때의 홈페이지 (fresh_sources — 같은 것을 두 번 부르지 않게)


def retry_sources(st: dict, tries: int, now: datetime) -> Optional[list[str]]:
    """접속 문제로 덜 된 수집에서 다시 읽을 원천 — [] 은 전부(끝까지 돌지 못해 결과가 없다), None 은 아직이거나 할 것 없음.
    예전에는 06시 수집이 인터넷이 없어 통째로 실패해도 18시까지 다시 하지 않았다 (2026-12-31). F12 도 이 규칙을 쓴다."""
    ended, offline = st.get("finished_at") or st.get("started_at"), st.get("offline")
    if st.get("exit_code") not in (2, 4, -1, -2) or not ended or (tries >= C.RETRY_MAX and not offline):
        return None
    wait = C.RETRY_AFTER_MIN * (min(4, 2 ** tries) if offline else 1)
    if now - datetime.fromisoformat(ended) < timedelta(minutes=wait):
        return None
    if st.get("aborted") or not st.get("results"):
        return []
    return [k for k, r in st["results"].items() if not r.get("ok") and r.get("reason") == "접속 실패"] or None


def plan(now: datetime) -> tuple[Optional[str], Optional[list[str]]]:
    """지금 띄울 자동 수집 → (까닭, 원천 — None 이면 전부). 까닭: 'schedule'(제때) · 'catchup'(놓친 주기) · 'retry'(접속 실패) · None."""
    st = sync_state()
    if st["running"]:
        return None, None
    slot = last_slot(now)
    full = last_full() or st.get("started_at")
    if st.get("results") is None and (st.get("started_at") or "") > (full or ""):
        full = st["started_at"]                          # 이 앱이 띄운 것이 끝까지 돌지 못했다(시간 초과 · 띄우지 못함)
    if full and datetime.fromisoformat(full) >= slot:
        keys = retry_sources(st, _tries["n"] if _tries["slot"] == slot else 0, now)
        return ("retry", keys or None) if keys is not None else (None, None)
    started = st.get("started_at")
    if started and st.get("exit_code") not in (0, 2, None) and datetime.fromisoformat(started) > now - timedelta(minutes=30):
        return None, None                                # 방금 실패했다 — 30분 뒤에 다시
    return ("schedule" if now - slot < timedelta(minutes=30) else "catchup"), None


def due(now: Optional[datetime] = None) -> Optional[str]:
    return plan(now or datetime.now())[0]


def fresh_sources(rows: list[dict], srows: dict, homepage_of: Callable[[dict], Optional[str]], asked: dict[str, str]) -> list[str]:
    """바로 읽을 원천 — 켜져 있는데 아직 한 번도 안 읽었거나, 소속이 바뀌어 다른 홈페이지를 봐야 하는 내 단과대학·학과.
    예전에는 학과를 바꾸면 다음 06·18시까지 새 학과 공지가 비어 있었다 (2026-12-31). F12 도 이 규칙을 쓴다."""
    out = []
    for r in rows:
        s, mine = srows.get(r["key"]), r["kind"] == "profile_board"
        want = homepage_of(r) if mine else "-"
        if want is None or asked.get(r["key"]) == want:  # 읽을 홈페이지가 없다 · 이미 불렀다
            continue
        seen = None
        if s is not None and s["last_run_at"]:
            seen = (json.loads(s["discovered"] or "{}") or {}).get("homepage") if mine else "-"
        if seen != want:
            asked[r["key"]] = want
            out.append(r["key"])
    return out


def maybe_autosync(profile: Optional[dict], now: Optional[datetime] = None,
                   fresh: Optional[Callable[[dict[str, str]], list[str]]] = None) -> Optional[dict]:
    """1분마다 불린다. fresh = 바로 읽을 원천을 고르는 함수(service.fresh_sources) — 정해진 때의 수집이 없을 때만 본다."""
    now = now or datetime.now()
    by, keys = plan(now)
    if by == "retry":
        slot = last_slot(now)
        _tries.update(slot=slot, n=_tries["n"] + 1 if _tries["slot"] == slot else 1)
    elif by is None and fresh is not None and last_full() and not sync_state()["running"]:
        keys = fresh(_asked)
        by = "profile" if keys else None
    return start_sync(keys, profile, by) if by else None


def last_log_lines(n: int = 15) -> list[str]:
    try:
        lines = C.LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [l for l in lines if l.strip()][-n:]
