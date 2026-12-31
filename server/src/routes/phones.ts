import { Hono } from 'hono';
import type { AppEnv } from '../env';
import { requireUser } from '../lib/auth';
import { newPhoneCode, nowIso, sha256Hex } from '../lib/crypto';
import { ApiError } from '../lib/errors';
import { readJson, text, type JsonObject } from '../lib/validate';
import { ringDue, ringTest, writeNotices, type Notice } from '../notices';
import { dropOrphans, readData, readPicks, writePicks } from '../picks';

// PC 앱이 부르는 쪽 (요구사항정의서 C5) — 휴대폰 연결 허용 · 끊기 · 고른 자료와 알림 올리기. 휴대폰이 부르는 쪽은 routes/m.ts.
export const phones = new Hono<AppEnv>();
phones.use('*', requireUser);

const MAX_PHONES = 5;
export const CODE_LIFETIME_MS = 5 * 60 * 1000;
const MAX_NOTICES = 600;

type PhoneRow = { id: string; name: string; linked_at: string; last_seen_at: string; push: number };

async function phonesOf(db: D1Database, userId: string) {
  const { results } = await db
    .prepare(
      'SELECT id, name, linked_at, last_seen_at, push_endpoint IS NOT NULL AS push FROM phones WHERE user_id = ? ORDER BY linked_at',
    )
    .bind(userId)
    .all<PhoneRow>();
  return results.map((p) => ({ id: p.id, name: p.name, linkedAt: p.linked_at, lastSeenAt: p.last_seen_at, push: p.push === 1 }));
}

/** 지금 연결된 휴대폰과, 코드를 넣고 허용을 기다리는 휴대폰 */
phones.get('/', async (c) => {
  const db = c.env.DB;
  const code = await db
    .prepare('SELECT claim_name AS name, claim_check AS "check" FROM phone_codes WHERE user_id = ? AND expires_at > ?')
    .bind(c.get('userId'), nowIso())
    .first<{ name: string | null; check: string | null }>();
  return c.json({
    phones: await phonesOf(db, c.get('userId')),
    code: code && { waiting: code.check ? code : null },
  });
});

/** 연결 코드 만들기 — 5분 동안 한 번만 쓸 수 있다. 새로 만들면 앞의 코드는 못 쓴다. 남은 시간은 초로 준다 — PC 시계가 틀려도 맞게. */
phones.post('/code', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const linked = await db.prepare('SELECT count(*) AS n FROM phones WHERE user_id = ?').bind(userId).first<number>('n');
  if ((linked ?? 0) >= MAX_PHONES) {
    throw new ApiError(409, 'too_many_phones', `휴대폰은 ${MAX_PHONES}대까지 연결할 수 있습니다. 쓰지 않는 것을 먼저 끊어 주세요`);
  }
  const code = newPhoneCode();
  const expiresAt = new Date(Date.now() + CODE_LIFETIME_MS).toISOString();
  await db
    .prepare('INSERT OR REPLACE INTO phone_codes (user_id, code_hash, expires_at) VALUES (?, ?, ?)')
    .bind(userId, await sha256Hex(code), expiresAt)
    .run();
  return c.json({ code, expiresIn: CODE_LIFETIME_MS / 1000 }, 201);
});

/** 코드 취소 · 기다리는 휴대폰 거절 */
phones.delete('/code', async (c) => {
  await c.env.DB.prepare('DELETE FROM phone_codes WHERE user_id = ?').bind(c.get('userId')).run();
  return c.json({ ok: true });
});

/** 기다리는 휴대폰을 허용한다. `check` 는 PC 화면에 보인 확인 숫자 — 사용자가 보고 누른 그 휴대폰이 맞는지 본다. */
phones.post('/allow', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const check = text(await readJson(c), 'check', 1, 10);
  const now = nowIso();
  // 같은 휴대폰이 다시 연결하면(쿠키가 같다) 새 줄을 만들지 않고 이 PC 로 옮긴다 — 알림을 켜 둔 것도 그대로 이어진다
  const from = await db
    .prepare('SELECT p.user_id FROM phones p JOIN phone_codes c ON c.claim_token_hash = p.token_hash WHERE c.user_id = ? AND c.claim_check = ?')
    .bind(userId, check)
    .first<string>('user_id');
  const [linked] = await db.batch([
    db
      .prepare(
        `INSERT INTO phones (id, user_id, token_hash, name, linked_at, last_seen_at)
         SELECT ?1, user_id, claim_token_hash, claim_name, ?2, ?2
           FROM phone_codes WHERE user_id = ?3 AND claim_check = ?4 AND expires_at > ?2
             ON CONFLICT (token_hash) DO UPDATE SET
                user_id = excluded.user_id, name = excluded.name, linked_at = excluded.linked_at, last_seen_at = excluded.last_seen_at`,
      )
      .bind(crypto.randomUUID(), now, userId, check),
    db.prepare('DELETE FROM phone_codes WHERE user_id = ? AND claim_check = ?').bind(userId, check),
    ...(from ? dropOrphans(db, from) : []), // 옮겨 온 휴대폰이 앞 PC 의 마지막 것이었으면 그 PC 가 맡긴 것도 지운다
  ]);
  if (!linked!.meta.changes) {
    throw new ApiError(409, 'nothing_waiting', '기다리는 휴대폰이 없습니다. 코드를 새로 만들어 다시 연결해 주세요');
  }
  return c.json({ phones: await phonesOf(db, userId) });
});

