"""F16 팀플 — 설정 (서버 주소 · 한도 · 파일 자리).

표준 라이브러리만 쓴다(라우터만 fastapi). 이 폴더가 쓰는 것은 data/team.json(동의 · 내 이름표 · 들어 있는 방의 사본)과
서버가 이 PC 를 알아보는 열쇠 하나뿐이다. 열쇠는 파일에 그대로 두지 않는다(vault.py).
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent             # F16_Team_agent/
DATA_DIR = Path(os.environ.get("F16_DATA_DIR") or ROOT / "data")
STATE = DATA_DIR / "team.json"

# 유니버스 서버 — server/wrangler.jsonc 의 PUBLIC_URL 과 같아야 한다. 시험할 때는 내 PC 에 띄운 서버로 바꾼다.
SERVER = (os.environ.get("UNIVUS_SERVER_URL") or "https://univ-us-server.aim-output.workers.dev").rstrip("/")
TIMEOUT = 10                                              # 초

CONSENT_VERSION = "2026-12-31"                            # 동의 화면의 글 — 올리는 것이 늘면 바꾼다. 그러면 다시 묻는다

# ── 방 (서버도 같은 한도로 받는다 — server/src/routes/rooms.ts) ──
STEP = 30                                                 # 분 — 한 칸
MAX_DATES = 14                                            # 후보 날짜
MAX_MEMBERS = 20                                          # 한 방의 사람
MAX_ROOMS = 20                                            # 한 사람이 들어 있을 수 있는 방
AHEAD_DAYS = 120                                          # 후보 날짜는 오늘부터 이만큼 앞까지
MAX_LENGTH = 8 * 60                                       # 분 — 만날 길이
ROOM_NAME_MAX, NAME_MAX, DEPT_MAX, SID_MAX, PLACE_MAX, NOTE_MAX = 40, 20, 30, 12, 60, 200   # 글자
CODE_LENGTH = 8

# ── 추천 ──
TOP = 5                                                   # 추천 시간은 이만큼까지

# ── 언제 확인하나 ──
EVERY = 300                                               # 초 — 들어 있는 방이 있을 때만, 화면이 1분마다 부르는 김에
RETRY = 120                                               # 초 — 연결하지 못했을 때
