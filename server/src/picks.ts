import { ApiError } from './lib/errors';
import type { JsonObject } from './lib/validate';

// 휴대폰에서 볼 것 (요구사항정의서 C5) — 사용자가 PC 에서 고른 종류와 그 자료.
//   고른 종류마다 phone_picks 에 한 줄이 있다. 줄이 없는 종류는 자료도 알림도 받아 두지 않고, 고르기를 끄면 그 자리에서 지운다.
//   자료의 속은 보지 않는다 — PC(C5_Phone_agent/phone/picks.py)가 만들고 휴대폰 화면(public/m/views.js)이 읽는다.

const NAME = /^[a-z]{1,20}$/;
const MAX_PICKS = 12;
/** 종류 하나의 자료 크기(바이트) — PC 는 이보다 훨씬 작게 만든다 (config.py MAX_DATA) */
const MAX_BODY = 256 * 1024;
const bytes = (json: string) => new TextEncoder().encode(json).length;

export function readPicks(value: unknown): string[] {
  if (!Array.isArray(value) || value.length > MAX_PICKS || !value.every((p) => typeof p === 'string' && NAME.test(p))) {
    throw new ApiError(400, 'invalid_field', 'picks: 고른 종류의 목록이어야 합니다');
  }
  return value as string[];
}

/** { 종류: 자료 } → [종류, JSON]. 고르지 않은 종류는 받지 않는다. */
export function readData(value: unknown, picks: string[]): [string, string][] {
  if (value == null) return [];
  if (typeof value !== 'object' || Array.isArray(value)) throw new ApiError(400, 'invalid_field', 'data: 객체여야 합니다');
  return Object.entries(value as JsonObject)
    .filter(([pick]) => picks.includes(pick))
    .map(([pick, body]) => {
      const json = JSON.stringify(body);
      if (bytes(json) > MAX_BODY) throw new ApiError(400, 'invalid_field', `data.${pick}: 너무 큽니다`);
      return [pick, json];
    });
}

/** 고른 것을 `picks` 로 맞추고, 온 자료를 적는다. */
export function writePicks(db: D1Database, userId: string, picks: string[], data: [string, string][], now: string): D1PreparedStatement[] {
  const list = JSON.stringify(picks);
  return [
    db.prepare('DELETE FROM phone_picks WHERE user_id = ?1 AND pick NOT IN (SELECT value FROM json_each(?2))').bind(userId, list),
    db
      .prepare('INSERT INTO phone_picks (user_id, pick) SELECT ?1, value FROM json_each(?2) WHERE true ON CONFLICT DO NOTHING')
      .bind(userId, list),
    ...data.map(([pick, json]) =>
      db.prepare('UPDATE phone_picks SET body = ?, at = ? WHERE user_id = ? AND pick = ?').bind(json, now, userId, pick),
    ),
  ];
}

/** 마지막 휴대폰까지 끊었으면 맡아 둔 것을 모두 지운다 — 볼 곳이 없는데 남겨 두지 않는다. */
export function dropOrphans(db: D1Database, userId: string): D1PreparedStatement[] {
  const alone = 'NOT EXISTS (SELECT 1 FROM phones WHERE user_id = ?1)';
  return [
    `DELETE FROM notices WHERE user_id = ?1 AND ${alone}`,
    `DELETE FROM phone_picks WHERE user_id = ?1 AND ${alone}`,
    `UPDATE users SET notices_at = NULL WHERE id = ?1 AND ${alone}`,
  ].map((sql) => db.prepare(sql).bind(userId));
}
