import { Hono } from 'hono';
import type { AppEnv } from '../env';
import { requireUser } from '../lib/auth';
import { newRoomCode, nowIso, ROOM_CODE_LENGTH } from '../lib/crypto';
import { ApiError } from '../lib/errors';
import { limited } from '../lib/ratelimit';
import { readJson, text, type JsonObject } from '../lib/validate';

// 팀플 방 (요구사항정의서 F16) — 여럿이 만날 시간을 함께 정한다. PC 앱(F16_Team_agent)이 부른다.
//   방 만들기 → 초대 코드로 들어오기 → 저마다 되는 시간 내기 → 방장이 시간을 확정.
// 서버는 받아 두었다가 방 사람들에게 돌려주기만 한다. 겹치는 시간을 세고 좋은 시간을 고르는 일은 앱이 한다
// (무료 요금제의 요청당 CPU 10ms — README '무료 한도').
// 방 안에서 무엇이든 바뀌면 rooms.rev 를 올린다. 앱은 그 숫자로 바뀐 것이 있는지 안다.

export const rooms = new Hono<AppEnv>();
rooms.use('*', requireUser);

const ROOM_NAME_MAX = 40;
const NAME_MAX = 20;
const DEPT_MAX = 30;
const SID_MAX = 12;
const PLACE_MAX = 60;
const NOTE_MAX = 200;
/** 한 칸의 길이 (분) */
const STEP = 30;
const DAY_MINUTES = 24 * 60;
const MAX_LENGTH = 8 * 60;
export const MAX_DATES = 14;
export const MAX_MEMBERS = 20;
/** 한 사람이 들어 있을 수 있는 방 */
export const MAX_ROOMS = 20;
/** 후보 날짜는 오늘부터 이만큼 앞까지 */
const AHEAD_DAYS = 120;
/** 마지막 후보 날짜에서 이만큼 지나면 방을 지운다 */
export const KEEP_DAYS = 14;
const DAY = 24 * 60 * 60 * 1000;
const KST = 9 * 60 * 60 * 1000;

type RoomRow = {
  id: string;
  name: string;
  host_id: string;
  code: string;
  dates: string;
  day_from: number;
  day_to: number;
  length: number;
  confirmed: string | null;
  rev: number;
  created_at: string;
  expires_at: string;
};
type MemberRow = {
  id: string;
  user_id: string;
  name: string;
  dept: string;
  sid: string;
  slots: string | null;
  answered_at: string | null;
  joined_at: string;
};
type Card = { name: string; dept: string; sid: string };

// ---------------------------------------------------------------- 받은 값 검사

/** 한 줄짜리 글 — 줄바꿈과 겹친 빈칸은 한 칸으로 */
function line(body: JsonObject, field: string, min: number, max: number): string {
  const value = body[field];
  return text(typeof value === 'string' ? { [field]: value.replace(/[\s\u0000-\u001f\u007f]+/g, ' ') } : body, field, min, max);
}

const optional = (body: JsonObject, field: string, max: number) => (body[field] == null ? '' : line(body, field, 0, max));

/** 30분 단위의 분 */
function minutes(body: JsonObject, field: string, min: number, max: number): number {
  const value = body[field];
  if (typeof value !== 'number' || !Number.isInteger(value) || value < min || value > max || value % STEP !== 0) {
    throw new ApiError(400, 'invalid_field', `${field}: ${min}~${max} 사이의 ${STEP}분 단위여야 합니다`);
  }
  return value;
}

function isDate(value: unknown): value is string {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const at = Date.parse(`${value}T00:00:00Z`);
  return !Number.isNaN(at) && new Date(at).toISOString().slice(0, 10) === value; // 2월 30일 같은 날짜를 거른다
}

/** 한국 날짜 — 오늘에서 days 일 뒤 */
const kstDate = (days: number) => new Date(Date.now() + KST + days * DAY).toISOString().slice(0, 10);

function readDates(value: unknown): string[] {
  if (!Array.isArray(value) || value.length < 1 || value.length > MAX_DATES || !value.every(isDate)) {
    throw new ApiError(400, 'invalid_field', `dates: 날짜 1~${MAX_DATES}개가 필요합니다`);
  }
  const dates = [...new Set(value)].sort();
  // 하루의 여유를 둔다 — PC 의 시계와 시간대가 조금 달라도 '오늘'을 고를 수 있게
  if (dates[0]! < kstDate(-1) || dates.at(-1)! > kstDate(AHEAD_DAYS)) {
    throw new ApiError(400, 'invalid_field', `dates: 오늘부터 ${AHEAD_DAYS}일 안의 날짜여야 합니다`);
  }
  return dates;
}

