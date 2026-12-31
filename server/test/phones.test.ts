import { env } from 'cloudflare:workers';
import { describe, expect, it } from 'vitest';
import { purge } from '../src/notices';
import { api, linkPhone, minutes, newPhone, notice, registerUser, sync, type Item, type TestPhone } from './helpers';

const newCode = async (token: string): Promise<string> => (await api('POST', '/v1/phones/code', { token })).json.code;

describe('휴대폰 연결', () => {
  it('코드 넣기 → PC 에 이름과 확인 숫자가 뜨고 → 허용하면 연결된다', async () => {
    const { token } = await registerUser();
    const made = await api('POST', '/v1/phones/code', { token });
    expect(made.status).toBe(201);
    expect(made.json.code).toMatch(/^[A-HJ-NP-Z2-9]{8}$/);
    expect((await api('GET', '/v1/phones', { token })).json).toEqual({
      phones: [],
      code: { waiting: null },
    });

    const phone = newPhone('갤럭시');
    expect((await phone.call('GET')).json).toEqual({ state: 'none' });
    const claimed = await phone.call('POST', '/claim', { code: made.json.code, name: '갤럭시' });
    expect(claimed.json).toEqual({ state: 'waiting', name: '갤럭시', check: expect.stringMatching(/^\d\d$/) });
    expect((await phone.call('GET')).json).toEqual(claimed.json);
    expect((await phone.call('GET', '/home')).status).toBe(401); // 허용 전에는 아무것도 못 본다

    const seen = (await api('GET', '/v1/phones', { token })).json.code.waiting;
    expect(seen).toEqual({ name: '갤럭시', check: claimed.json.check });
    const allowed = await api('POST', '/v1/phones/allow', { token, body: { check: seen.check } });
    expect(allowed.json.phones).toEqual([
      { id: expect.any(String), name: '갤럭시', linkedAt: expect.any(String), lastSeenAt: expect.any(String), push: false },
    ]);
    expect((await phone.call('GET')).json).toMatchObject({ state: 'linked', name: '갤럭시', push: false });
    expect((await api('GET', '/v1/phones', { token })).json.code).toBeNull(); // 코드는 다 썼다
  });

  it('쿠키는 스크립트가 못 읽고, 다른 사이트에서 온 요청에는 붙지 않는다', async () => {
    const { token } = await registerUser();
    const phone = newPhone();
    const res = await phone.call('POST', '/claim', { code: await newCode(token), name: '아이폰' });
    const cookie = res.headers.get('Set-Cookie')!;
    expect(cookie).toMatch(/^__Host-phone=[A-Za-z0-9_-]{43};/);
    for (const part of ['HttpOnly', 'Secure', 'SameSite=Strict', 'Path=/']) expect(cookie).toContain(part);
    const secret = cookie.slice('__Host-phone='.length, cookie.indexOf(';'));
    const row = await env.DB.prepare('SELECT * FROM phone_codes WHERE claim_name = ? ORDER BY expires_at DESC').bind('아이폰').first();
    expect(JSON.stringify(row)).not.toContain(secret); // 서버에는 해시만
  });

  it('코드는 한 번만 쓰인다 · 소문자와 빼기표를 넣어도 된다', async () => {
    const { token } = await registerUser();
    const code = await newCode(token);
    const typed = `${code.slice(0, 4)}-${code.slice(4)}`.toLowerCase();
    expect((await newPhone().call('POST', '/claim', { code: typed, name: '첫째' })).status).toBe(200);
    const second = await newPhone().call('POST', '/claim', { code, name: '둘째' });
    expect(second.status).toBe(404);
    expect(second.json.error.code).toBe('code_not_found');
    expect((await api('GET', '/v1/phones', { token })).json.code.waiting.name).toBe('첫째');
  });

  it('5분이 지난 코드 · 새로 만들기 전의 코드 · 취소한 코드는 못 쓴다', async () => {
    const { token, id } = await registerUser();
    const old = await newCode(token);
    const latest = await newCode(token);
    expect((await newPhone().call('POST', '/claim', { code: old, name: '폰' })).status).toBe(404);

    await env.DB.prepare('UPDATE phone_codes SET expires_at = ? WHERE user_id = ?').bind(minutes(-0.1), id).run();
    expect((await newPhone().call('POST', '/claim', { code: latest, name: '폰' })).status).toBe(404);
    expect((await api('GET', '/v1/phones', { token })).json.code).toBeNull();

    const canceled = await newCode(token);
    await api('DELETE', '/v1/phones/code', { token });
    expect((await newPhone().call('POST', '/claim', { code: canceled, name: '폰' })).status).toBe(404);
  });

  it('거절하면 연결되지 않는다 · 확인 숫자가 다르면 허용되지 않는다', async () => {
    const { token } = await registerUser();
    const phone = newPhone();
    const { check } = (await phone.call('POST', '/claim', { code: await newCode(token), name: '폰' })).json;
    const wrong = await api('POST', '/v1/phones/allow', { token, body: { check: check === '10' ? '11' : '10' } });
    expect(wrong.status).toBe(409);
    expect(wrong.json.error.code).toBe('nothing_waiting');

    await api('DELETE', '/v1/phones/code', { token });
    expect((await phone.call('GET')).json).toEqual({ state: 'none' });
    expect((await api('POST', '/v1/phones/allow', { token, body: { check } })).status).toBe(409);
  });

  it('남의 휴대폰은 허용하거나 끊을 수 없다', async () => {
    const [mine, other] = [await registerUser(), await registerUser()];
    const { check } = (await newPhone().call('POST', '/claim', { code: await newCode(mine.token), name: '폰' })).json;
    expect((await api('POST', '/v1/phones/allow', { token: other.token, body: { check } })).status).toBe(409);
    await api('POST', '/v1/phones/allow', { token: mine.token, body: { check } });
    const [{ id }] = (await api('GET', '/v1/phones', { token: mine.token })).json.phones;
    await api('DELETE', `/v1/phones/${id}`, { token: other.token });
    expect((await api('GET', '/v1/phones', { token: mine.token })).json.phones).toHaveLength(1);
  });

  it('PC 에서 끊으면 휴대폰은 바로 아무것도 못 본다', async () => {
    const { token } = await registerUser();
    const { phone, id } = await linkPhone(token);
    expect((await phone.call('GET', '/home')).status).toBe(200);
    expect((await api('DELETE', `/v1/phones/${id}`, { token })).json.phones).toEqual([]);
    expect((await phone.call('GET')).json).toEqual({ state: 'none' });
    expect((await phone.call('GET', '/home')).status).toBe(401);
  });

  it('휴대폰에서 끊으면 쿠키도 지워진다', async () => {
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    expect((await phone.call('DELETE')).json).toEqual({ state: 'none' });
    expect(phone.cookie()).toBeUndefined();
    expect((await api('GET', '/v1/phones', { token })).json.phones).toEqual([]);
  });

  it('같은 휴대폰을 다른 PC 에 연결하면 옮겨 간다 — 허용하기 전까지는 앞의 연결이 산다', async () => {
    const [first, second] = [await registerUser(), await registerUser()];
    const { phone } = await linkPhone(first.token);
    await sync(first.token, { items: [notice('a')] });
    const { check } = (await phone.call('POST', '/claim', { code: await newCode(second.token), name: '아이폰' })).json;
    expect((await phone.call('GET')).json.state).toBe('waiting');
    expect((await phone.call('GET', '/home')).status).toBe(200);
    await api('POST', '/v1/phones/allow', { token: second.token, body: { check } });
    expect((await phone.call('GET')).json.state).toBe('linked');
    expect((await api('GET', '/v1/phones', { token: first.token })).json.phones).toEqual([]);
    expect((await api('GET', '/v1/phones', { token: second.token })).json.phones).toHaveLength(1);
    // 앞 PC 에는 휴대폰이 남지 않았으니 그 PC 의 알림도 바로 지운다
    expect(await env.DB.prepare('SELECT count(*) AS n FROM notices WHERE user_id = ?').bind(first.id).first('n')).toBe(0);
  });

  it('마지막으로 연 때는 날이 바뀐 뒤 처음 열 때 적는다', async () => {
    const { token } = await registerUser();
    const { phone, id } = await linkPhone(token);
    const seen = async () => (await api('GET', '/v1/phones', { token })).json.phones[0].lastSeenAt as string;
    const set = (at: string) => env.DB.prepare('UPDATE phones SET last_seen_at = ? WHERE id = ?').bind(at, id).run();
    const midnight = Math.floor((Date.now() + 9 * 3600_000) / 86_400_000) * 86_400_000 - 9 * 3600_000; // 오늘 0시(한국)

    const today = new Date(midnight).toISOString();
    await set(today);
    expect((await phone.call('GET')).headers.get('Set-Cookie')).toBeNull();
    expect(await seen()).toBe(today);

    await set(new Date(midnight - 1).toISOString()); // 어젯밤 23:59:59
    expect((await phone.call('GET')).headers.get('Set-Cookie')).toContain('Max-Age=34560000');
    await expect.poll(seen).not.toBe(new Date(midnight - 1).toISOString());
    expect(Date.parse(await seen())).toBeGreaterThan(Date.now() - 5000);
  });

  it('다섯 대까지만', async () => {
    const { token } = await registerUser();
    for (let i = 0; i < 5; i++) await linkPhone(token);
    const res = await api('POST', '/v1/phones/code', { token });
    expect(res.status).toBe(409);
    expect(res.json.error.code).toBe('too_many_phones');
  });

  it('모두 끊고 지우기 — 익명 사용자까지 사라진다. 팀플 방에 있으면 사용자는 남긴다', async () => {
    const alone = await registerUser();
    await linkPhone(alone.token);
    await sync(alone.token, { items: [notice('a', { at: minutes(-5) })], data: { schedule: { events: [] } } });
    expect((await api('DELETE', '/v1/phones', { token: alone.token })).json).toEqual({ phones: [] });
    for (const table of ['phones', 'phone_codes', 'phone_picks', 'notices']) {
      expect(await env.DB.prepare(`SELECT count(*) AS n FROM ${table} WHERE user_id = ?`).bind(alone.id).first('n'), table).toBe(0);
    }
    expect((await api('GET', '/v1/users/me', { token: alone.token })).status).toBe(401);

    const teamed = await registerUser();
    const tomorrow = new Date(Date.now() + 33 * 3_600_000).toISOString().slice(0, 10); // 한국 날짜로 내일
    const room = await api('POST', '/v1/rooms', {
      token: teamed.token,
      body: { name: '방', dates: [tomorrow], from: 600, to: 720, length: 60, me: { name: '나' } },
    });
    expect(room.status).toBe(201);
    await api('DELETE', '/v1/phones', { token: teamed.token });
    expect((await api('GET', '/v1/users/me', { token: teamed.token })).status).toBe(200);
    expect((await api('GET', '/v1/rooms', { token: teamed.token })).json.rooms).toHaveLength(1);
  });

  it('PC 쪽은 토큰, 휴대폰 쪽은 쿠키가 있어야 하고 다른 사이트에서는 바꿀 수 없다', async () => {
    expect((await api('GET', '/v1/phones')).status).toBe(401);
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    const foreign = await phone.call('DELETE', '', undefined, 'https://evil.test');
    expect(foreign.status).toBe(403);
    expect((await phone.call('GET')).json.state).toBe('linked');
  });
});

