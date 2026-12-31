import { exports } from 'cloudflare:workers';

/** 앱이 만들 법한 무작위 토큰 (64자 hex = 256비트) */
export function newToken(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
}

type ApiOptions = { token?: string; cookie?: string; origin?: string; ip?: string; body?: unknown; rawBody?: string; accept?: string };

/**
 * 서버 코드에 요청 하나 — 실제 진입점(src/index.ts 의 default export)을 그대로 지난다.
 * public/ 의 정적 파일은 Cloudflare 가 코드보다 먼저 내주므로 여기로는 오지 않는다(그쪽은 env.ASSETS 로 확인).
 */
export async function api(method: string, path: string, options: ApiOptions = {}) {
  // 요청 수 제한은 주소(IP)마다 센다 — 테스트끼리 서로의 횟수를 쓰지 않게 요청마다 다른 곳에서 온 것으로 한다
  const headers = new Headers({ 'CF-Connecting-IP': options.ip ?? crypto.randomUUID() });
  if (options.accept) headers.set('Accept', options.accept);
  if (options.token) headers.set('Authorization', `Bearer ${options.token}`);
  if (options.cookie) headers.set('Cookie', options.cookie);
  if (options.origin) headers.set('Origin', options.origin);
  let body: string | undefined = options.rawBody;
  if (options.body !== undefined) body = JSON.stringify(options.body);
  if (body !== undefined) headers.set('Content-Type', 'application/json');

  const response = await exports.default.fetch(
    new Request(`https://server.test${path}`, { method, headers, body, redirect: 'manual' }),
  );
  const isJson = (response.headers.get('Content-Type') ?? '').includes('application/json');
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const json: any = isJson ? await response.json() : null;
  const text = isJson ? '' : await response.text();
  return { status: response.status, headers: response.headers, json, text };
}

/** 휴대폰 한 대 — 브라우저처럼 받은 쿠키를 들고 다닌다. */
export function newPhone(name = '아이폰') {
  let cookie: string | undefined;
  return {
    name,
    async call(method: string, path = '', body?: unknown, origin = 'https://server.test') {
      const res = await api(method, `/v1/m${path}`, { cookie, body, origin: method === 'GET' ? undefined : origin });
      const set = res.headers.get('Set-Cookie');
      if (set) cookie = set.includes('Max-Age=0') ? undefined : set.split(';')[0];
      return res;
    },
    cookie: () => cookie,
  };
}
export type TestPhone = ReturnType<typeof newPhone>;

/** 연결까지 끝낸 휴대폰 — 코드 만들기 → 휴대폰이 넣기 → PC 가 허용 */
export async function linkPhone(token: string, phone: TestPhone = newPhone()): Promise<{ phone: TestPhone; id: string }> {
  const { code } = (await api('POST', '/v1/phones/code', { token })).json;
  const claimed = await phone.call('POST', '/claim', { code, name: phone.name });
  if (claimed.status !== 200) throw new Error(`코드 넣기 실패: ${claimed.status}`);
  const before = (await api('GET', '/v1/phones', { token })).json.phones.map((p: { id: string }) => p.id);
  const res = await api('POST', '/v1/phones/allow', { token, body: { check: claimed.json.check } });
  if (res.status !== 200) throw new Error(`허용 실패: ${res.status}`);
  const added = res.json.phones.find((p: { id: string }) => !before.includes(p.id));
  return { phone, id: added?.id };
}

/** PC 에서 고를 수 있는 종류 (C5_Phone_agent/phone/picks.py) */
const PICKS = ['schedule', 'assignments', 'exams', 'attendance', 'posts', 'scholarships', 'opportunities', 'graduation', 'briefing'];

/** PC 가 서버와 맞춘다. 고른 것을 적지 않으면 전부 고른 것으로 */
export const sync = (token: string, body: Record<string, unknown> = {}) =>
  api('PUT', '/v1/phones/sync', { token, body: { picks: PICKS, ...body } });

/** PC 가 올리는 알림 한 건 */
export type Item = {
  id: string;
  pick: string;
  kind: string;
  title: string;
  body: string;
  at: string;
  ring: string | null;
  until: string | null;
};
export const minutes = (n: number) => new Date(Date.now() + n * 60_000).toISOString();
export function notice(id: string, more: Partial<Item> = {}): Item {
  return { id, pick: 'assignments', kind: 'deadline', title: `제목 ${id}`, body: '내용', at: minutes(-1), ring: null, until: null, ...more };
}

/** 새 익명 사용자를 등록하고 토큰과 id 를 돌려준다. 테스트끼리 데이터가 섞이지 않게 매번 새로 만든다. */
export async function registerUser(): Promise<{ token: string; id: string }> {
  const token = newToken();
  const res = await api('POST', '/v1/users', { token });
  if (res.status !== 201) throw new Error(`사용자 등록 실패: ${res.status}`);
  return { token, id: res.json.user.id };
}
