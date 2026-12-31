-- 휴대폰에서 볼 것 고르기 (요구사항정의서 C5) — PC 의 설정에서 고른 종류만 서버에 둔다
--
-- 고른 종류마다 한 줄이다. 줄이 있으면 고른 것이고, 없으면 그 종류의 자료도 알림도 받지 않는다.
-- 고르기를 끄면 줄과 함께 자료가 바로 사라진다. 자료는 PC 가 만든 JSON 그대로이고, 서버는 속을 보지 않는다.
CREATE TABLE phone_picks (
  user_id  TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  pick     TEXT NOT NULL,
  body     TEXT,               -- NULL 이면 아직 오지 않았거나, 알림만 있는 종류(브리핑)다
  at       TEXT,               -- PC 가 이 자료를 마지막으로 보낸 때
  PRIMARY KEY (user_id, pick)
);

-- 알림도 저마다 어느 종류의 것인지 적는다 — 고르기를 끄면 그 종류의 알림까지 지운다
ALTER TABLE notices ADD COLUMN pick TEXT NOT NULL DEFAULT '';
