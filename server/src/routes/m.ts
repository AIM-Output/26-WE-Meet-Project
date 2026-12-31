import { Hono, type Context } from 'hono';
import { getCookie, setCookie, deleteCookie } from 'hono/cookie';
import type { AppEnv } from '../env';
import { newToken, nowIso, sha256Hex } from '../lib/crypto';
import { ApiError } from '../lib/errors';
import { limited } from '../lib/ratelimit';
import { readJson, text } from '../lib/validate';
import { isPushEndpoint, isPushKeys, publicKeyOf } from '../lib/webpush';
import { dropOrphans } from '../picks';
import { CODE_LIFETIME_MS } from './phones';

// 휴대폰 화면(public/m/)이 부르는 쪽 (요구사항정의서 C5)
//   로그인이 없다 — PC 에서 허용한 휴대폰의 쿠키가 곧 자격이다. 스크립트가 읽을 수 없고(HttpOnly), 다른 사이트에서 온 요청에는 붙지 않는다(Strict).
//   서버에는 쿠키 값이 아니라 그 SHA-256 만 둔다.
export const m = new Hono<AppEnv>();

const COOKIE = 'phone';
const COOKIE_OPTIONS = { path: '/', secure: true, httpOnly: true, sameSite: 'Strict', prefix: 'host' } as const;
const COOKIE_AGE_S = 400 * 24 * 60 * 60; // 브라우저가 허락하는 가장 긴 기간. 쓸 때마다 다시 늘어난다
const TOKEN = /^[A-Za-z0-9_-]{43}$/;
/** 한국 날짜 (1970-01-01 부터 며칠째) */
const dayOf = (ms: number) => Math.floor((ms + 9 * 60 * 60 * 1000) / (24 * 60 * 60 * 1000));

m.use('*', async (c, next) => {
  const origin = c.req.header('Origin');
  if (c.req.method !== 'GET' && origin && origin !== new URL(c.req.url).origin) {
    throw new ApiError(403, 'wrong_origin', '이 주소에서는 할 수 없습니다');
  }
  await next();
});

function cookieToken(c: Context<AppEnv>): string | null {
  const token = getCookie(c, COOKIE, 'host');
  return token && TOKEN.test(token) ? token : null;
}

const keepCookie = (c: Context<AppEnv>, token: string) => setCookie(c, COOKIE, token, { ...COOKIE_OPTIONS, maxAge: COOKIE_AGE_S });

type Phone = { id: string; user_id: string; name: string; last_seen_at: string; push: number; notices_at: string | null };

async function findPhone(c: Context<AppEnv>): Promise<Phone | null> {
  const token = cookieToken(c);
  if (!token) return null;
  const phone = await c.env.DB.prepare(
    `SELECT p.id, p.user_id, p.name, p.last_seen_at, p.push_endpoint IS NOT NULL AS push, u.notices_at
       FROM phones p JOIN users u ON u.id = p.user_id WHERE p.token_hash = ?`,
  )
    .bind(await sha256Hex(token))
    .first<Phone>();
  // 마지막으로 연 때는 날이 바뀔 때만 고친다 (쓰기 한도) — PC 화면도 날까지만 말한다. 그때 쿠키의 기한도 다시 늘린다
  if (phone && dayOf(Date.now()) !== dayOf(Date.parse(phone.last_seen_at))) {
    keepCookie(c, token);
    c.executionCtx.waitUntil(c.env.DB.prepare('UPDATE phones SET last_seen_at = ? WHERE id = ?').bind(nowIso(), phone.id).run());
  }
  return phone;
}

async function requirePhone(c: Context<AppEnv>): Promise<Phone> {
  const phone = await findPhone(c);
  if (!phone) throw new ApiError(401, 'not_linked', '연결되어 있지 않은 휴대폰입니다');
  return phone;
}

/** 이 휴대폰의 상태 — waiting(PC 의 허용을 기다림) · linked(연결됨) · none */
m.get('/', async (c) => {
  const token = cookieToken(c);
  if (!token) return c.json({ state: 'none' });
  // 기다리는 것을 먼저 본다 — 이미 연결된 휴대폰을 다른 PC 로 옮기는 중일 수 있다
  const waiting = await c.env.DB.prepare(
    'SELECT claim_name AS name, claim_check AS "check" FROM phone_codes WHERE claim_token_hash = ? AND expires_at > ?',
  )
    .bind(await sha256Hex(token), nowIso())
    .first<{ name: string; check: string }>();
  if (waiting) return c.json({ state: 'waiting', ...waiting });
  const phone = await findPhone(c);
  if (!phone) return c.json({ state: 'none' });
  return c.json({
    state: 'linked',
    name: phone.name,
    push: phone.push === 1,
    pushKey: publicKeyOf(c.env.VAPID_KEY),
  });
});

