import { env } from 'cloudflare:workers';
import { describe, expect, it } from 'vitest';
import { MAX_DATES, MAX_MEMBERS, MAX_ROOMS, purgeRooms } from '../src/routes/rooms';
import { api, linkPhone, registerUser } from './helpers';

// 팀플 방 (요구사항정의서 F16) — 방 만들기 → 초대 코드로 들어오기 → 되는 시간 내기 → 방장이 확정.

/** 한국 날짜 — 오늘에서 n 일 뒤 */
const day = (n: number) => new Date(Date.now() + 9 * 3_600_000 + n * 86_400_000).toISOString().slice(0, 10);
const DATES = [day(3), day(4), day(5)];
/** 10:00~12:00 — 하루에 네 칸 */
const BASE = { name: '캡스톤 3조', dates: DATES, from: 600, to: 720, length: 60 };
const card = (name: string, more: Record<string, string> = {}) => ({ name, ...more });

type Member = { id: string; name: string; dept: string; sid: string; isHost: boolean; isMe: boolean; slots: Record<string, string> | null; answeredAt: string | null };

async function createRoom(token: string, more: Record<string, unknown> = {}) {
  const res = await api('POST', '/v1/rooms', { token, body: { ...BASE, me: card('유진', { dept: '인공지능학부', sid: '22학번' }), ...more } });
  if (res.status !== 201) throw new Error(`방 만들기 실패: ${res.status} ${JSON.stringify(res.json)}`);
  return res.json.room;
}

async function join(token: string, code: string, name = '도윤') {
  return api('POST', '/v1/rooms/join', { token, body: { code, me: card(name) } });
}

/** 방장 + 들어온 한 사람 */
async function pair() {
  const host = await registerUser();
  const guest = await registerUser();
  const room = await createRoom(host.token);
  const joined = await join(guest.token, room.code);
  if (joined.status !== 201) throw new Error(`들어가기 실패: ${joined.status}`);
  return { host, guest, room: joined.json.room, id: room.id as string, code: room.code as string };
}

const view = async (token: string, id: string) => (await api('GET', `/v1/rooms/${id}`, { token })).json.room;
const names = (room: { members: Member[] }) => room.members.map((m) => m.name);