function readCard(value: unknown): Card {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new ApiError(400, 'invalid_field', 'me: 이름표가 필요합니다');
  }
  const me = value as JsonObject;
  return { name: line(me, 'name', 1, NAME_MAX), dept: optional(me, 'dept', DEPT_MAX), sid: optional(me, 'sid', SID_MAX) };
}

/** 되는 시간 — 방의 날짜마다 칸 수만큼의 0과 1. 빠진 날짜는 안 되는 것으로 채운다 */
function readSlots(value: unknown, room: RoomRow): string {
  const dates = JSON.parse(room.dates) as string[];
  const cells = (room.day_to - room.day_from) / STEP;
  const given = typeof value === 'object' && value !== null && !Array.isArray(value) ? (value as JsonObject) : null;
  const fits = (marks: unknown) => typeof marks === 'string' && marks.length === cells && /^[01]+$/.test(marks);
  if (!given || !Object.entries(given).every(([date, marks]) => dates.includes(date) && fits(marks))) {
    throw new ApiError(400, 'invalid_field', 'slots: 방의 날짜와 시간대에 맞지 않습니다');
  }
  return JSON.stringify(Object.fromEntries(dates.map((date) => [date, (given[date] as string | undefined) ?? '0'.repeat(cells)])));
}

// ---------------------------------------------------------------- 읽기

const MINE = 'FROM rooms r JOIN room_members me ON me.room_id = r.id AND me.user_id = ?';

/** 내가 들어 있는 방 하나. 방이 없든 내가 들어 있지 않든 똑같이 404 — 남의 방이 있는지 알려 주지 않는다. */
async function myRoom(db: D1Database, roomId: string, userId: string): Promise<RoomRow> {
  const room = await db.prepare(`SELECT r.* ${MINE} WHERE r.id = ?`).bind(userId, roomId).first<RoomRow>();
  if (!room) throw new ApiError(404, 'room_not_found', '방을 찾을 수 없습니다. 닫혔거나 내보내졌을 수 있습니다');
  return room;
}

function mustHost(room: RoomRow, userId: string): void {
  if (room.host_id !== userId) throw new ApiError(403, 'not_host', '방장만 할 수 있습니다');
}

const summary = (room: RoomRow, userId: string) => ({
  id: room.id,
  name: room.name,
  code: room.code,
  dates: JSON.parse(room.dates) as string[],
  from: room.day_from,
  to: room.day_to,
  length: room.length,
  confirmed: room.confirmed ? (JSON.parse(room.confirmed) as JsonObject) : null,
  rev: room.rev,
  isHost: room.host_id === userId,
  createdAt: room.created_at,
  expiresAt: room.expires_at,
});

/** 방 하나와 참여자 전부 — 이름표와 되는 시간까지. 방 사람에게만 준다 */
async function view(db: D1Database, roomId: string, userId: string) {
  const room = await myRoom(db, roomId, userId);
  const { results } = await db
    .prepare('SELECT id, user_id, name, dept, sid, slots, answered_at, joined_at FROM room_members WHERE room_id = ? ORDER BY joined_at, id')
    .bind(room.id)
    .all<MemberRow>();
  return {
    room: {
      ...summary(room, userId),
      members: results.map((m) => ({
        id: m.id,
        name: m.name,
        dept: m.dept,
        sid: m.sid,
        isHost: m.user_id === room.host_id,
        isMe: m.user_id === userId,
        slots: m.slots ? (JSON.parse(m.slots) as Record<string, string>) : null,
        answeredAt: m.answered_at,
        joinedAt: m.joined_at,
      })),
    },
  };
}

const bump = (db: D1Database, roomId: string) => db.prepare('UPDATE rooms SET rev = rev + 1 WHERE id = ?').bind(roomId);

/** 초대 코드가 겹치면(UNIQUE) 새 코드로 다시 */
async function withNewCode<T>(run: (code: string) => Promise<T>): Promise<T> {
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      return await run(newRoomCode());
    } catch (err) {
      if (!String(err).includes('rooms.code')) throw err;
    }
  }
  throw new ApiError(503, 'try_again', '잠시 후 다시 시도해 주세요');
}