describe('알림 목록', () => {
  const list = async (phone: { call: (m: string, p: string) => Promise<{ json: { items: Item[] } }> }) =>
    (await phone.call('GET', '/home')).json.items.map((n) => n.id);

  it('올린 목록이 그대로 보인다 — 새것 먼저, 없는 것은 지워진다', async () => {
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    const items = [notice('old', { at: minutes(-60) }), notice('soon', { at: minutes(60) }), notice('new')];
    expect((await sync(token, { items })).json.phones).toHaveLength(1);
    expect(await list(phone)).toEqual(['soon', 'new', 'old']);

    await sync(token, { items: [{ ...items[2]!, title: '고친 제목' }] });
    const after = (await phone.call('GET', '/home')).json;
    expect(after.items).toEqual([{ id: 'new', kind: 'deadline', title: '고친 제목', body: '내용', at: items[2]!.at }]);
    expect(Date.parse(after.updatedAt)).toBeGreaterThan(Date.now() - 5000);
  });

  it('PC 가 이번에 못 읽은 종류(keep)는 목록에 없어도 남긴다', async () => {
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    const items = [notice('d', { kind: 'deadline' }), notice('a', { kind: 'academic' })];
    await sync(token, { items });
    await sync(token, { items: [], keep: ['academic'] });
    expect(await list(phone)).toEqual(['a']);
  });

  it('바뀐 것이 없다는 연락(items 없음)은 목록을 건드리지 않고 때만 적는다', async () => {
    const { token, id } = await registerUser();
    const { phone } = await linkPhone(token);
    await sync(token, { items: [notice('a')] });
    await env.DB.prepare('UPDATE users SET notices_at = ? WHERE id = ?').bind(minutes(-90), id).run();
    await sync(token);
    const seen = (await phone.call('GET', '/home')).json;
    expect(seen.items).toHaveLength(1);
    expect(Date.parse(seen.updatedAt)).toBeGreaterThan(Date.now() - 5000);
  });

  it('휴대폰이 없으면 받아 두지 않고, 마지막 휴대폰을 끊으면 지운다', async () => {
    const { token, id } = await registerUser();
    const count = () => env.DB.prepare('SELECT count(*) AS n FROM notices WHERE user_id = ?').bind(id).first('n');
    expect((await sync(token, { items: [notice('a')] })).json).toEqual({ phones: [] });
    expect(await count()).toBe(0);

    const [one, two] = [await linkPhone(token), await linkPhone(token)];
    await sync(token, { items: [notice('a')] });
    await api('DELETE', `/v1/phones/${one.id}`, { token });
    expect(await count()).toBe(1);
    await two.phone.call('DELETE');
    expect(await count()).toBe(0);
  });

  it('남의 알림은 보이지 않는다', async () => {
    const [a, b] = [await registerUser(), await registerUser()];
    const [pa, pb] = [await linkPhone(a.token), await linkPhone(b.token)];
    await sync(a.token, { items: [notice('x')] });
    await sync(b.token, { items: [notice('x', { title: '남의 것' })] });
    expect((await pa.phone.call('GET', '/home')).json.items[0].title).toBe('제목 x');
    expect((await pb.phone.call('GET', '/home')).json.items[0].title).toBe('남의 것');
  });

  it('모양이 틀린 것은 400, 너무 많은 것도 400 · 큰 목록(300KB)은 받는다', async () => {
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    const put = (items: unknown[]) => sync(token, { items });
    expect((await put([{ id: 'a' }])).status).toBe(400);
    expect((await put([{ ...notice('a'), at: '어제' }])).status).toBe(400);
    expect((await put([{ ...notice('a'), ring: minutes(5) }])).status).toBe(400); // 울리려면 언제까지인지도 있어야 한다
    expect((await put(Array.from({ length: 601 }, (_, i) => notice(`n${i}`)))).status).toBe(400);
    const big = Array.from({ length: 600 }, (_, i) => notice(`n${i}`, { body: '가나다라마바사'.repeat(20) }));
    expect((await put(big)).status).toBe(200);
    expect(await list(phone)).toHaveLength(600);
  });
});

