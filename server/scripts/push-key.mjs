// 휴대폰 알림에 서명하는 열쇠(VAPID_KEY)를 만들어 넣는다. 열쇠는 화면에도 파일에도 남기지 않는다.
//
//   npm run push:key               배포된 서버에 (Cloudflare 에 로그인되어 있어야 한다) — 처음 한 번만
//   npm run push:key -- --local    이 PC 에서 npm run dev 로 띄울 때 쓸 것 → .dev.vars (git 에 올라가지 않는다)
//
// 이미 있으면 바꾸지 않는다. 휴대폰은 알림을 켤 때 이 열쇠를 외워 두므로, 바꾸면 켜 둔 휴대폰이 전부 조용해지고
// 저마다 휴대폰 화면을 한 번 열어야 다시 온다. 정말 바꾸려면 먼저 `npx wrangler secret delete VAPID_KEY`.
import { spawnSync } from 'node:child_process';
import { appendFileSync, existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const NAME = 'VAPID_KEY';
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');

function wrangler(args, input) {
  // npx 를 거치지 않는다 — Windows 에서 .cmd 를 셸 없이 부를 수 없다
  const bin = path.join(root, 'node_modules', 'wrangler', 'bin', 'wrangler.js');
  return spawnSync(process.execPath, [bin, ...args], { cwd: root, input, encoding: 'utf8' });
}

async function newKey() {
  const keys = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify']);
  const { kty, crv, x, y, d } = await crypto.subtle.exportKey('jwk', keys.privateKey);
  return JSON.stringify({ kty, crv, x, y, d });
}

function stop(message) {
  console.error(message);
  process.exit(1);
}

if (process.argv.includes('--local')) {
  const file = path.join(root, '.dev.vars');
  const now = existsSync(file) ? readFileSync(file, 'utf8') : '';
  if (new RegExp(`^${NAME}=`, 'm').test(now)) {
    console.log(`이미 있습니다 — .dev.vars 의 ${NAME} 을 그대로 씁니다`);
  } else {
    appendFileSync(file, `${now && !now.endsWith('\n') ? '\n' : ''}${NAME}='${await newKey()}'\n`);
    console.log(`.dev.vars 에 ${NAME} 을 넣었습니다`);
  }
} else {
  const listed = wrangler(['secret', 'list']);
  if (listed.status !== 0) stop(`Cloudflare 에 물어보지 못했습니다.\n${listed.stderr || listed.stdout}`);
  if (listed.stdout.includes(`"${NAME}"`)) {
    console.log(`이미 있습니다 — 서버의 ${NAME} 을 그대로 씁니다`);
  } else {
    const put = wrangler(['secret', 'put', NAME], await newKey());
    if (put.status !== 0) stop(`넣지 못했습니다.\n${put.stderr || put.stdout}`);
    console.log(`서버에 ${NAME} 을 넣었습니다`);
  }
}
