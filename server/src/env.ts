// 이 서버가 Cloudflare 에서 받는 것(wrangler.jsonc 의 바인딩·vars)과 요청마다 들고 다니는 값.

export type Bindings = {
  DB: D1Database;
  /** public/ 의 정적 파일 (첫 화면·404 페이지 …) */
  ASSETS: Fetcher;
  RELEASES_URL: string;
  /** 이 서버의 주소 (끝에 / 없음) — 휴대폰 알림을 누르면 열 곳과, 알림을 보낼 때 밝히는 보내는 이 */
  PUBLIC_URL: string;
  /** 휴대폰 알림에 서명하는 열쇠 (JWK, 비밀값 — `npm run push:key`). 없으면 연결은 되지만 휴대폰을 울리지 못한다 */
  VAPID_KEY?: string;
  /** 같은 곳에서 온 요청 수 제한. 없으면 제한 없이 돈다 */
  LIMITER?: RateLimit;
};

export type Variables = {
  /** requireUser 를 지난 요청의 익명 사용자 id */
  userId: string;
};

export type AppEnv = { Bindings: Bindings; Variables: Variables };