describe('방 만들기', () => {
  it('만든 사람이 방장이 되고 초대 코드를 받는다', async () => {
    const host = await registerUser();
    const room = await createRoom(host.token, { dates: [day(5), day(3), day(3), day(4)] });
    expect(room).toMatchObject({ name: '캡스톤 3조', dates: DATES, from: 600, to: 720, length: 60, confirmed: null, rev: 1, isHost: true });
    expect(room.code).toMatch(/^[A-HJ-NP-Z2-9]{8}$/);
    expect(room.members).toHaveLength(1);
    expect(room.members[0]).toMatchObject({ name: '유진', dept: '인공지능학부', sid: '22학번', isHost: true, isMe: true, slots: null, answeredAt: null });
    // 방을 지울 날 = 마지막 후보 날짜가 끝나고 14일 뒤 (한국 시각)
    expect(room.expiresAt).toBe(new Date(Date.parse(`${day(5)}T00:00:00+09:00`) + 15 * 86_400_000).toISOString());
  });

  it('참여자에게 서버의 사용자 번호를 내보이지 않는다', async () => {
    const { host, guest, id } = await pair();
    const text = JSON.stringify(await view(guest.token, id));
    expect(text).not.toContain(host.id);
    expect(text).not.toContain(guest.id);
  });

  it('이름표는 이름만 꼭 있으면 된다 — 줄바꿈과 겹친 빈칸은 한 칸으로', async () => {
    const host = await registerUser();
    const room = await createRoom(host.token, { name: '  알고리즘\n 스터디  ', me: { name: ' 김 \t 유진 ' } });
    expect(room.name).toBe('알고리즘 스터디');
    expect(room.members[0]).toMatchObject({ name: '김 유진', dept: '', sid: '' });
  });

  it('맞지 않는 값은 400', async () => {
    const { token } = await registerUser();
    const bad: Record<string, unknown>[] = [
      { name: '' },
      { name: '가'.repeat(41) },
      { dates: [] },
      { dates: Array.from({ length: MAX_DATES + 1 }, (_, i) => day(i + 1)) },
      { dates: [day(-3)] },
      { dates: [day(200)] },
      { dates: ['2027-02-30'] },
      { dates: 'tomorrow' },
      { from: 605 },
      { from: 720, to: 720 },
      { to: 1470 },
      { length: 45 },
      { length: 150 }, // 시간대(2시간)보다 길다
      { me: {} },
      { me: { name: '가'.repeat(21) } },
      { me: { name: '유진', sid: '1'.repeat(13) } },
      { me: 'haram' },
    ];
    for (const more of bad) {
      const res = await api('POST', '/v1/rooms', { token, body: { ...BASE, me: card('유진'), ...more } });
      expect(res.status, JSON.stringify(more)).toBe(400);
      expect(res.json.error.code).toBe('invalid_field');
    }
    expect((await api('GET', '/v1/rooms', { token })).json.rooms).toEqual([]);
  });

  it('오늘과 하루 꽉 찬 시간대도 고를 수 있다', async () => {
    const { token } = await registerUser();
    const room = await createRoom(token, { dates: [day(0)], from: 0, to: 1440, length: 480 });
    expect(room).toMatchObject({ dates: [day(0)], from: 0, to: 1440, length: 480 });
  });

  it(`한 사람이 들어 있을 수 있는 방은 ${MAX_ROOMS}개까지`, async () => {
    const host = await registerUser();
    const other = await registerUser();
    const theirs = await createRoom(other.token);
    for (let i = 0; i < MAX_ROOMS; i++) await createRoom(host.token, { name: `방 ${i}` });
    const more = await api('POST', '/v1/rooms', { token: host.token, body: { ...BASE, me: card('유진') } });
    expect(more.status).toBe(409);
    expect(more.json.error.code).toBe('too_many_rooms');
    expect((await join(host.token, theirs.code)).json.error.code).toBe('too_many_rooms');
  });

  it('등록하지 않은 기기는 401', async () => {
    expect((await api('POST', '/v1/rooms', { body: BASE })).status).toBe(401);
    expect((await api('GET', '/v1/rooms')).status).toBe(401);
  });
});

