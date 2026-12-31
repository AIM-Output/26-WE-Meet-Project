import { Hono } from 'hono';
import { bodyLimit } from 'hono/body-limit';
import type { AppEnv, Bindings } from './env';
import { ApiError, errorBody } from './lib/errors';
import { purge, ringDue } from './notices';
import { download } from './routes/download';
import { health } from './routes/health';
import { m } from './routes/m';
import { phones } from './routes/phones';
import { purgeRooms, rooms } from './routes/rooms';
import { purgeUsers, users } from './routes/users';

// 유니버스 얇은 서버 — PC 앱 혼자서는 할 수 없는 일만 맡는다(요구사항정의서 G5): 휴대폰에서 보기와 알림(C5), 팀플 방(F16).
// 새 기능은 routes/ 에 파일을 만들고 아래에 한 줄 붙인다. API 는 /v1 아래에 둔다.
const app = new Hono<AppEnv>();

// 이 서버가 받는 본문은 거의 다 작은 JSON 이다 — 큰 요청은 읽기 전에 거절한다. PC 가 고른 자료와 알림을 올리는 것(C5)만 크다.
const upTo = (kilobytes: number) =>
  bodyLimit({
    maxSize: kilobytes * 1024,
    onError: (c) => c.json(errorBody('payload_too_large', '요청이 너무 큽니다'), 413),
  });
const [small, large] = [upTo(64), upTo(2048)];
app.use('*', (c, next) => (c.req.path === '/v1/phones/sync' ? large : small)(c, next));

// public/ 의 보안 머리글(_headers)은 이 코드의 답에는 붙지 않는다 — 적힌 종류(JSON) 말고 다른 것으로 읽히지 않게 여기서 붙인다.
// API 의 답은 그 사람만의 것이다 — 브라우저나 중간의 캐시에 남지 않게 한다.
app.use('*', async (c, next) => {
  await next();
  c.res.headers.set('X-Content-Type-Options', 'nosniff');
  if (c.req.path.startsWith('/v1/')) c.res.headers.set('Cache-Control', 'no-store');
});

app.route('/health', health);
app.route('/download', download);
app.route('/v1/users', users);
app.route('/v1/rooms', rooms);
app.route('/v1/phones', phones);
app.route('/v1/m', m);

// 여기까지 왔다면 public/ 에도, 위 주소에도 없는 것이다.
// 사람이 브라우저로 연 주소면 404 페이지를, API(/v1)나 프로그램이 부른 것이면 JSON 을 준다.
app.notFound(async (c) => {
  const openedInBrowser = (c.req.header('Accept') ?? '').includes('text/html');
  if (openedInBrowser && !c.req.path.startsWith('/v1/')) {
    const page = await c.env.ASSETS.fetch(new URL('/404', c.req.url));
    return new Response(page.body, { status: 404, headers: page.headers });
  }
  return c.json(errorBody('not_found', '없는 주소입니다'), 404);
});

app.onError((err, c) => {
  if (err instanceof ApiError) {
    return c.json(errorBody(err.code, err.message), err.status);
  }
  console.error(err);
  return c.json(errorBody('internal_error', '서버 오류입니다. 잠시 후 다시 시도해 주세요'), 500);
});

/** 1분에 휴대폰으로 내보내는 수 — 무료 요금제의 실행당 CPU 10ms 안에서 (README '무료 한도') */
const RINGS_PER_MINUTE = 8;
/** 지난 것을 치우는 시각 (UTC) = 한국 시간 새벽 3시 */
const PURGE_AT = '18:00';

export default {
  fetch: app.fetch,
  /** 1분마다 (wrangler.jsonc triggers) — 때가 된 휴대폰 알림을 보낸다. */
  async scheduled(controller, env) {
    const jobs: (() => Promise<unknown>)[] = [() => ringDue(env, RINGS_PER_MINUTE)];
    if (new Date(controller.scheduledTime).toISOString().slice(11, 16) === PURGE_AT) {
      jobs.push(() => purge(env.DB), () => purgeRooms(env.DB), () => purgeUsers(env.DB));
    }
    // 하나가 실패해도 나머지는 한다 — 청소는 하루에 한 번뿐이라, 보내기에 걸려 건너뛰면 지우기로 한 날을 넘긴다
    const failures: unknown[] = [];
    for (const job of jobs) await job().catch((err: unknown) => failures.push(err));
    if (failures.length) throw failures[0]; // 실행 기록에 실패로 남게
  },
} satisfies ExportedHandler<Bindings>;
