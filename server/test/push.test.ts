import { createScheduledController } from 'cloudflare:test';
import { env } from 'cloudflare:workers';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import worker from '../src/index';
import { fromBase64Url, toBase64Url } from '../src/lib/crypto';
import { encrypt, isPushEndpoint, MAX_PAYLOAD, publicKeyOf } from '../src/lib/webpush';
import { purge, ringDue } from '../src/notices';
import { api, linkPhone, minutes, notice, registerUser, sync, type Item, type TestPhone } from './helpers';

// 휴대폰으로 보내기 — 받는 회사(구글 등)의 서버를 흉내 내고, 받은 것을 휴대폰처럼 풀어 본다. 바깥으로는 아무것도 나가지 않는다.

const utf8 = new TextEncoder();

type Browser = { endpoint: string; p256dh: string; auth: string; open: (body: Uint8Array) => Promise<string> };

/** 알림을 켠 브라우저 하나. open 은 RFC 8291 의 받는 쪽 — 보내는 코드와 따로 적었다. */
async function newBrowser(host = 'fcm.googleapis.com'): Promise<Browser> {
  const keys = (await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits'])) as CryptoKeyPair;
  const mine = new Uint8Array((await crypto.subtle.exportKey('raw', keys.publicKey)) as ArrayBuffer);
  const auth = crypto.getRandomValues(new Uint8Array(16));
  const derive = async (salt: Uint8Array, ikm: Uint8Array, info: Uint8Array, length: number) => {
    const key = await crypto.subtle.importKey('raw', ikm, 'HKDF', false, ['deriveBits']);
    return new Uint8Array(await crypto.subtle.deriveBits({ name: 'HKDF', hash: 'SHA-256', salt, info }, key, length * 8));
  };
  return {
    endpoint: `https://${host}/fcm/send/${crypto.randomUUID()}`,
    p256dh: toBase64Url(mine),
    auth: toBase64Url(auth),
    async open(body) {
      const salt = body.slice(0, 16);
      expect(new DataView(body.buffer, body.byteOffset).getUint32(16)).toBe(4096);
      const size = body[20]!;
      const theirs = body.slice(21, 21 + size);
      const key = await crypto.subtle.importKey('raw', theirs, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
      const shared = new Uint8Array(
        await crypto.subtle.deriveBits({ name: 'ECDH', public: key } as unknown as SubtleCryptoDeriveKeyAlgorithm, keys.privateKey, 256),
      );
      const ikm = await derive(auth, shared, new Uint8Array([...utf8.encode('WebPush: info\0'), ...mine, ...theirs]), 32);
      const cek = await derive(salt, ikm, utf8.encode('Content-Encoding: aes128gcm\0'), 16);
      const iv = await derive(salt, ikm, utf8.encode('Content-Encoding: nonce\0'), 12);
      const aes = await crypto.subtle.importKey('raw', cek, 'AES-GCM', false, ['decrypt']);
      const plain = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv }, aes, body.slice(21 + size)));
      expect(plain.at(-1)).toBe(2);
      return new TextDecoder().decode(plain.slice(0, -1));
    },
  };
}

describe('잠그기와 서명', () => {
  it('받는 브라우저만 풀 수 있다 · 가장 긴 글도 4096바이트 안에 들어간다', async () => {
    const browser = await newBrowser();
    expect(await browser.open(await encrypt(browser, '내일 23:59 마감 · 과제'))).toBe('내일 23:59 마감 · 과제');
    const longest = await encrypt(browser, 'x'.repeat(MAX_PAYLOAD));
    expect(longest.length).toBe(4096);
    expect(await browser.open(longest)).toHaveLength(MAX_PAYLOAD);
    await expect(encrypt(browser, 'x'.repeat(MAX_PAYLOAD + 1))).rejects.toThrow(RangeError);
    await expect((await newBrowser()).open(await encrypt(browser, '비밀'))).rejects.toThrow();
  });

  it('알림을 맡길 수 있는 곳은 정해져 있다', () => {
    for (const ok of [
      'https://fcm.googleapis.com/fcm/send/abc',
      'https://jmt17.google.com/fcm/send/abc',
      'https://web.push.apple.com/abc',
      'https://updates.push.services.mozilla.com/wpush/v2/abc',
      'https://wns2-pn1p.notify.windows.com/w/?token=abc',
    ]) {
      expect(isPushEndpoint(ok), ok).toBe(true);
    }
    for (const bad of [
      'http://fcm.googleapis.com/x',
      'https://fcm.googleapis.com.evil.test/x',
      'https://evil-fcm.googleapis.com/x',
      'https://mail.google.com/x',
      'https://evil.test/push.apple.com',
      'https://push.apple.com:8443/x',
      'https://a@web.push.apple.com/x',
      'https://127.0.0.1/x',
      '그냥 글',
    ]) {
      expect(isPushEndpoint(bad), bad).toBe(false);
    }
  });

  it('열쇠가 없거나 깨졌으면 공개 열쇠도 없다', () => {
    expect(publicKeyOf(env.VAPID_KEY)).toMatch(/^B[A-Za-z0-9_-]{86}$/);
    for (const broken of [undefined, '', '{}', '글', '{"x":"!","y":"!","d":"!"}']) expect(publicKeyOf(broken)).toBeNull();
  });
});