describe('초대 코드로 들어가기', () => {
  it('들어가면 참여자가 되고, 다시 넣어도 한 번만 들어간다', async () => {
    const { guest, room, code, id } = await pair();
    expect(room.isHost).toBe(false);
    expect(names(room)).toEqual(['유진', '도윤']);
    expect(room.members.map((m: Member) => m.isMe)).toEqual([false, true]);
    expect(room.rev).toBe(2);

    const again = await join(guest.token, code, '다른 이름');
    expect(again.status).toBe(200);
    expect(names(again.json.room)).toEqual(['유진', '도윤']);
    expect((await view(guest.token, id)).rev).toBe(2);
  });

  it('소문자 · 빈칸 · 줄표가 섞여도 같은 코드다', async () => {
    const host = await registerUser();
    const guest = await registerUser();
    const room = await createRoom(host.token);
    const typed = ` ${room.code.slice(0, 4).toLowerCase()}-${room.code.slice(4)} `;
    expect((await join(guest.token, typed)).status).toBe(201);
  });

  it('없는 코드는 404', async () => {
    const { token } = await registerUser();
    for (const code of ['ZZZZZZZZ', 'ABC', '', 42]) {
      const res = await api('POST', '/v1/rooms/join', { token, body: { code, me: card('도윤') } });
      expect(res.status, String(code)).toBe(404);
      expect(res.json.error.code).toBe('code_not_found');
    }
  });

  it('이름이 없으면 들어가지 못한다', async () => {
    const host = await registerUser();
    const guest = await registerUser();
    const room = await createRoom(host.token);
    expect((await api('POST', '/v1/rooms/join', { token: guest.token, body: { code: room.code } })).status).toBe(400);
    expect((await view(host.token, room.id)).members).toHaveLength(1);
  });

  it(`한 방에는 ${MAX_MEMBERS}명까지`, async () => {
    const host = await registerUser();
    const room = await createRoom(host.token);
    for (let i = 1; i < MAX_MEMBERS; i++) {
      expect((await join((await registerUser()).token, room.code, `팀원 ${i}`)).status).toBe(201);
    }
    const late = await registerUser();
    const res = await join(late.token, room.code);
    expect(res.status).toBe(409);
    expect(res.json.error.code).toBe('room_full');
    expect((await view(host.token, room.id)).members).toHaveLength(MAX_MEMBERS);
  });

  it('방 사람이 아니면 방이 있는지도 알 수 없다', async () => {
    const { id } = await pair();
    const stranger = await registerUser();
    const calls: [string, string, unknown?][] = [
      ['GET', ''],
      ['PUT', '/me', { name: '몰래' }],
      ['DELETE', '/me'],
      ['PATCH', '', { name: '바꿈' }],
      ['POST', '/code'],
      ['PUT', '/confirmed', { date: DATES[0], start: 600 }],
      ['DELETE', '/confirmed'],
      ['DELETE', ''],
    ];
    for (const [method, path, body] of calls) {
      const res = await api(method, `/v1/rooms/${id}${path}`, { token: stranger.token, body });
      expect(res.status, `${method} ${path}`).toBe(404);
      expect(res.json.error.code).toBe('room_not_found');
    }
    expect((await api('GET', '/v1/rooms/no-such-room', { token: stranger.token })).status).toBe(404);
  });
});

describe('내가 들어 있는 방', () => {
  it('내 방만 보인다 — 새로 만든 것 먼저', async () => {
    const { host, guest, id } = await pair();
    const second = await createRoom(guest.token, { name: '둘째 방' });
    const mine = (await api('GET', '/v1/rooms', { token: guest.token })).json.rooms;
    expect(mine.map((r: { id: string }) => r.id).sort()).toEqual([id, second.id].sort());
    expect(mine.find((r: { id: string }) => r.id === id)).toMatchObject({ name: '캡스톤 3조', isHost: false, rev: 2, dates: DATES });
    expect(mine.find((r: { id: string }) => r.id === second.id)).toMatchObject({ isHost: true, rev: 1 });
    expect(mine[0].members).toBeUndefined(); // 참여자는 방을 열 때만 준다
    expect((await api('GET', '/v1/rooms', { token: host.token })).json.rooms).toHaveLength(1);
  });

  it('rev 를 붙여 물으면 바뀐 것이 없을 때 짧게 답한다', async () => {
    const { host, guest, id } = await pair();
    expect((await api('GET', `/v1/rooms/${id}?rev=2`, { token: host.token })).json).toEqual({ same: true, rev: 2 });
    await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { slots: { [DATES[0]!]: '1100' } } });
    const changed = (await api('GET', `/v1/rooms/${id}?rev=2`, { token: host.token })).json;
    expect(changed.room.rev).toBe(3);
    expect(changed.room.members).toHaveLength(2);
  });
});

