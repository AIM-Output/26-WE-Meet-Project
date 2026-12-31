import type { Bindings } from './env';
import { nowIso, sha256, toBase64Url } from './lib/crypto';
import { publicKeyOf, Pusher, type PushResult, type Subscription } from './lib/webpush';

// 휴대폰 알림의 목록과 보내기 (요구사항정의서 C5)
//   PC 가 '지금까지 온 알림 + 앞으로 울릴 알림'을 통째로 올리면(writeNotices) 달라진 줄만 고쳐 둔다.
//   1분마다(wrangler.jsonc triggers) 때가 된 것을 찾아 휴대폰으로 보낸다(ringDue). PC 가 꺼져 있어도 오는 까닭이 이것이다.

export type Notice = {
  id: string;
  /** 사용자가 고른 종류 가운데 어느 것의 알림인가 (picks.ts) */
  pick: string;
  /** 그림을 정하는 알림의 종류 */
  kind: string;
  title: string;
  body: string;
  /** 목록에 보이는 시각 */
  at: string;
  /** 휴대폰을 울릴 시각. null 이면 목록에만 */
  ring: string | null;
  /** 이때가 지나면 울리지 않는다 */
  until: string | null;
};

const MINUTE = 60 * 1000;
const DAY = 24 * 60 * MINUTE;
/** 알림을 두는 기간 — PC 도 이만큼만 올린다 */
export const KEEP_DAYS = 30;
/** PC 가 이만큼 한 번도 연락하지 않으면 그 PC 의 휴대폰 연결까지 지운다 (자료는 KEEP_DAYS 가 지나면 먼저 지운다) */
const FORGET_DAYS = 180;
/** 보내는 동안 다른 실행이 같은 것을 집지 않는 시간. 보내다 멈추면 이만큼 뒤에 다시 집힌다 */
const LEASE = 2 * MINUTE;
const MAX_TRIES = 5;
/** 휴대폰이 꺼져 있으면 이만큼 맡아 둔다 (마감 알림은 마감까지만) */
const MAX_TTL_S = 12 * 60 * 60;

const later = (from: string, ms: number) => new Date(Date.parse(from) + ms).toISOString();

/**
 * PC 가 올린 목록으로 맞춘다. 목록에 없는 것은 지운다 — 제출했거나 숨겼거나 알림을 끈 것이다.
 * 이미 울린 것은 남긴다. 휴대폰이 받은 알림이 목록에서 사라지면 이상하고, 지웠다가 같은 것이 다시 올라오면 두 번 울린다.
 * 고르지 않은 종류의 것은 받지 않고, 있던 것은 울렸든 아니든 지운다. `items` 가 없으면(바뀐 것이 없으면) 그것만 한다.
 * `keep` 은 이번에 PC 가 읽지 못한 종류로, 목록에 없어도 지우지 않는다.
 * 울릴 시각이 그대로면 보내는 일(due_at)을 건드리지 않는다 — 이미 울린 것을 또 울리지 않고, 보내는 중인 것도 망치지 않는다.
 */
export function writeNotices(
  db: D1Database,
  userId: string,
  picks: string[],
  items: Notice[] | null,
  keep: string[],
  now: string,
): D1PreparedStatement[] {
  const picked = JSON.stringify(picks);
  if (!items) {
    return [db.prepare('DELETE FROM notices WHERE user_id = ?1 AND pick NOT IN (SELECT value FROM json_each(?2))').bind(userId, picked)];
  }
  const list = JSON.stringify(items.filter((n) => picks.includes(n.pick)));
  return [
    db
      .prepare(
        `INSERT INTO notices (user_id, id, pick, kind, title, body, at, ring_at, ring_until, due_at)
         SELECT ?1, value ->> 'id', value ->> 'pick', value ->> 'kind', value ->> 'title', value ->> 'body', value ->> 'at',
                value ->> 'ring', value ->> 'until', CASE WHEN value ->> 'until' > ?3 THEN value ->> 'ring' END
           FROM json_each(?2)
          WHERE true
             ON CONFLICT (user_id, id) DO UPDATE SET
                pick = excluded.pick, kind = excluded.kind, title = excluded.title, body = excluded.body, at = excluded.at,
                ring_at = excluded.ring_at, ring_until = excluded.ring_until,
                due_at = CASE WHEN excluded.ring_at IS notices.ring_at THEN notices.due_at
                              WHEN excluded.ring_at IS notices.rang_at THEN NULL
                              ELSE excluded.due_at END,
                tries = CASE WHEN excluded.ring_at IS notices.ring_at THEN notices.tries ELSE 0 END,
                retry_to = CASE WHEN excluded.ring_at IS notices.ring_at THEN notices.retry_to END
          WHERE (excluded.pick, excluded.kind, excluded.title, excluded.body, excluded.at, excluded.ring_at, excluded.ring_until)
         IS NOT (notices.pick, notices.kind, notices.title, notices.body, notices.at, notices.ring_at, notices.ring_until)`,
      )
      .bind(userId, list, now),
    db
      .prepare(
        `DELETE FROM notices
          WHERE user_id = ?1 AND (pick NOT IN (SELECT value FROM json_each(?4))
             OR (rang_at IS NULL AND id NOT IN (SELECT value ->> 'id' FROM json_each(?2))
                 AND kind NOT IN (SELECT value FROM json_each(?3))))`,
      )
      .bind(userId, list, JSON.stringify(keep), picked),
  ];
}