describe('휴대폰에서 볼 것 고르기', () => {
  const home = async (phone: TestPhone) => (await phone.call('GET', '/home')).json;
  const rows = async (table: string, userId: string) =>
    env.DB.prepare(`SELECT count(*) AS n FROM ${table} WHERE user_id = ?`).bind(userId).first<number>('n');
  const schedule = { events: [{ id: 'c1', title: '"따옴표" 와 한글 🎓', start: '2026-12-31T09:00:00' }] };

  it('고른 종류의 자료만 받아서 그대로 내준다 — 아직 오지 않은 것은 비어 있다', async () => {
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    expect(await home(phone)).toEqual({ items: [], picks: {}, updatedAt: null }); // PC 가 아직 아무것도 보내지 않았다
    await sync(token, { picks: ['schedule', 'assignments'], data: { schedule, graduation: { total: 130 } } });
    const seen = await home(phone);
    expect(seen.picks).toEqual({ schedule, assignments: null });
    expect(Date.parse(seen.updatedAt)).toBeGreaterThan(Date.now() - 5000);
    expect(JSON.stringify(seen)).not.toContain('graduation');
  });

  it('고른 종류의 알림만 받는다', async () => {
    const { token, id } = await registerUser();
    const { phone } = await linkPhone(token);
    const items = [notice('dl:1'), notice('sch:1', { pick: 'scholarships', kind: 'scholarship' })];
    await sync(token, { picks: ['assignments'], items });
    expect((await home(phone)).items.map((n: Item) => n.id)).toEqual(['dl:1']);
    expect(await rows('notices', id)).toBe(1);
  });

  it('끄면 자료와 알림을 그 자리에서 지운다 — 이미 울린 알림도. 고른 것은 그대로다', async () => {
    const { token, id } = await registerUser();
    const { phone } = await linkPhone(token);
    const items = [notice('dl:1'), notice('dl:2'), notice('exam:1', { pick: 'exams', kind: 'exam' })];
    await sync(token, { picks: ['schedule', 'assignments', 'exams'], items, data: { schedule, assignments: { items: [1] }, exams: { items: [2] } } });
    await env.DB.prepare("UPDATE notices SET rang_at = at WHERE user_id = ? AND id = 'dl:1'").bind(id).run();

    await sync(token, { picks: ['schedule', 'exams'] }); // 고른 것만 보내도 된다
    const seen = await home(phone);
    expect(seen.picks).toEqual({ schedule, exams: { items: [2] } });
    expect(seen.items.map((n: Item) => n.id)).toEqual(['exam:1']);
    expect(await rows('phone_picks', id)).toBe(2);

    await sync(token, { picks: ['schedule', 'exams', 'assignments'] }); // 다시 켜면 빈 채로 — 예전 것이 되살아나지 않는다
    expect((await home(phone)).picks.assignments).toBeNull();
    await sync(token, { picks: [] });
    expect(await home(phone)).toMatchObject({ items: [], picks: {} });
  });

  it('바뀐 자료만 보내면 나머지는 그대로 남는다', async () => {
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    await sync(token, { data: { schedule, exams: { items: [1] } } });
    await sync(token, { data: { exams: { items: [2] } } });
    expect((await home(phone)).picks).toMatchObject({ schedule, exams: { items: [2] } });
  });

  it('휴대폰이 없으면 받아 두지 않고, 마지막 휴대폰을 끊으면 고른 것까지 지운다', async () => {
    const { token, id } = await registerUser();
    await sync(token, { data: { schedule } });
    expect(await rows('phone_picks', id)).toBe(0);

    const first = await linkPhone(token);
    await sync(token, { items: [notice('a')], data: { schedule } });
    await api('DELETE', `/v1/phones/${first.id}`, { token });
    expect(await rows('phone_picks', id)).toBe(0);
    const again = await linkPhone(token); // 다시 연결하면 처음부터 — PC 가 보내기 전에는 빈 화면을 '다 받은 것'으로 보이지 않는다
    expect(await home(again.phone)).toEqual({ items: [], picks: {}, updatedAt: null });
  });

  it('남의 자료는 보이지 않고, 남의 고르기에 휩쓸리지 않는다', async () => {
    const [a, b] = [await registerUser(), await registerUser()];
    const [pa, pb] = [await linkPhone(a.token), await linkPhone(b.token)];
    await sync(a.token, { picks: ['schedule'], data: { schedule } });
    await sync(b.token, { picks: ['exams'], data: { exams: { items: ['남의 것'] } } });
    expect((await home(pa.phone)).picks).toEqual({ schedule });
    expect((await home(pb.phone)).picks).toEqual({ exams: { items: ['남의 것'] } });
  });

  it('모양이 틀린 것은 400 · 종류마다 200KB 씩은 받는다', async () => {
    const { token } = await registerUser();
    const { phone } = await linkPhone(token);
    for (const picks of [undefined, 'schedule', [1], ['Schedule'], ["x'; --"], Array(21).fill('a')]) {
      expect((await sync(token, { picks })).status, JSON.stringify(picks)).toBe(400);
    }
    for (const data of ['글', [1], { schedule: 'x'.repeat(257 * 1024) }]) expect((await sync(token, { data })).status).toBe(400);
    const big = { items: ['x'.repeat(200 * 1024)] };
    expect((await sync(token, { data: { schedule: big, exams: big, posts: big, scholarships: big, opportunities: big } })).status).toBe(200);
    const korean = { items: ['가'.repeat(100 * 1024)] }; // 글자로는 100K, 바이트로는 300KB — 크기는 바이트로 센다
    expect((await sync(token, { data: { schedule: korean } })).status).toBe(400);
    expect((await home(phone)).picks.posts).toEqual(big);
  });

  it('PC 를 30일 넘게 켜지 않으면 자료를 지운다. 고른 것은 남아서, 켜면 다시 채워진다', async () => {
    const { token, id } = await registerUser();
    const { phone } = await linkPhone(token);
    await sync(token, { picks: ['schedule', 'exams'], data: { schedule, exams: { items: [1] } } });
    await env.DB.prepare("UPDATE phone_picks SET at = ? WHERE user_id = ? AND pick = 'schedule'").bind(minutes(-31 * 24 * 60), id).run();
    await purge(env.DB);
    expect((await home(phone)).picks).toEqual({ schedule: null, exams: { items: [1] } });
    await sync(token, { picks: ['schedule', 'exams'], data: { schedule } });
    expect((await home(phone)).picks.schedule).toEqual(schedule);

    await env.DB.prepare('UPDATE users SET last_seen_at = ? WHERE id = ?').bind(minutes(-181 * 24 * 60), id).run();
    await purge(env.DB);
    expect(await rows('phone_picks', id)).toBe(0);
    expect(await rows('phones', id)).toBe(0);
  });
});