/** 연결 코드 넣기 — 코드는 한 번만 쓰인다. 연결은 PC 에서 허용해야 끝난다. */
m.post('/claim', limited, async (c) => {
  const body = await readJson(c);
  const code = text(body, 'code', 1, 40).toUpperCase().replace(/[^A-Z0-9]/g, '');
  const name = text(body, 'name', 1, 40);
  const token = cookieToken(c) ?? newToken();
  const check = String(10 + (crypto.getRandomValues(new Uint32Array(1))[0]! % 90));
  const now = Date.now();
  const claimed = await c.env.DB.prepare(
    `UPDATE phone_codes SET claim_token_hash = ?, claim_name = ?, claim_check = ?, expires_at = ?
      WHERE code_hash = ? AND claim_token_hash IS NULL AND expires_at > ?`,
  )
    .bind(
      await sha256Hex(token),
      name,
      check,
      new Date(now + CODE_LIFETIME_MS).toISOString(), // 끝나기 직전에 넣었어도 허용할 시간은 다시 5분
      await sha256Hex(code),
      new Date(now).toISOString(),
    )
    .run();
  if (!claimed.meta.changes) {
    throw new ApiError(404, 'code_not_found', '코드가 맞지 않거나 시간이 지났습니다. PC에서 새 코드를 만들어 주세요');
  }
  keepCookie(c, token);
  return c.json({ state: 'waiting', name, check });
});

/** 보여 줄 것 전부 — 알림과, PC 에서 고른 종류마다의 자료(아직 오지 않았으면 null). updatedAt 이 null 이면 PC 가 아직 아무것도 보내지 않았다. */
m.get('/home', async (c) => {
  const phone = await requirePhone(c);
  const db = c.env.DB;
  const [notices, picks] = await db.batch([
    db.prepare('SELECT id, kind, title, body, at FROM notices WHERE user_id = ? ORDER BY at DESC, id').bind(phone.user_id),
    db.prepare('SELECT pick, body FROM phone_picks WHERE user_id = ?').bind(phone.user_id),
  ]);
  // 자료는 PC 가 보낸 JSON 그대로다 — 풀었다가 다시 싸지 않고 이어 붙인다 (실행당 CPU 10ms)
  const data = (picks!.results as { pick: string; body: string | null }[]).map((p) => `${JSON.stringify(p.pick)}:${p.body ?? 'null'}`);
  return c.body(
    `{"items":${JSON.stringify(notices!.results)},"picks":{${data.join()}},"updatedAt":${JSON.stringify(phone.notices_at)}}`,
    200,
    { 'Content-Type': 'application/json' },
  );
});

/** 알림 켜기 — 브라우저가 준 '받을 주소'를 적어 둔다. */
m.put('/push', async (c) => {
  const phone = await requirePhone(c);
  const body = await readJson(c);
  const endpoint = text(body, 'endpoint', 1, 1000);
  const p256dh = text(body, 'p256dh', 1, 200);
  const auth = text(body, 'auth', 1, 100);
  if (!isPushEndpoint(endpoint) || !isPushKeys(p256dh, auth)) {
    throw new ApiError(400, 'unknown_push_service', '이 브라우저에서는 알림을 켤 수 없습니다');
  }
  const db = c.env.DB;
  await db.batch([
    // 받을 주소는 브라우저 하나에 하나다 — 다른 줄에 같은 것이 있으면 이 휴대폰의 예전 연결이니 지운다(알림이 두 번 오지 않게)
    db.prepare('DELETE FROM phones WHERE push_endpoint = ? AND id != ?').bind(endpoint, phone.id),
    db.prepare('UPDATE phones SET push_endpoint = ?, push_p256dh = ?, push_auth = ? WHERE id = ?').bind(endpoint, p256dh, auth, phone.id),
  ]);
  return c.json({ push: true });
});

m.delete('/push', async (c) => {
  const phone = await requirePhone(c);
  await c.env.DB.prepare('UPDATE phones SET push_endpoint = NULL, push_p256dh = NULL, push_auth = NULL WHERE id = ?').bind(phone.id).run();
  return c.json({ push: false });
});

/** 이 휴대폰의 연결 끊기 */
m.delete('/', async (c) => {
  const phone = await findPhone(c);
  if (phone) {
    await c.env.DB.batch([
      c.env.DB.prepare('DELETE FROM phones WHERE id = ?').bind(phone.id),
      ...dropOrphans(c.env.DB, phone.user_id),
    ]);
  }
  deleteCookie(c, COOKIE, COOKIE_OPTIONS);
  return c.json({ state: 'none' });
});
