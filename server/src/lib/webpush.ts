import { fromBase64Url, toBase64Url } from './crypto';

// 웹 푸시 보내기 — 휴대폰의 브라우저 회사(구글 · 애플 · 모질라 · 마이크로소프트) 서버에 알림 하나를 맡긴다.
//   · 내용은 그 휴대폰만 풀 수 있게 잠근다 (RFC 8291, aes128gcm) — 맡아 주는 회사는 내용을 읽지 못한다.
//   · 보내는 서버가 누구인지 서명으로 밝힌다 (RFC 8292, VAPID).
// 라이브러리를 쓰지 않는 까닭: 널리 쓰는 것은 Node 의 crypto 에 기대고, 필요한 일은 아래 백여 줄이 전부다.

export type Subscription = { endpoint: string; p256dh: string; auth: string };
export type PushMessage = {
  payload: string;
  /** 휴대폰이 꺼져 있을 때 맡아 둘 시간(초) */
  ttl: number;
  /** 같은 이름으로 다시 보내면 아직 전해지지 않은 앞의 것을 바꾼다 (32자 이내) */
  topic?: string;
};
/** ok 전해짐 · gone 받을 주소가 사라짐(알림을 끔) · retry 잠시 뒤 다시 · refused 다시 보내도 안 됨 */
export type PushResult = 'ok' | 'gone' | 'retry' | 'refused';

const EC = { name: 'ECDH', namedCurve: 'P-256' } as const;
const RECORD_SIZE = 4096;
/** 한 번에 보낼 수 있는 글 크기 (RFC 8291 4절 — 앞머리 86 + 덧붙임 17 을 뺀 값) */
export const MAX_PAYLOAD = RECORD_SIZE - 103;
const VAPID_LIFETIME_S = 12 * 60 * 60;
const TIMEOUT_MS = 10_000;

/** 알림을 맡길 수 있는 곳 — 휴대폰이 알려 준 주소로 아무 데나 요청을 보내지 않게 (받는 쪽 주소는 바깥에서 들어온 값이다) */
const PUSH_HOSTS = [
  'fcm.googleapis.com', // 크롬 · 삼성 인터넷
  'jmt17.google.com', // 정식판이 아닌 크롬(베타 등) — 크로미움 소스 components/push_messaging 의 두 번째 주소
  '.push.apple.com', // 아이폰
  '.push.services.mozilla.com', // 파이어폭스
  '.notify.windows.com', // 엣지(PC)
];

export function isPushEndpoint(value: string): boolean {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return false;
  }
  if (url.protocol !== 'https:' || url.port !== '' || url.username !== '' || value.length > 1000) return false;
  return PUSH_HOSTS.some((host) => (host.startsWith('.') ? url.hostname.endsWith(host) : url.hostname === host));
}

/** 구독 열쇠의 길이가 맞는가 — 공개 열쇠 65바이트, 비밀 16바이트 */
export function isPushKeys(p256dh: string, auth: string): boolean {
  try {
    const key = fromBase64Url(p256dh);
    return key.length === 65 && key[0] === 4 && fromBase64Url(auth).length === 16;
  } catch {
    return false;
  }
}

function concat(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

async function hkdf(salt: Uint8Array, secret: Uint8Array, info: Uint8Array, length: number): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey('raw', secret, 'HKDF', false, ['deriveBits']);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: 'HKDF', hash: 'SHA-256', salt, info }, key, length * 8));
}

