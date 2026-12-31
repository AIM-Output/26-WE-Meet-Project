-- 팀플 방 (요구사항정의서 F16) — 여럿이 만날 시간을 함께 정한다
--
-- 한 사람이 방을 만들어 초대 코드를 돌리고, 들어온 사람마다 되는 시간을 칠한다. 방장이 시간을 확정하면 저마다의 앱이 캘린더에 넣는다.
-- 서버에 두는 것: 방(이름 · 후보 날짜 · 시간대 · 확정한 시간과 장소) · 참여자의 이름표(이름 · 학과 · 학번, 이름만 꼭) · 되는 시간(0과 1).
-- 두지 않는 것: 일정 제목 · 과목 이름 — '내 일정으로 채우기'는 PC 안에서 계산해 0과 1만 올린다.
-- 정해진 때에 지운다: 방에서 나가면 그 사람의 줄을 바로, 방은 마지막 후보 날짜에서 14일 뒤(src/routes/rooms.ts purgeRooms).
-- 시각은 전부 UTC ISO 8601 문자열. 후보 날짜와 하루 안의 시각(분)은 한국 시각으로 사람이 고른 값 그대로다.

-- 2026-11-16 뼈대의 팀 표는 앱과 이어진 적이 없다 — 방으로 바꾼다
DROP TABLE IF EXISTS team_members;
DROP TABLE IF EXISTS teams;

CREATE TABLE rooms (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  host_id     TEXT NOT NULL REFERENCES users(id),
  code        TEXT NOT NULL UNIQUE,          -- 초대 코드 8자리. 아는 사람은 들어올 수 있다
  dates       TEXT NOT NULL,                 -- 후보 날짜 JSON ["2027-01-05", …] 이른 날부터
  day_from    INTEGER NOT NULL,              -- 하루 가운데 묻는 시간대 (분, 30분 단위)
  day_to      INTEGER NOT NULL,
  length      INTEGER NOT NULL,              -- 만날 길이 (분)
  confirmed   TEXT,                          -- 확정한 시간 JSON {date, start, length, place, note, at}. 아직이면 NULL
  rev         INTEGER NOT NULL DEFAULT 1,    -- 방 안의 무엇이든 바뀌면 1 오른다 — 앱이 이 숫자로 바뀌었는지 안다
  created_at  TEXT NOT NULL,
  expires_at  TEXT NOT NULL                  -- 이때가 지나면 지운다
);

CREATE INDEX idx_rooms_expires ON rooms(expires_at);
-- 방장 넘기기 · 익명 사용자를 지울 때 '방장인 방이 있는가'(외래 키 확인까지) — 없으면 방 표를 통째로 읽는다
CREATE INDEX idx_rooms_host ON rooms(host_id);

-- 참여자. id 는 방 안에서만 쓰는 번호다 — 다른 참여자에게 users.id 를 내보이지 않는다.
--   slots  되는 시간 JSON {"2027-01-05": "0011…"} — 날짜마다 30분 한 칸이 한 글자(1 = 됨). 아직 내지 않았으면 NULL
CREATE TABLE room_members (
  room_id      TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
  user_id      TEXT NOT NULL REFERENCES users(id),
  id           TEXT NOT NULL UNIQUE,
  name         TEXT NOT NULL,
  dept         TEXT NOT NULL DEFAULT '',
  sid          TEXT NOT NULL DEFAULT '',
  slots        TEXT,
  answered_at  TEXT,
  joined_at    TEXT NOT NULL,
  PRIMARY KEY (room_id, user_id)
);

-- '내가 들어 있는 방' 조회용
CREATE INDEX idx_room_members_user ON room_members(user_id);