describe('휴대폰 울리기', () => {
  type Sent = { url: string; headers: Headers; body: Uint8Array };
  let sent: Sent[];
  let answer: (url: string) => number;

  beforeEach(async () => {
    sent = [];
    answer = () => 201;
    await env.DB.prepare('DELETE FROM notices').run(); // 앞 테스트에서 남은 '보낼 차례'가 섞이지 않게
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const request = new Request(input as RequestInfo, init as RequestInit);
      sent.push({ url: request.url, headers: request.headers, body: new Uint8Array(await request.arrayBuffer()) });
      return new Response(null, { status: answer(request.url) });
    });
  });
  afterEach(() => vi.restoreAllMocks());

  async function ringingPhone(token: string, host?: string): Promise<{ phone: TestPhone; id: string; browser: Browser }> {
    const linked = await linkPhone(token);
    const browser = await newBrowser(host);
    const { endpoint, p256dh, auth } = browser;
    const res = await linked.phone.call('PUT', '/push', { endpoint, p256dh, auth });
    expect(res.json).toEqual({ push: true });
    return { ...linked, browser };
  }
  const put = (token: string, items: Item[]) => sync(token, { items });
  /** 아직 때가 되지 않은 것으로 올린 뒤 시각만 당긴다 — 올리자마자 보내는 길과 섞이지 않게 */
  const comeDue = (id: string) => env.DB.prepare('UPDATE notices SET due_at = ? WHERE id = ?').bind(minutes(-0.01), id).run();
  const row = (id: string) => env.DB.prepare('SELECT due_at, rang_at, ring_at, tries, retry_to FROM notices WHERE id = ?').bind(id).first();

  it('때가 되면 한 번만 울린다 — 글 · 서명 · 유효 시간이 맞다', async () => {
    const { token } = await registerUser();
    const { browser } = await ringingPhone(token);
    const item = notice('dl:1:d1', { title: 'D-1 · 과제', body: '과목 · 내일 23:59 마감', at: minutes(30), ring: minutes(30), until: minutes(120) });
    await put(token, [item]);
    expect(await ringDue(env, 8)).toBe(0); // 아직
    await comeDue(item.id);
    expect(await ringDue(env, 8)).toBe(1);
    expect(await ringDue(env, 8)).toBe(0); // 이미

    expect(sent).toHaveLength(1);
    const [push] = sent;
    expect(push!.url).toBe(browser.endpoint);
    expect(JSON.parse(await browser.open(push!.body))).toEqual({
      web_push: 8030,
      notification: {
        title: 'D-1 · 과제',
        body: '과목 · 내일 23:59 마감',
        navigate: `${env.PUBLIC_URL}/m/#n=dl%3A1%3Ad1`,
        tag: 'dl:1:d1',
        lang: 'ko',
      },
    });
    expect(push!.headers.get('Content-Encoding')).toBe('aes128gcm');
    expect(Number(push!.headers.get('TTL'))).toBeGreaterThan(110 * 60);
    expect(Number(push!.headers.get('TTL'))).toBeLessThanOrEqual(120 * 60);
    expect(push!.headers.get('Topic')).toMatch(/^[A-Za-z0-9_-]{32}$/);

    const [, jwt, key] = push!.headers.get('Authorization')!.match(/^vapid t=([^,]+), k=(.+)$/)!;
    expect(key).toBe(publicKeyOf(env.VAPID_KEY));
    const [head, claims, mark] = jwt!.split('.') as [string, string, string];
    const read = (part: string) => JSON.parse(new TextDecoder().decode(fromBase64Url(part)));
    expect(read(head)).toEqual({ typ: 'JWT', alg: 'ES256' });
    expect(read(claims)).toMatchObject({ aud: 'https://fcm.googleapis.com', sub: env.PUBLIC_URL });
    expect(read(claims).exp - Date.now() / 1000).toBeLessThanOrEqual(24 * 60 * 60); // 하루를 넘으면 받는 쪽이 거절한다
    const verify = await crypto.subtle.importKey('raw', fromBase64Url(key!), { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']);
    const good = await crypto.subtle.verify({ name: 'ECDSA', hash: 'SHA-256' }, verify, fromBase64Url(mark), utf8.encode(`${head}.${claims}`));
    expect(good).toBe(true);
  });

  it('방금 생긴 알림은 올리자마자 울린다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    await put(token, [notice('ec-new:1', { ring: minutes(-0.1), until: minutes(700) }), notice('quiet')]);
    await vi.waitFor(async () => expect(await row('ec-new:1')).toMatchObject({ due_at: null, rang_at: expect.any(String) }));
    expect(sent).toHaveLength(1);
  });

  it('같은 것을 다시 올려도 또 울리지 않는다 · 울릴 시각이 달라지면 다시 울린다', async () => {
    const { token } = await registerUser();
    const { browser } = await ringingPhone(token);
    const item = notice('opp:bundle', { ring: minutes(10), until: minutes(700) });
    await put(token, [item]);
    await comeDue(item.id);
    await ringDue(env, 8);
    await put(token, [{ ...item, title: '글만 고침' }]);
    expect(await ringDue(env, 8)).toBe(0);
    expect(await row(item.id)).toMatchObject({ due_at: null, rang_at: item.ring });

    await put(token, [{ ...item, title: '2건 더', ring: minutes(20) }]);
    await comeDue(item.id);
    expect(await ringDue(env, 8)).toBe(1);
    expect(JSON.parse(await browser.open(sent.at(-1)!.body)).notification.title).toBe('2건 더');
    await put(token, [item]); // 예전 시각으로 돌아가도 — 마지막에 울린 것과 다르니 다시 예약된다
    expect(await row(item.id)).toMatchObject({ due_at: item.ring });
  });

  it('울리기 전에 목록에서 빠지면(제출함) 울리지 않는다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    await put(token, [notice('dl:2:d0', { at: minutes(30), ring: minutes(30), until: minutes(60) })]);
    await put(token, []);
    expect(await row('dl:2:d0')).toBeNull();
  });

  it('이미 울린 것은 목록에서 빠져도 남는다 — 다시 올라와도 두 번 울리지 않는다', async () => {
    const { token } = await registerUser();
    const { phone } = await ringingPhone(token);
    const item = notice('sch:dl:1:d3', { ring: minutes(5), until: minutes(700) });
    await put(token, [item]);
    await comeDue(item.id);
    await ringDue(env, 8);
    await put(token, []);
    expect((await phone.call('GET', '/home')).json.items).toHaveLength(1);
    await put(token, [item]);
    expect(await ringDue(env, 8)).toBe(0);
    expect(await row(item.id)).toMatchObject({ due_at: null, rang_at: item.ring });
    expect(sent).toHaveLength(1);
  });

  it('때를 놓친 것(until 지남)은 보내지 않고 끝낸다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    await put(token, [notice('late', { ring: minutes(-90), until: minutes(-30) })]);
    expect(await row('late')).toMatchObject({ due_at: null, rang_at: null });
    await put(token, [notice('stale', { ring: minutes(5), until: minutes(10) })]);
    await env.DB.prepare('UPDATE notices SET due_at = ?, ring_until = ? WHERE id = ?').bind(minutes(-9), minutes(-1), 'stale').run();
    expect(await ringDue(env, 8)).toBe(1);
    expect(sent).toHaveLength(0);
    expect(await row('stale')).toMatchObject({ due_at: null });
  });

  it('두 대 가운데 한 대만 실패하면 그 한 대에만 다시 보낸다', async () => {
    const { token } = await registerUser();
    const good = await ringingPhone(token);
    const bad = await ringingPhone(token, 'web.push.apple.com');
    answer = (url) => (url === bad.browser.endpoint ? 503 : 201);
    await put(token, [notice('n', { ring: minutes(5), until: minutes(700) })]);
    await comeDue('n');
    await ringDue(env, 8);
    expect(sent.map((s) => s.url).sort()).toEqual([good.browser.endpoint, bad.browser.endpoint].sort());
    expect(await row('n')).toMatchObject({ tries: 1, retry_to: JSON.stringify([bad.id]), rang_at: null });

    answer = () => 201;
    await comeDue('n');
    await ringDue(env, 8);
    expect(sent).toHaveLength(3);
    expect(sent[2]!.url).toBe(bad.browser.endpoint);
    expect(await row('n')).toMatchObject({ due_at: null, retry_to: null, tries: 0 });
  });

  it('계속 실패하면 다섯 번에서 그만둔다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    answer = () => 500;
    await put(token, [notice('n', { ring: minutes(5), until: minutes(700) })]);
    for (let i = 0; i < 7; i++) {
      if ((await row('n'))?.due_at) await comeDue('n');
      await ringDue(env, 8);
    }
    expect(sent).toHaveLength(5);
    expect(await row('n')).toMatchObject({ due_at: null });
  });

  it('휴대폰에서 알림을 껐으면(410) 받을 주소를 지운다 — 연결은 남는다', async () => {
    const { token } = await registerUser();
    const { phone } = await ringingPhone(token);
    answer = () => 410;
    await put(token, [notice('n', { ring: minutes(5), until: minutes(700) })]);
    await comeDue('n');
    await ringDue(env, 8);
    expect((await phone.call('GET')).json).toMatchObject({ state: 'linked', push: false });
  });

  it('보내는 사이 새 시각으로 고쳐지면 새 것이 따로 울린다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    const item = notice('n', { ring: minutes(5), until: minutes(700) });
    await put(token, [item]);
    await comeDue('n');
    const next = minutes(6);
    vi.mocked(globalThis.fetch).mockImplementationOnce(async () => {
      await put(token, [{ ...item, ring: next }]);
      return new Response(null, { status: 201 });
    });
    await ringDue(env, 8);
    expect(await row('n')).toMatchObject({ ring_at: next, due_at: next, rang_at: null });
  });

  it('겹쳐 돌아도 한 번만 울린다 · 한 번에 정해진 만큼만 보낸다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    await put(token, Array.from({ length: 10 }, (_, i) => notice(`n${i}`, { ring: minutes(5), until: minutes(700) })));
    await env.DB.prepare('UPDATE notices SET due_at = ?').bind(minutes(-1)).run();
    const picked = await Promise.all([ringDue(env, 4), ringDue(env, 4)]);
    expect(picked).toEqual([4, 4]);
    expect(await ringDue(env, 4)).toBe(2);
    expect(sent).toHaveLength(10);
  });

  it('보내는 양은 휴대폰 수까지 센다 — 한 번에 다 못 보내는 것은 집지 않고 둔다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    await ringingPhone(token, 'web.push.apple.com');
    await put(token, Array.from({ length: 5 }, (_, i) => notice(`n${i}`, { ring: minutes(5), until: minutes(700) })));
    await env.DB.prepare('UPDATE notices SET due_at = ?').bind(minutes(-1)).run();
    expect(await ringDue(env, 5)).toBe(2);
    expect(sent).toHaveLength(4);
    expect(await ringDue(env, 1)).toBe(0);
    expect(await ringDue(env, 8)).toBe(3);
    expect(sent).toHaveLength(10);
  });

  it('한 사람의 것이 몰려도 저마다의 첫 번째 것부터 보낸다 · 알림을 켜지 않은 사람의 것은 차례를 차지하지 않는다', async () => {
    const [many, one, silent] = [await registerUser(), await registerUser(), await registerUser()];
    await ringingPhone(many.token);
    const other = await ringingPhone(one.token);
    await linkPhone(silent.token);
    const nine = (name: string) => Array.from({ length: 9 }, (_, i) => notice(`${name}${i}`, { ring: minutes(5), until: minutes(700) }));
    await put(silent.token, nine('s'));
    await put(many.token, nine('m'));
    await put(one.token, [notice('o', { ring: minutes(5), until: minutes(700) })]);
    await env.DB.prepare("UPDATE notices SET due_at = CASE id WHEN 'o' THEN ?1 ELSE ?2 END").bind(minutes(-1), minutes(-9)).run();
    expect(await ringDue(env, 3)).toBe(3);
    expect(sent.map((s) => s.url)).toContain(other.browser.endpoint);
    const waiting = env.DB.prepare('SELECT count(*) AS n FROM notices WHERE user_id = ? AND due_at IS NOT NULL');
    expect(await waiting.bind(silent.id).first('n')).toBe(0);
    expect(await waiting.bind(many.id).first('n')).toBe(7);
  });

  it('같은 브라우저가 다시 연결하면 예전 줄은 지워진다 — 두 번 울리지 않게', async () => {
    const { token } = await registerUser();
    const first = await ringingPhone(token);
    const again = await linkPhone(token); // 쿠키를 지우고 새로 연결한 같은 휴대폰
    const { endpoint, p256dh, auth } = first.browser;
    await again.phone.call('PUT', '/push', { endpoint, p256dh, auth });
    expect((await api('GET', '/v1/phones', { token })).json.phones).toMatchObject([{ id: again.id, push: true }]);
  });

  it('알 수 없는 곳으로는 켤 수 없다 · 끄면 더 오지 않는다', async () => {
    const { token } = await registerUser();
    const { phone, browser } = await ringingPhone(token);
    const { endpoint, p256dh, auth } = browser;
    for (const body of [{ endpoint: 'https://evil.test/x', p256dh, auth }, { endpoint, p256dh: 'abc', auth }, { endpoint, p256dh, auth: '***' }]) {
      const res = await phone.call('PUT', '/push', body);
      expect(res.json.error.code).toBe('unknown_push_service');
    }
    await phone.call('DELETE', '/push');
    await put(token, [notice('n', { ring: minutes(5), until: minutes(700) })]);
    await comeDue('n');
    await ringDue(env, 8);
    expect(sent).toHaveLength(0);
  });

  it('시험 알림은 목록에 남지 않고 바로 간다', async () => {
    const { token } = await registerUser();
    expect((await api('POST', '/v1/phones/test', { token })).json).toEqual({ sent: 0, failed: 0 });
    const { browser, phone } = await ringingPhone(token);
    expect((await api('POST', '/v1/phones/test', { token })).json).toEqual({ sent: 1, failed: 0 });
    expect(JSON.parse(await browser.open(sent[0]!.body)).notification.title).toBe('시험 알림입니다');
    expect((await phone.call('GET', '/home')).json.items).toEqual([]);
  });

  it('1분마다 도는 실행이 보내기와 새벽 3시 청소를 한다', async () => {
    const { token, id } = await registerUser();
    const { phone } = await ringingPhone(token);
    await put(token, [notice('now', { ring: minutes(5), until: minutes(700) }), notice('month', { at: minutes(-31 * 24 * 60) })]);
    const run = (time: string) => worker.scheduled(createScheduledController({ scheduledTime: new Date(time), cron: '* * * * *' }), env);
    await comeDue('now');
    await run('2026-12-30T03:00:00Z');
    expect(sent).toHaveLength(1);
    expect(await row('month')).not.toBeNull();
    await run('2026-12-30T18:00:00Z');
    expect(await row('month')).toBeNull();
    expect(await row('now')).not.toBeNull();

    await env.DB.prepare('UPDATE users SET last_seen_at = ? WHERE id = ?').bind(minutes(-181 * 24 * 60), id).run();
    await purge(env.DB);
    expect((await phone.call('GET')).json).toEqual({ state: 'none' });
    expect(await row('now')).toBeNull();
  });

  it('보내기가 실패해도 새벽 청소는 한다 — 실패는 실행 기록에 남는다', async () => {
    const { token } = await registerUser();
    await ringingPhone(token);
    await put(token, [notice('month', { at: minutes(-31 * 24 * 60) })]);
    let broken = true;
    const DB = new Proxy(env.DB, {
      get(db, key) {
        if (key === 'batch' && broken) return () => ((broken = false), Promise.reject(new Error('보내기 실패')));
        const value = Reflect.get(db, key) as unknown;
        return typeof value === 'function' ? value.bind(db) : value;
      },
    });
    const run = worker.scheduled(createScheduledController({ scheduledTime: new Date('2026-12-30T18:00:00Z'), cron: '* * * * *' }), { ...env, DB });
    await expect(run).rejects.toThrow('보내기 실패');
    expect(await row('month')).toBeNull();
  });
});