type DueRow = {
  user_id: string;
  id: string;
  title: string;
  body: string;
  ring_at: string;
  ring_until: string;
  tries: number;
  retry_to: string | null;
};
type PhoneRow = Subscription & { id: string; user_id: string };

function payloadOf(env: Bindings, notice: { id: string; title: string; body: string }): string {
  // 웹 표준의 '선언형' 모양 — 새 아이폰은 이것만으로 알림을 띄우고, 나머지는 public/m/sw.js 가 같은 글을 읽어 띄운다.
  // tag 가 같으면 휴대폰이 앞의 알림을 새것으로 바꾼다(같은 알림이 두 번 가도 하나만 보인다).
  return JSON.stringify({
    web_push: 8030,
    notification: {
      title: notice.title,
      body: notice.body,
      navigate: `${env.PUBLIC_URL}/m/#n=${encodeURIComponent(notice.id)}`,
      tag: notice.id,
      lang: 'ko',
    },
  });
}

async function phonesToRing(db: D1Database, userIds: string[]): Promise<PhoneRow[]> {
  const { results } = await db
    .prepare(
      `SELECT id, user_id, push_endpoint AS endpoint, push_p256dh AS p256dh, push_auth AS auth
         FROM phones WHERE push_endpoint IS NOT NULL AND user_id IN (SELECT value FROM json_each(?))`,
    )
    .bind(JSON.stringify(userIds))
    .all<PhoneRow>();
  return results;
}

const forgetPush = (db: D1Database, phone: PhoneRow) =>
  db
    .prepare('UPDATE phones SET push_endpoint = NULL, push_p256dh = NULL, push_auth = NULL WHERE id = ? AND push_endpoint = ?')
    .bind(phone.id, phone.endpoint);

/**
 * 때가 된 알림을 보낸다 — 휴대폰으로 나가는 것이 많아야 `limit` 번. 집은 알림의 수를 돌려준다.
 * 한 번 잠그는 데 CPU 를 1ms 쯤 쓰는데 무료 요금제는 실행 한 번에 10ms 라, 조금씩만 보내고 나머지는 다음 1분에 맡긴다.
 * 한도를 넘기면 실행이 통째로 멈추고, 되풀이되면 알림이 사라진다. 그래서 알림 수가 아니라 나가는 수(알림 × 그 사람의 휴대폰)로 센다.
 */