describe('되는 시간 내기', () => {
  it('낸 것이 방 사람 모두에게 보인다 — 빠진 날짜는 안 되는 것으로 채운다', async () => {
    const { host, guest, id } = await pair();
    const res = await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { slots: { [DATES[0]!]: '1100', [DATES[2]!]: '0011' } } });
    expect(res.status).toBe(200);
    const seen = (await view(host.token, id)).members as Member[];
    expect(seen[0]).toMatchObject({ name: '유진', slots: null, answeredAt: null });
    expect(seen[1]!.slots).toEqual({ [DATES[0]!]: '1100', [DATES[1]!]: '0000', [DATES[2]!]: '0011' });
    expect(seen[1]!.answeredAt).toMatch(/^\d{4}-\d{2}-\d{2}T/);
  });

  it('다시 내면 바뀌고, 거두면 아직 내지 않은 것이 된다', async () => {
    const { guest, id } = await pair();
    const put = (slots: unknown) => api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { slots } });
    await put({ [DATES[0]!]: '1111' });
    expect((await put({ [DATES[1]!]: '0001' })).json.room.members[1].slots).toEqual({ [DATES[0]!]: '0000', [DATES[1]!]: '0001', [DATES[2]!]: '0000' });
    const withdrawn = (await put(null)).json.room.members[1];
    expect(withdrawn).toMatchObject({ slots: null, answeredAt: null });
  });

  it('방의 날짜 · 칸 수와 맞지 않으면 400', async () => {
    const { guest, id } = await pair();
    const bad = [{ [DATES[0]!]: '110' }, { [DATES[0]!]: '11000' }, { [DATES[0]!]: '11x0' }, { [day(9)]: '1100' }, { [DATES[0]!]: 1100 }, ['1100'], 'all'];
    for (const slots of bad) {
      const res = await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { slots } });
      expect(res.status, JSON.stringify(slots)).toBe(400);
    }
    expect((await view(guest.token, id)).members[1].slots).toBeNull();
  });

  it('이름표를 고칠 수 있다 — 되는 시간은 그대로', async () => {
    const { guest, id } = await pair();
    await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { slots: { [DATES[0]!]: '1100' } } });
    const res = await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { name: '이도윤', dept: '소프트웨어공학과', sid: '23학번' } });
    expect(res.json.room.members[1]).toMatchObject({ name: '이도윤', dept: '소프트웨어공학과', sid: '23학번' });
    expect(res.json.room.members[1].slots[DATES[0]!]).toBe('1100');
    expect((await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { name: ' ' } })).status).toBe(400);
    expect((await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: {} })).status).toBe(400);
  });
});

