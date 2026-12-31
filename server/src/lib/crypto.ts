export async function sha256(text: string): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)));
}

export async function sha256Hex(text: string): Promise<string> {
  return [...(await sha256(text))].map((b) => b.toString(16).padStart(2, '0')).join('');
}

// 32자 — 헷갈리는 0/O, 1/I 를 뺐다. 256 이 32 의 배수라 `% 32` 에 치우침이 없다.
const CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
export const ROOM_CODE_LENGTH = 8;
export const PHONE_CODE_LENGTH = 8;

function randomCode(length: number): string {
  const bytes = crypto.getRandomValues(new Uint8Array(length));
  return [...bytes].map((b) => CODE_ALPHABET.charAt(b % CODE_ALPHABET.length)).join('');
}

/** 팀플 방 초대 코드 8자리 (F16) — 1조 가지. 방이 닫힐 때까지 쓰이므로 찍어 맞힐 수 없게 길게 잡았다 */
export function newRoomCode(): string {
  return randomCode(ROOM_CODE_LENGTH);
}

/** 휴대폰 연결 코드 8자리 (C5-R03) — 1조 가지. 5분 안에 한 번만 쓰이고 PC 에서 허용까지 해야 해서 찍어 맞힐 수 없다 */
export function newPhoneCode(): string {
  return randomCode(PHONE_CODE_LENGTH);
}

/** 휴대폰 쿠키에 넣을 값 — 무작위 256비트 */
export function newToken(): string {
  return toBase64Url(crypto.getRandomValues(new Uint8Array(32)));
}

export function toBase64Url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes))
    .replaceAll('+', '-')
    .replaceAll('/', '_')
    .replaceAll('=', '');
}

/** base64url(= 없이) → 바이트. 형식이 틀리면 예외. */
export function fromBase64Url(text: string): Uint8Array {
  return Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), (c) => c.charCodeAt(0));
}

export function nowIso(): string {
  return new Date().toISOString();
}
