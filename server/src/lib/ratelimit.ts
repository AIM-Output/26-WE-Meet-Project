import { createMiddleware } from 'hono/factory';
import type { AppEnv } from '../env';
import { ApiError } from './errors';

/**
 * 로그인 없이 부를 수 있는 쓰기(익명 등록 · 연결 코드 넣기)를 한곳에서 마구 부르지 못하게 한다.
 * 횟수는 wrangler.jsonc 의 ratelimits 에 있다 — 학교 와이파이는 여러 사람이 한 주소로 나가므로 넉넉히 잡았다.
 */
export const limited = createMiddleware<AppEnv>(async (c, next) => {
  if (c.env.LIMITER) {
    const key = `${c.req.path}|${c.req.header('CF-Connecting-IP') ?? ''}`;
    const { success } = await c.env.LIMITER.limit({ key });
    if (!success) {
      throw new ApiError(429, 'too_many_requests', '잠시 뒤에 다시 해 주세요');
    }
  }
  await next();
});