describe('방장이 하는 일', () => {
  it('시간을 확정하고, 바꾸고, 취소한다', async () => {
    const { host, guest, id } = await pair();
    const res = await api('PUT', `/v1/rooms/${id}/confirmed`, { token: host.token, body: { date: DATES[1], start: 630, place: ' 공대 7호관 \n 302호 ', note: '노트북 지참' } });
    expect(res.status).toBe(200);
    expect(res.json.room.confirmed).toMatchObject({ date: DATES[1], start: 630, length: 60, place: '공대 7호관 302호', note: '노트북 지참' });
    const first = (await view(guest.token, id)).confirmed;
    expect(first.at).toMatch(/^\d{4}-\d{2}-\d{2}T/);

    const moved = await api('PUT', `/v1/rooms/${id}/confirmed`, { token: host.token, body: { date: DATES[0], start: 600, length: 90 } });
    expect(moved.json.room.confirmed).toMatchObject({ date: DATES[0], start: 600, length: 90, place: '', note: '' });

    const cleared = await api('DELETE', `/v1/rooms/${id}/confirmed`, { token: host.token });
    expect(cleared.json.room.confirmed).toBeNull();
    expect(cleared.json.room.rev).toBe(5);
  });

  it('후보에 없는 날짜 · 30분 단위가 아닌 시각은 확정하지 못한다', async () => {
    const { host, id } = await pair();
    const bad = [{ date: day(9), start: 600 }, { date: DATES[0], start: 615 }, { date: DATES[0] }, { date: DATES[0], start: 1380, length: 120 }, { date: DATES[0], start: 600, place: '가'.repeat(61) }];
    for (const body of bad) {
      expect((await api('PUT', `/v1/rooms/${id}/confirmed`, { token: host.token, body })).status, JSON.stringify(body)).toBe(400);
    }
    expect((await view(host.token, id)).confirmed).toBeNull();
  });

  it('참여자는 방장의 일을 하지 못한다', async () => {
    const { host, guest, room, id } = await pair();
    const hostMember = (room.members as Member[]).find((m) => m.isHost)!;
    const calls: [string, string, unknown?][] = [
      ['PUT', '/confirmed', { date: DATES[0], start: 600 }],
      ['DELETE', '/confirmed'],
      ['PATCH', '', { name: '내 방' }],
      ['POST', '/code'],
      ['DELETE', `/members/${hostMember.id}`],
      ['DELETE', ''],
    ];
    for (const [method, path, body] of calls) {
      const res = await api(method, `/v1/rooms/${id}${path}`, { token: guest.token, body });
      expect(res.status, `${method} ${path}`).toBe(403);
      expect(res.json.error.code).toBe('not_host');
    }
    expect(await view(host.token, id)).toMatchObject({ name: '캡스톤 3조', rev: 2 });
  });

  it('방 이름과 만날 길이를 고친다', async () => {
    const { host, id } = await pair();
    const res = await api('PATCH', `/v1/rooms/${id}`, { token: host.token, body: { name: '캡스톤 최종 발표 준비', length: 120 } });
    expect(res.json.room).toMatchObject({ name: '캡스톤 최종 발표 준비', length: 120, rev: 3 });
    expect((await api('PATCH', `/v1/rooms/${id}`, { token: host.token, body: { length: 150 } })).status).toBe(400);
    expect((await api('PATCH', `/v1/rooms/${id}`, { token: host.token, body: { name: '' } })).status).toBe(400);
  });

  it('초대 코드를 새로 만들면 앞의 코드로는 들어오지 못한다', async () => {
    const { host, code, id } = await pair();
    const fresh = (await api('POST', `/v1/rooms/${id}/code`, { token: host.token })).json.room.code;
    expect(fresh).not.toBe(code);
    const late = await registerUser();
    expect((await join(late.token, code)).status).toBe(404);
    expect((await join(late.token, fresh)).status).toBe(201);
  });

  it('내보낸 사람은 방을 볼 수 없고, 예전 코드로 다시 들어오지 못한다', async () => {
    const { host, guest, room, code, id } = await pair();
    const member = (room.members as Member[]).find((m) => m.isMe)!;
    const res = await api('DELETE', `/v1/rooms/${id}/members/${member.id}`, { token: host.token });
    expect(names(res.json.room)).toEqual(['유진']);
    expect(res.json.room.code).not.toBe(code);
    expect((await api('GET', `/v1/rooms/${id}`, { token: guest.token })).status).toBe(404);
    expect((await api('GET', '/v1/rooms', { token: guest.token })).json.rooms).toEqual([]);
    expect((await join(guest.token, code)).status).toBe(404);

    expect((await api('DELETE', `/v1/rooms/${id}/members/${member.id}`, { token: host.token })).status).toBe(404);
    const me = (res.json.room.members as Member[])[0]!;
    expect((await api('DELETE', `/v1/rooms/${id}/members/${me.id}`, { token: host.token })).status).toBe(400);
  });

  it('방을 닫으면 방과 모두의 이름표 · 되는 시간이 사라진다', async () => {
    const { host, guest, id } = await pair();
    expect((await api('DELETE', `/v1/rooms/${id}`, { token: host.token })).json).toEqual({ ok: true });
    expect((await api('GET', `/v1/rooms/${id}`, { token: guest.token })).status).toBe(404);
    expect(await env.DB.prepare('SELECT count(*) AS n FROM room_members WHERE room_id = ?').bind(id).first('n')).toBe(0);
    expect(await env.DB.prepare('SELECT count(*) AS n FROM rooms WHERE id = ?').bind(id).first('n')).toBe(0);
  });
});