function moment(item: JsonObject, field: string, required: true): string;
function moment(item: JsonObject, field: string, required: false): string | null;
function moment(item: JsonObject, field: string, required: boolean): string | null {
  const value = item[field];
  if (value == null && !required) return null;
  const at = typeof value === 'string' ? Date.parse(value) : NaN;
  if (Number.isNaN(at)) throw new ApiError(400, 'invalid_field', `${field}: 시각이 필요합니다`);
  return new Date(at).toISOString(); // 모양을 하나로 — 글자 순서로 견준다
}

function notice(value: unknown): Notice {
  if (typeof value !== 'object' || value === null) throw new ApiError(400, 'invalid_field', 'items: 객체의 목록이어야 합니다');
  const item = value as JsonObject;
  const ring = moment(item, 'ring', false);
  return {
    id: text(item, 'id', 1, 200),
    pick: text(item, 'pick', 1, 20),
    kind: text(item, 'kind', 1, 20),
    title: text(item, 'title', 1, 200),
    body: text(item, 'body', 0, 500),
    at: moment(item, 'at', true),
    ring,
    until: ring && moment(item, 'until', true),
  };
}

/**
 * PC 와 맞추기. 한 요청이 한 묶음으로 들어가서, 휴대폰이 반만 바뀐 것을 보는 일이 없다.
 *   picks  지금 고른 종류 전부. 늘 보낸다. 빠진 종류는 자료와 알림을 그 자리에서 지운다
 *   items  알림 전부(지난 30일 + 앞으로 울릴 것). 여기 없는 것은 지운다. 바뀐 것이 없으면 보내지 않는다
 *   keep   이번에 PC 가 읽지 못한 알림의 종류. 목록에 없어도 지우지 않는다
 *   data   { 종류: 자료 } 바뀐 것만
 * 휴대폰이 하나도 없으면 아무것도 받아 두지 않는다. 답의 `phones` 가 비었으면 PC 는 올리기를 그만둔다.
 */
phones.put('/sync', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const body = await readJson(c);
  const picks = readPicks(body.picks);
  const data = readData(body.data, picks);
  if (Array.isArray(body.items) && body.items.length > MAX_NOTICES) {
    throw new ApiError(400, 'invalid_field', `items: ${MAX_NOTICES}건까지입니다`);
  }
  const items = Array.isArray(body.items) ? body.items.map(notice) : null;
  const keep = Array.isArray(body.keep) ? body.keep.filter((k): k is string => typeof k === 'string') : [];
  const linked = await phonesOf(db, userId);
  const now = nowIso();
  await db.batch([
    ...(linked.length
      ? [
          ...writePicks(db, userId, picks, data, now),
          ...writeNotices(db, userId, picks, items, keep, now),
          db.prepare('UPDATE users SET notices_at = ? WHERE id = ?').bind(now, userId),
        ]
      : []),
    ...dropOrphans(db, userId), // 묻고 쓰는 사이에 마지막 휴대폰이 끊어졌어도 남지 않게
  ]);
  if (linked.length && items?.some((n) => n.ring && n.ring <= now && n.until! > now)) {
    c.executionCtx.waitUntil(ringDue(c.env, 3)); // 방금 생긴 알림은 다음 1분을 기다리지 않는다
  }
  return c.json({ phones: linked });
});

phones.post('/test', async (c) => c.json(await ringTest(c.env, c.get('userId'))));

phones.delete('/:id', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  await db.batch([
    db.prepare('DELETE FROM phones WHERE id = ? AND user_id = ?').bind(c.req.param('id'), userId),
    ...dropOrphans(db, userId),
  ]);
  return c.json({ phones: await phonesOf(db, userId) });
});

/** 모두 끊고 서버에서 지우기 — 팀플 방(F16)에 들어 있지 않으면 익명 사용자까지 지운다. */
phones.delete('/', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  await db.batch([
    ...['phones', 'phone_codes', 'phone_picks', 'notices'].map((table) => db.prepare(`DELETE FROM ${table} WHERE user_id = ?`).bind(userId)),
    db
      .prepare(
        `DELETE FROM users WHERE id = ?1 AND NOT EXISTS (SELECT 1 FROM rooms WHERE host_id = ?1)
                             AND NOT EXISTS (SELECT 1 FROM room_members WHERE user_id = ?1)`,
      )
      .bind(userId),
  ]);
  return c.json({ phones: [] });
});