export async function ringDue(env: Bindings, limit: number): Promise<number> {
  const publicKey = publicKeyOf(env.VAPID_KEY);
  if (!publicKey) return 0;
  const { DB: db } = env;
  const now = nowIso();
  const ringable = 'FROM phones WHERE phones.user_id = notices.user_id AND push_endpoint IS NOT NULL';
  const [, picked] = await db.batch<DueRow>([
    // 알림을 켠 휴대폰이 없으면 보낼 곳이 없다 — 울린 것으로 치고 차례에서 뺀다
    db
      .prepare(
        `UPDATE notices SET due_at = NULL, retry_to = NULL, tries = 0, rang_at = ring_at
          WHERE due_at <= ? AND NOT EXISTS (SELECT 1 ${ringable})`,
      )
      .bind(now),
    // 집으면서 동시에 뒤로 미룬다 — 1분마다 도는 것과 '지금 올린 것 바로 보내기'가 겹쳐도 한쪽만 집는다.
    // 저마다의 첫 번째 것부터 돌아가며 집는다(turn) — 한 사람의 것이 몰려도 남이 기다리지 않는다.
    db
      .prepare(
        `UPDATE notices SET due_at = ?2, tries = tries + 1
          WHERE (user_id, id) IN (
                SELECT user_id, id FROM (
                  SELECT user_id, id, sum(pushes) OVER (ORDER BY turn, due_at, user_id, id ROWS UNBOUNDED PRECEDING) AS total FROM (
                    SELECT user_id, id, due_at, (SELECT count(*) ${ringable}) AS pushes,
                           row_number() OVER (PARTITION BY user_id ORDER BY due_at, id) AS turn
                      FROM notices WHERE due_at <= ?1))
                 WHERE total <= ?3)
      RETURNING user_id, id, title, body, ring_at, ring_until, tries, retry_to`,
      )
      .bind(now, later(now, LEASE), limit),
  ]);
  const due = picked!.results;
  if (due.length === 0) return 0;

  const phones = await phonesToRing(db, [...new Set(due.map((n) => n.user_id))]);
  const pusher = new Pusher(env.VAPID_KEY!, publicKey, env.PUBLIC_URL);
  const writes: D1PreparedStatement[] = [];
  await Promise.all(
    due.map(async (n) => {
      const only = n.retry_to ? (JSON.parse(n.retry_to) as string[]) : null;
      const left = Math.floor((Date.parse(n.ring_until) - Date.parse(now)) / 1000);
      const targets = left > 0 && n.tries <= MAX_TRIES ? phones.filter((p) => p.user_id === n.user_id && (!only || only.includes(p.id))) : [];
      const message = {
        payload: payloadOf(env, n),
        ttl: Math.min(left, MAX_TTL_S),
        topic: toBase64Url(await sha256(n.id)).slice(0, 32),
      };
      const failed: string[] = [];
      for (const [phone, result] of await sendAll(pusher, targets, message)) {
        if (result === 'gone') writes.push(forgetPush(db, phone));
        if (result === 'retry') failed.push(phone.id);
      }
      // 보내는 사이 PC 가 새 시각으로 고쳤으면(ring_at 이 다르면) 아무것도 하지 않는다 — 새 것은 다음에 따로 울린다
      writes.push(
        failed.length && n.tries < MAX_TRIES
          ? db
              .prepare('UPDATE notices SET due_at = ?, retry_to = ? WHERE user_id = ? AND id = ? AND ring_at = ?')
              .bind(later(now, 2 ** n.tries * MINUTE), JSON.stringify(failed), n.user_id, n.id, n.ring_at)
          : db
              .prepare(
                'UPDATE notices SET due_at = NULL, retry_to = NULL, tries = 0, rang_at = ring_at WHERE user_id = ? AND id = ? AND ring_at = ?',
              )
              .bind(n.user_id, n.id, n.ring_at),
      );
    }),
  );
  await db.batch(writes);
  return due.length;
}

async function sendAll(pusher: Pusher, phones: PhoneRow[], message: Parameters<Pusher['send']>[1]): Promise<[PhoneRow, PushResult][]> {
  return Promise.all(phones.map(async (phone): Promise<[PhoneRow, PushResult]> => [phone, await pusher.send(phone, message)]));
}

/** 시험 알림 — 켜 둔 휴대폰에 지금 바로 보낸다. 목록에는 남기지 않는다. */
export async function ringTest(env: Bindings, userId: string): Promise<{ sent: number; failed: number }> {
  const publicKey = publicKeyOf(env.VAPID_KEY);
  const phones = publicKey ? await phonesToRing(env.DB, [userId]) : [];
  if (!publicKey || phones.length === 0) return { sent: 0, failed: 0 };
  const results = await sendAll(new Pusher(env.VAPID_KEY!, publicKey, env.PUBLIC_URL), phones, {
    payload: payloadOf(env, { id: 'test', title: '시험 알림입니다', body: '이렇게 보이면 연결이 잘 된 것입니다' }),
    ttl: 60,
    topic: 'test',
  });
  const gone = results.filter(([, result]) => result === 'gone').map(([phone]) => forgetPush(env.DB, phone));
  if (gone.length) await env.DB.batch(gone);
  const sent = results.filter(([, result]) => result === 'ok').length;
  return { sent, failed: results.length - sent };
}

/** 하루 한 번 — 보관 기간이 지난 것을 지운다. 켜 둔 PC 는 자료를 날마다 다시 보내므로, 남아 있는 오래된 자료는 PC 를 켜지 않은 것이다. */
export async function purge(db: D1Database): Promise<void> {
  const now = nowIso();
  const old = later(now, -KEEP_DAYS * DAY);
  const forget = later(now, -FORGET_DAYS * DAY);
  await db.batch([
    db.prepare('DELETE FROM notices WHERE at < ?').bind(old),
    db.prepare('UPDATE phone_picks SET body = NULL, at = NULL WHERE at < ?').bind(old),
    db.prepare('DELETE FROM phone_codes WHERE expires_at < ?').bind(now),
    ...['notices', 'phone_picks', 'phones'].map((table) =>
      db.prepare(`DELETE FROM ${table} WHERE user_id IN (SELECT id FROM users WHERE last_seen_at < ?)`).bind(forget),
    ),
  ]);
}
