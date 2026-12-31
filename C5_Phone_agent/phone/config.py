"""C5 휴대폰 — 설정 (서버 주소 · 기간 · 시각 · 파일 자리).

표준 라이브러리만 쓴다(라우터만 fastapi). 이 폴더가 쓰는 것은 data/phone.json(동의 · 고른 것 · 연결한 휴대폰 · 마지막으로 올린 때)과
서버가 이 PC 를 알아보는 열쇠 하나뿐이다. 열쇠는 파일에 그대로 두지 않는다(vault.py).
"""
from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent             # C5_Phone_agent/
DATA_DIR = Path(os.environ.get("C5_DATA_DIR") or ROOT / "data")
STATE = DATA_DIR / "phone.json"

# 유니버스 서버 — server/wrangler.jsonc 의 PUBLIC_URL 과 같아야 한다. 시험할 때는 내 PC 에 띄운 서버로 바꾼다.
SERVER = (os.environ.get("UNIVUS_SERVER_URL") or "https://univ-us-server.aim-output.workers.dev").rstrip("/")
TIMEOUT = 10                                              # 초

CONSENT_VERSION = "2026-12-31"                            # 동의 화면의 글 — 올리는 것이 늘면 바꾼다. 그러면 다시 묻는다

# ── 어떤 자료를 올리나 (picks.py) ──
STUDY_DAYS = 14                                           # 시험 공부 분량은 이만큼 앞까지
MARKED = timedelta(days=120)                              # 신청 · 지원 상태를 적어 둔 것은 이만큼 지나도 보인다
MAX_ROWS = 150                                            # 대외활동
MAX_POSTS = 100                                           # e클래스 글
TEXT_MAX, URL_MAX = 200, 500                              # 글자
MAX_DATA = 128 * 1024                                     # 바이트 — 한 종류. 서버는 이보다 넉넉히 받는다 (server/src/picks.ts)

# ── 어떤 알림을 올리나 (서버도 같은 한도로 받는다 — server/src/routes/phones.ts) ──
KEEP = timedelta(days=30)                                 # 지난 알림
AHEAD = timedelta(days=60)                                # 앞으로 울릴 알림
BRIEFING_AHEAD = timedelta(days=7)                        # 미리 만든 브리핑
GRACE = timedelta(minutes=15)                             # 울릴 때가 됐는데 아직 PC 의 알림 센터에 없는 것도 이만큼은 그대로 둔다
MAX_ITEMS = 600
TITLE_MAX, BODY_MAX, ID_MAX = 120, 300, 200               # 글자

# ── 언제 울리나 ──
FRESH = timedelta(hours=12)                               # 이만큼 지나면 울리지 않는다 — 목록에만 남는다
QUIET_FROM, QUIET_TO = 22, 8                              # 밤에 들어온 새 소식은 아침 8시에
OPPORTUNITY_HOUR = 9                                      # 장학 · 대외활동 마감 알림 (F11 · F12 config.ALERT_TIME)
BRIEFING_DELAY = timedelta(minutes=10)                    # 미리 만든 브리핑은 이만큼 늦게 — 켜 둔 PC 가 새로 만들 시간을 준다

# ── 언제 맞추나 ──
EVERY = 50                                                # 초 — 화면이 1분마다 부르는 김에 한 번
RETRY = 120                                               # 초 — 연결하지 못했을 때
STILL = timedelta(minutes=30)                             # 바뀐 것이 없어도 이만큼마다 '그대로'라고 알린다