/** 받는 휴대폰만 풀 수 있게 잠근 본문 (RFC 8291 — 앞머리에 소금 · 이번에만 쓰는 공개 열쇠가 들어간다) */
export async function encrypt(to: Subscription, payload: string): Promise<Uint8Array> {
  const text = new TextEncoder().encode(payload);
  if (text.length > MAX_PAYLOAD) throw new RangeError(`알림이 너무 깁니다: ${text.length}바이트`);
  const enc = (s: string) => new TextEncoder().encode(s);
  const theirs = fromBase64Url(to.p256dh);
  const once = (await crypto.subtle.generateKey(EC, true, ['deriveBits'])) as CryptoKeyPair;
  const ours = new Uint8Array((await crypto.subtle.exportKey('raw', once.publicKey)) as ArrayBuffer);
  const theirKey = await crypto.subtle.importKey('raw', theirs, EC, false, []);
  const shared = new Uint8Array(
    // workers-types 는 이 칸을 $public 으로 적지만 실제 런타임은 표준대로 public 을 읽는다
    await crypto.subtle.deriveBits({ name: 'ECDH', public: theirKey } as unknown as SubtleCryptoDeriveKeyAlgorithm, once.privateKey, 256),
  );
  const secret = await hkdf(fromBase64Url(to.auth), shared, concat(enc('WebPush: info\0'), theirs, ours), 32);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const key = await hkdf(salt, secret, enc('Content-Encoding: aes128gcm\0'), 16);
  const nonce = await hkdf(salt, secret, enc('Content-Encoding: nonce\0'), 12);
  const aes = await crypto.subtle.importKey('raw', key, 'AES-GCM', false, ['encrypt']);
  // 끝의 2 = 마지막 조각이라는 표시 (RFC 8188 2절)
  const locked = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce }, aes, concat(text, new Uint8Array([2])));
  const size = new Uint8Array([0, 0, RECORD_SIZE >> 8, RECORD_SIZE & 0xff]);
  return concat(salt, size, new Uint8Array([ours.length]), ours, new Uint8Array(locked));
}

/** VAPID_KEY(JWK)의 공개 열쇠 — 휴대폰이 알림을 켤 때 이 값을 달라고 한다. 열쇠가 없거나 깨졌으면 null. */
export function publicKeyOf(vapidKey: string | undefined): string | null {
  if (!vapidKey) return null;
  try {
    const jwk = JSON.parse(vapidKey) as JsonWebKey;
    const point = concat(new Uint8Array([4]), fromBase64Url(jwk.x ?? ''), fromBase64Url(jwk.y ?? ''));
    return point.length === 65 && jwk.d ? toBase64Url(point) : null;
  } catch {
    return null;
  }
}

/** 한 번의 실행 동안 쓸 '보내는 이'. 서명은 받는 회사마다 한 번만 한다(CPU 를 아낀다). */
export class Pusher {
  private signed = new Map<string, Promise<string>>();
  private key: Promise<CryptoKey>;

  constructor(
    vapidKey: string,
    private readonly publicKey: string,
    /** 보내는 이를 밝히는 주소 (https:) — 문제가 있으면 받는 회사가 여기로 연락한다 */
    private readonly contact: string,
  ) {
    const { kty, crv, x, y, d } = JSON.parse(vapidKey) as JsonWebKey;
    this.key = crypto.subtle.importKey('jwk', { kty, crv, x, y, d }, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
  }

  private async sign(audience: string): Promise<string> {
    const part = (value: object) => toBase64Url(new TextEncoder().encode(JSON.stringify(value)));
    const body = `${part({ typ: 'JWT', alg: 'ES256' })}.${part({
      aud: audience,
      exp: Math.floor(Date.now() / 1000) + VAPID_LIFETIME_S,
      sub: this.contact,
    })}`;
    const mark = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, await this.key, new TextEncoder().encode(body));
    return `vapid t=${body}.${toBase64Url(new Uint8Array(mark))}, k=${this.publicKey}`;
  }

  async send(to: Subscription, message: PushMessage): Promise<PushResult> {
    const { origin } = new URL(to.endpoint);
    let signature = this.signed.get(origin);
    if (!signature) this.signed.set(origin, (signature = this.sign(origin)));
    const headers: Record<string, string> = {
      Authorization: await signature,
      'Content-Encoding': 'aes128gcm',
      'Content-Type': 'application/octet-stream',
      TTL: String(message.ttl),
      Urgency: 'high',
    };
    if (message.topic) headers.Topic = message.topic;
    let status: number;
    try {
      const body = await encrypt(to, message.payload);
      const response = await fetch(to.endpoint, { method: 'POST', headers, body, signal: AbortSignal.timeout(TIMEOUT_MS) });
      status = response.status;
      await response.body?.cancel();
    } catch (e) {
      console.error(`푸시 ${origin}: 닿지 못함 (${e instanceof Error ? e.name : '알 수 없음'})`);
      return 'retry';
    }
    if (status >= 200 && status < 300) return 'ok';
    // 받을 주소는 기기를 가리키는 값이라 기록에 남기지 않는다 — 회사 이름까지만
    console.error(`푸시 ${origin}: ${status}`);
    if (status === 404 || status === 410) return 'gone';
    return status === 429 || status >= 500 ? 'retry' : 'refused';
  }
}
