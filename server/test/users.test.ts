import { env } from 'cloudflare:workers';
import { describe, expect, it } from 'vitest';
import { purgeUsers } from '../src/routes/users';
import { api, linkPhone, minutes, newToken, registerUser } from './helpers';

describe('익명 등록 · 인증', () => {
  it('처음 등록은 201, 같은 토큰으로 다시 부르면 200 과 같은 사용자', async () => {
    const token = newToken();
    const first = await api('POST', '/v1/users', { token });
    expect(first.status).toBe(201);
    const again = await api('POST', '/v1/users', { token });
    expect(again.status).toBe(200);
    expect(again.json.user.id).toBe(first.json.user.id);
  });

  it('서버에는 토큰이 아니라 해시만 남는다', async () => {
    const { token, id } = await registerUser();
    const row = await env.DB.prepare('SELECT * FROM users WHERE id = ?').bind(id).first<Record<string, unknown>>();
    expect(row).not.toBeNull();
    expect(JSON.stringify(row)).not.toContain(token);
    expect(row!.key_hash).toMatch(/^[0-9a-f]{64}$/);
  });

  it('토큰이 없거나 짧으면 401', async () => {
    expect((await api('POST', '/v1/users')).status).toBe(401);
    expect((await api('POST', '/v1/users', { token: 'short' })).status).toBe(401);
    expect((await api('GET', '/v1/users/me')).json.error.code).toBe('unauthorized');
  });

  it('등록하지 않은 토큰은 401 unknown_user', async () => {
    const res = await api('GET', '/v1/users/me', { token: newToken() });
    expect(res.status).toBe(401);
    expect(res.json.error.code).toBe('unknown_user');
  });

  it('등록한 토큰은 자기 id 를 받는다', async () => {
    const { token, id } = await registerUser();
    const res = await api('GET', '/v1/users/me', { token });
    expect(res.status).toBe(200);
    expect(res.json.user.id).toBe(id);
  });

  it('맡긴 것 없이 30일 조용한 사용자는 지운다 — 휴대폰이나 방이 있으면 남는다', async () => {
    const [idle, recent, withPhone, inRoom] = await Promise.all([registerUser(), registerUser(), registerUser(), registerUser()]);
    await linkPhone(withPhone.token);
    const date = new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);
    const room = { name: '방', dates: [date], from: 600, to: 720, length: 60, me: { name: '나' } };
    expect((await api('POST', '/v1/rooms', { token: inRoom.token, body: room })).status).toBe(201);
    const quiet = [idle, withPhone, inRoom].map((user) =>
      env.DB.prepare('UPDATE users SET last_seen_at = ? WHERE id = ?').bind(minutes(-31 * 24 * 60), user.id),
    );
    await env.DB.batch(quiet);
    await purgeUsers(env.DB);
    const left = await Promise.all([idle, recent, withPhone, inRoom].map((user) => api('GET', '/v1/users/me', { token: user.token })));
    expect(left.map((res) => res.status)).toEqual([401, 200, 200, 200]);
    expect((await api('POST', '/v1/users', { token: idle.token })).status).toBe(201); // 다시 쓰면 새로 등록된다
  });

  it('한곳에서 마구 등록하면 잠시 막는다 — 다른 곳은 그대로 된다', async () => {
    const ip = crypto.randomUUID();
    const statuses: number[] = [];
    for (let i = 0; i < 32; i++) statuses.push((await api('POST', '/v1/users', { token: newToken(), ip })).status);
    expect(statuses.filter((s) => s === 429).length).toBeGreaterThan(0);
    expect((await api('POST', '/v1/users', { token: newToken() })).status).toBe(201);
  });
});