async function countMine(db: D1Database, userId: string, roomId = ''): Promise<{ n: number; here: number }> {
  const row = await db
    .prepare('SELECT count(*) AS n, coalesce(sum(room_id = ?2), 0) AS here FROM room_members WHERE user_id = ?1')
    .bind(userId, roomId)
    .first<{ n: number; here: number }>();
  return row ?? { n: 0, here: 0 };
}

const tooManyRooms = () => new ApiError(409, 'too_many_rooms', `방은 ${MAX_ROOMS}개까지 들어갈 수 있습니다. 끝난 방에서 먼저 나가 주세요`);

// ---------------------------------------------------------------- 방 만들기 · 들어가기

// 방 만들기 — 만든 사람이 방장이 되고 초대 코드를 받는다.
rooms.post('/', limited, async (c) => {
  const body = await readJson(c);
  const name = line(body, 'name', 1, ROOM_NAME_MAX);
  const dates = readDates(body.dates);
  const from = minutes(body, 'from', 0, DAY_MINUTES - STEP);
  const to = minutes(body, 'to', from + STEP, DAY_MINUTES);
  const length = minutes(body, 'length', STEP, Math.min(MAX_LENGTH, to - from));
  const me = readCard(body.me);
  const userId = c.get('userId');
  const db = c.env.DB;
  if ((await countMine(db, userId)).n >= MAX_ROOMS) throw tooManyRooms();

  const roomId = crypto.randomUUID();
  const now = nowIso();
  const expiresAt = new Date(Date.parse(`${dates.at(-1)}T00:00:00+09:00`) + (KEEP_DAYS + 1) * DAY).toISOString();
  // batch 는 한 트랜잭션이라 방만 생기고 방장이 빠지는 일이 없다
  await withNewCode((code) =>
    db.batch([
      db
        .prepare(
          `INSERT INTO rooms (id, name, host_id, code, dates, day_from, day_to, length, created_at, expires_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        )
        .bind(roomId, name, userId, code, JSON.stringify(dates), from, to, length, now, expiresAt),
      db
        .prepare('INSERT INTO room_members (room_id, user_id, id, name, dept, sid, joined_at) VALUES (?, ?, ?, ?, ?, ?, ?)')
        .bind(roomId, userId, crypto.randomUUID(), me.name, me.dept, me.sid, now),
    ]),
  );
  return c.json(await view(db, roomId, userId), 201);
});

// 초대 코드로 들어가기. 이미 들어 있으면 그대로 둔다.
// 코드는 8자리(1조 가지)라 찍어 맞힐 수 없다 — 그래서 주소(IP)마다 횟수를 세지 않는다. 강의실에서 한 반이 한꺼번에 들어온다.
rooms.post('/join', async (c) => {
  const body = await readJson(c);
  const code = typeof body.code === 'string' ? body.code.replace(/[\s-]/g, '').toUpperCase() : '';
  const me = readCard(body.me);
  const userId = c.get('userId');
  const db = c.env.DB;

  const room = code.length === ROOM_CODE_LENGTH ? await db.prepare('SELECT id FROM rooms WHERE code = ?').bind(code).first<{ id: string }>() : null;
  if (!room) throw new ApiError(404, 'code_not_found', '코드를 다시 확인해 주세요. 방이 닫혔을 수도 있습니다');
  const mine = await countMine(db, userId, room.id);
  if (mine.here) return c.json(await view(db, room.id, userId));
  if (mine.n >= MAX_ROOMS) throw tooManyRooms();

  // 자리가 남았을 때만 넣는다 — 세는 것과 넣는 것이 한 문장이라 둘이 함께 들어와도 정원을 넘지 않는다
  const [joined] = await db.batch([
    db
      .prepare(
        `INSERT INTO room_members (room_id, user_id, id, name, dept, sid, joined_at)
         SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7 WHERE (SELECT count(*) FROM room_members WHERE room_id = ?1) < ?8
             ON CONFLICT (room_id, user_id) DO NOTHING`,
      )
      .bind(room.id, userId, crypto.randomUUID(), me.name, me.dept, me.sid, nowIso(), MAX_MEMBERS),
    bump(db, room.id),
  ]);
  if (!joined!.meta.changes && !(await countMine(db, userId, room.id)).here) {
    throw new ApiError(409, 'room_full', `이 방은 ${MAX_MEMBERS}명이 다 찼습니다`);
  }
  return c.json(await view(db, room.id, userId), 201);
});

// 내가 들어 있는 방 — 앱이 몇 분마다 한 번 부른다. 참여자는 싣지 않는다:
// 앱은 rev 가 달라진 방만 따로 읽으므로, 바뀐 것이 없을 때는 방마다 두 줄만 읽고 끝난다 (D1 무료 한도)
rooms.get('/', async (c) => {
  const userId = c.get('userId');
  const { results } = await c.env.DB.prepare(`SELECT r.* ${MINE} ORDER BY r.created_at DESC, r.id`).bind(userId).all<RoomRow>();
  return c.json({ rooms: results.map((row) => summary(row, userId)) });
});

// 방 하나. `rev` 를 붙여 물으면, 그 뒤로 바뀐 것이 없을 때 참여자를 읽지 않고 짧게 답한다
rooms.get('/:id', async (c) => {
  const userId = c.get('userId');
  const room = await myRoom(c.env.DB, c.req.param('id'), userId);
  if (c.req.query('rev') === String(room.rev)) return c.json({ same: true, rev: room.rev });
  return c.json(await view(c.env.DB, room.id, userId));
});

// ---------------------------------------------------------------- 내 것

// 내 이름표와 되는 시간. slots 가 null 이면 낸 것을 거둔다
rooms.put('/:id/me', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  const body = await readJson(c);
  const changes: Record<string, string | null> = {};
  if (body.name !== undefined) changes.name = line(body, 'name', 1, NAME_MAX);
  if (body.dept !== undefined) changes.dept = optional(body, 'dept', DEPT_MAX);
  if (body.sid !== undefined) changes.sid = optional(body, 'sid', SID_MAX);
  if (body.slots !== undefined) {
    changes.slots = body.slots === null ? null : readSlots(body.slots, room);
    changes.answered_at = changes.slots && nowIso();
  }
  const columns = Object.keys(changes);
  if (!columns.length) throw new ApiError(400, 'invalid_field', '바꿀 것이 없습니다');
  await db.batch([
    db
      .prepare(`UPDATE room_members SET ${columns.map((column) => `${column} = ?`).join(', ')} WHERE room_id = ? AND user_id = ?`)
      .bind(...Object.values(changes), room.id, userId),
    bump(db, room.id),
  ]);
  return c.json(await view(db, room.id, userId));
});

/**
 * 방에서 나간다 — 내 이름표와 되는 시간을 바로 지운다. `roomId` 가 없으면 들어 있는 모든 방에서.
 * 방장이 나가면 가장 먼저 들어온 사람이 방장이 되고, 아무도 남지 않으면 방도 지운다.
 */
function leaving(db: D1Database, userId: string, roomId: string | null): D1PreparedStatement[] {
  const args = roomId ? [userId, roomId] : [userId];
  const only = roomId ? 'AND id = ?2' : '';
  const left = 'SELECT 1 FROM room_members m WHERE m.room_id = rooms.id';
  return [
    db.prepare(`UPDATE rooms SET rev = rev + 1 WHERE id IN (SELECT room_id FROM room_members WHERE user_id = ?1) ${only}`).bind(...args),
    db.prepare(`DELETE FROM room_members WHERE user_id = ?1 ${roomId ? 'AND room_id = ?2' : ''}`).bind(...args),
    db
      .prepare(
        `UPDATE rooms SET host_id = (SELECT user_id FROM room_members m WHERE m.room_id = rooms.id ORDER BY joined_at, id LIMIT 1)
          WHERE host_id = ?1 ${only} AND EXISTS (${left})`,
      )
      .bind(...args),
    db.prepare(`DELETE FROM rooms WHERE host_id = ?1 ${only} AND NOT EXISTS (${left})`).bind(...args),
  ];
}

rooms.delete('/:id/me', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  await db.batch(leaving(db, userId, room.id));
  return c.json({ ok: true });
});

// 모든 방에서 나가고 이 PC 의 익명 사용자까지 지운다 — 앱의 '서버에서 내 것 모두 지우기'
rooms.delete('/', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  await db.batch([
    ...leaving(db, userId, null),
    db.prepare('DELETE FROM users WHERE id = ?1 AND NOT EXISTS (SELECT 1 FROM phones WHERE user_id = ?1)').bind(userId),
  ]);
  return c.json({ ok: true });
});

// ---------------------------------------------------------------- 방장이 하는 일

// 방 이름 · 만날 길이 고치기. 후보 날짜와 시간대는 고치지 못한다 — 이미 낸 사람의 칸이 어긋난다
rooms.patch('/:id', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  mustHost(room, userId);
  const body = await readJson(c);
  const name = body.name === undefined ? room.name : line(body, 'name', 1, ROOM_NAME_MAX);
  const length = body.length === undefined ? room.length : minutes(body, 'length', STEP, Math.min(MAX_LENGTH, room.day_to - room.day_from));
  await db.prepare('UPDATE rooms SET name = ?, length = ?, rev = rev + 1 WHERE id = ?').bind(name, length, room.id).run();
  return c.json(await view(db, room.id, userId));
});

// 초대 코드 새로 만들기 — 앞의 코드로는 더 들어오지 못한다
rooms.post('/:id/code', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  mustHost(room, userId);
  await withNewCode((code) => db.prepare('UPDATE rooms SET code = ?, rev = rev + 1 WHERE id = ?').bind(code, room.id).run());
  return c.json(await view(db, room.id, userId));
});

// 시간 확정 · 바꾸기. 날짜는 후보 가운데서, 시각은 그날 안이면 된다
rooms.put('/:id/confirmed', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  mustHost(room, userId);
  const body = await readJson(c);
  if (!isDate(body.date) || !(JSON.parse(room.dates) as string[]).includes(body.date)) {
    throw new ApiError(400, 'invalid_field', 'date: 후보 날짜 가운데 하나여야 합니다');
  }
  const start = minutes(body, 'start', 0, DAY_MINUTES - STEP);
  const confirmed = {
    date: body.date,
    start,
    length: body.length === undefined ? Math.min(room.length, DAY_MINUTES - start) : minutes(body, 'length', STEP, Math.min(MAX_LENGTH, DAY_MINUTES - start)),
    place: optional(body, 'place', PLACE_MAX),
    note: optional(body, 'note', NOTE_MAX),
    at: nowIso(),
  };
  await db.prepare('UPDATE rooms SET confirmed = ?, rev = rev + 1 WHERE id = ?').bind(JSON.stringify(confirmed), room.id).run();
  return c.json(await view(db, room.id, userId));
});

// 확정 취소
rooms.delete('/:id/confirmed', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  mustHost(room, userId);
  await db.prepare('UPDATE rooms SET confirmed = NULL, rev = rev + 1 WHERE id = ?').bind(room.id).run();
  return c.json(await view(db, room.id, userId));
});

// 참여자 내보내기 — 초대 코드도 새로 만든다. 그대로 두면 내보낸 사람이 같은 코드로 다시 들어온다
rooms.delete('/:id/members/:memberId', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  mustHost(room, userId);
  const memberId = c.req.param('memberId');
  const member = await db.prepare('SELECT user_id FROM room_members WHERE room_id = ? AND id = ?').bind(room.id, memberId).first<{ user_id: string }>();
  if (!member) throw new ApiError(404, 'member_not_found', '이미 방에 없는 사람입니다');
  if (member.user_id === userId) throw new ApiError(400, 'invalid_field', '나 자신은 내보낼 수 없습니다. 방에서 나가기를 써 주세요');
  await withNewCode((code) =>
    db.batch([
      db.prepare('DELETE FROM room_members WHERE room_id = ? AND id = ?').bind(room.id, memberId),
      db.prepare('UPDATE rooms SET code = ?, rev = rev + 1 WHERE id = ?').bind(code, room.id),
    ]),
  );
  return c.json(await view(db, room.id, userId));
});

// 방 닫기 — 방과 모든 참여자의 이름표 · 되는 시간을 지운다
rooms.delete('/:id', async (c) => {
  const db = c.env.DB;
  const userId = c.get('userId');
  const room = await myRoom(db, c.req.param('id'), userId);
  mustHost(room, userId);
  await db.batch([
    db.prepare('DELETE FROM room_members WHERE room_id = ?').bind(room.id),
    db.prepare('DELETE FROM rooms WHERE id = ?').bind(room.id),
  ]);
  return c.json({ ok: true });
});

/** 하루 한 번 — 마지막 후보 날짜에서 KEEP_DAYS 가 지난 방을 참여자와 함께 지운다. */
export async function purgeRooms(db: D1Database): Promise<void> {
  const now = nowIso();
  await db.batch([
    db.prepare('DELETE FROM room_members WHERE room_id IN (SELECT id FROM rooms WHERE expires_at < ?)').bind(now),
    db.prepare('DELETE FROM rooms WHERE expires_at < ?').bind(now),
  ]);
}
