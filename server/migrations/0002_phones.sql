-- 휴대폰 알림 (요구사항정의서 C5) — 연결한 휴대폰 · 연결 코드 · 알림 목록
--
-- 여기부터는 개인 데이터가 서버에 있다(2026-12-30, 전역 결정 G5 개정) — 알림의 제목과 내용에 과제 이름 · 과목 이름이 들어간다.
-- 그래서 정해진 때에 지운다: 알림은 30일, 연결 코드는 5분, 마지막 휴대폰을 끊으면 알림 전부 (src/notices.ts purge).
-- 시각은 전부 UTC ISO 8601 문자열(2026-11-16T03:00:00.000Z) — 글자 순서가 곧 시간 순서라 그대로 견준다.

-- PC 가 알림 목록을 마지막으로 확인해 준 때 — 휴대폰 화면의 '마지막으로 받은 때'
ALTER TABLE users ADD COLUMN notices_at TEXT;

-- 연결된 휴대폰. 휴대폰의 쿠키 값은 서버에 두지 않고 SHA-256 만 둔다.
-- push_* 는 휴대폰에서 '알림 켜기'를 눌렀을 때 브라우저가 준 받을 주소와 열쇠다. 비어 있으면 화면으로만 본다.
CREATE TABLE phones (
  id             TEXT PRIMARY KEY,
  user_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash     TEXT NOT NULL UNIQUE,
  name           TEXT NOT NULL,
  linked_at      TEXT NOT NULL,
  last_seen_at   TEXT NOT NULL,
  push_endpoint  TEXT,
  push_p256dh    TEXT,
  push_auth      TEXT
);

CREATE INDEX idx_phones_user ON phones(user_id);

-- 연결 코드 — PC 한 대에 하나. 새로 만들면 앞의 것은 못 쓴다.
-- 휴대폰이 코드를 쓰면(한 번만 된다) claim_* 이 채워지고, PC 에서 허용해야 phones 로 옮겨 간다.
CREATE TABLE phone_codes (
  user_id           TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  code_hash         TEXT NOT NULL UNIQUE,
  expires_at        TEXT NOT NULL,
  claim_token_hash  TEXT,
  claim_name        TEXT,
  claim_check       TEXT
);

CREATE INDEX idx_phone_codes_claim ON phone_codes(claim_token_hash) WHERE claim_token_hash IS NOT NULL;

-- 알림 목록 — PC 의 알림 센터와 같은 것 + 앞으로 울릴 것. id 도 PC 가 쓰는 것 그대로다.
--   at          목록에 보이는 시각
--   ring_at     휴대폰을 울릴 시각 (NULL 이면 목록에만 보인다)
--   ring_until  이때가 지나면 울리지 않는다 (예: 이미 지난 마감)
--   rang_at     마지막으로 울린 ring_at — ring_at 이 이 값과 다르면 아직 안 울린 것이다
--   due_at      보낼 차례. 보냈거나 보낼 것이 없으면 NULL — 1분마다 이 칸만 찾는다
--   retry_to    휴대폰 몇 대에만 실패했을 때 다시 보낼 곳 (JSON 배열, NULL 이면 전부)
CREATE TABLE notices (
  user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  id          TEXT NOT NULL,
  kind        TEXT NOT NULL,
  title       TEXT NOT NULL,
  body        TEXT NOT NULL,
  at          TEXT NOT NULL,
  ring_at     TEXT,
  ring_until  TEXT,
  rang_at     TEXT,
  due_at      TEXT,
  tries       INTEGER NOT NULL DEFAULT 0,
  retry_to    TEXT,
  PRIMARY KEY (user_id, id)
) WITHOUT ROWID;

CREATE INDEX idx_notices_due ON notices(due_at) WHERE due_at IS NOT NULL;