describe('방에서 나가기', () => {
  it('나가면 내 이름표와 되는 시간이 바로 지워진다', async () => {
    const { host, guest, id } = await pair();
    await api('PUT', `/v1/rooms/${id}/me`, { token: guest.token, body: { slots: { [DATES[0]!]: '1111' } } });
    expect((await api('DELETE', `/v1/rooms/${id}/me`, { token: guest.token })).json).toEqual({ ok: true });
    expect(await env.DB.prepare('SELECT count(*) AS n FROM room_members WHERE user_id = ?').bind(guest.id).first('n')).toBe(0);
    const left = await view(host.token, id);
    expect(names(left)).toEqual(['유진']);
    expect(left.rev).toBe(4);
    expect((await api('GET', `/v1/rooms/${id}`, { token: guest.token })).status).toBe(404);
  });

  it('방장이 나가면 가장 먼저 들어온 사람이 방장이 된다', async () => {
    const { host, guest, code, id } = await pair();
    const third = await registerUser();
    await join(third.token, code, '지훈');
    await api('DELETE', `/v1/rooms/${id}/me`, { token: host.token });
    const room = await view(guest.token, id);
    expect(room.isHost).toBe(true);
    expect(room.members.map((m: Member) => [m.name, m.isHost])).toEqual([['도윤', true], ['지훈', false]]);
    expect((await view(third.token, id)).isHost).toBe(false);
  });

  it('혼자 남은 방에서 나가면 방도 사라진다', async () => {
    const host = await registerUser();
    const room = await createRoom(host.token);
    await api('DELETE', `/v1/rooms/${room.id}/me`, { token: host.token });
    expect(await env.DB.prepare('SELECT count(*) AS n FROM rooms WHERE id = ?').bind(room.id).first('n')).toBe(0);
    const late = await registerUser();
    expect((await join(late.token, room.code)).status).toBe(404);
  });
});

describe('서버에서 내 것 모두 지우기', () => {
  it('모든 방에서 나가고 익명 사용자까지 사라진다', async () => {
    const { host, guest, id } = await pair();
    const alone = await createRoom(host.token, { name: '혼자 만든 방' });
    const other = await createRoom(guest.token, { name: '남의 방', me: card('도윤') });
    expect((await join(host.token, other.code, '유진')).status).toBe(201);

    expect((await api('DELETE', '/v1/rooms', { token: host.token })).json).toEqual({ ok: true });
    expect((await api('GET', '/v1/rooms', { token: host.token })).status).toBe(401);
    expect(await env.DB.prepare('SELECT count(*) AS n FROM users WHERE id = ?').bind(host.id).first('n')).toBe(0);
    expect(await env.DB.prepare('SELECT count(*) AS n FROM room_members WHERE user_id = ?').bind(host.id).first('n')).toBe(0);
    expect(await env.DB.prepare('SELECT count(*) AS n FROM rooms WHERE id = ?').bind(alone.id).first('n')).toBe(0);

    // 다른 사람이 남은 방은 남고, 방장이 넘어간다
    const kept = await view(guest.token, id);
    expect(kept.isHost).toBe(true);
    expect(names(kept)).toEqual(['도윤']);
    expect(names(await view(guest.token, other.id))).toEqual(['도윤']);
  });

  it('휴대폰을 연결해 둔 기기라면 사용자는 남긴다', async () => {
    const user = await registerUser();
    await linkPhone(user.token);
    await createRoom(user.token);
    await api('DELETE', '/v1/rooms', { token: user.token });
    expect((await api('GET', '/v1/rooms', { token: user.token })).json.rooms).toEqual([]);
    expect((await api('GET', '/v1/phones', { token: user.token })).json.phones).toHaveLength(1);
  });
});

describe('지난 방 치우기', () => {
  it('지울 날이 지난 방만 참여자와 함께 지운다', async () => {
    const { host, guest, id } = await pair();
    const fresh = await createRoom(host.token, { name: '아직 남을 방' });
    await env.DB.prepare('UPDATE rooms SET expires_at = ? WHERE id = ?').bind(new Date(Date.now() - 60_000).toISOString(), id).run();
    await purgeRooms(env.DB);
    expect((await api('GET', `/v1/rooms/${id}`, { token: guest.token })).status).toBe(404);
    expect(await env.DB.prepare('SELECT count(*) AS n FROM room_members WHERE room_id = ?').bind(id).first('n')).toBe(0);
    expect((await api('GET', '/v1/rooms', { token: host.token })).json.rooms.map((r: { id: string }) => r.id)).toEqual([fresh.id]);
  });
});
