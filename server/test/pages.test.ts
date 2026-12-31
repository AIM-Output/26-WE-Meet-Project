import { env } from 'cloudflare:workers';
import { describe, expect, it } from 'vitest';

// public/ 의 웹 페이지 — Cloudflare 가 코드보다 먼저 내주는 파일이라 env.ASSETS 로 직접 읽어 확인한다.
// 여기서 지키는 것: 깨진 링크가 없다 · 스케치북의 쪽 구조가 맞다(쪽마다 아이콘) · CSP(_headers)가 막을 인라인 코드가 없다.

const ORIGIN = 'https://server.test';
const PAGES = ['/', '/404', '/m/'];

async function read(path: string): Promise<string> {
  const res = await env.ASSETS.fetch(`${ORIGIN}${path}`);
  expect(res.status, path).toBe(200);
  return res.text();
}

async function exists(path: string): Promise<void> {
  const res = await env.ASSETS.fetch(`${ORIGIN}${path}`);
  expect(res.status, path).toBe(200);
  await res.arrayBuffer();
}

/** 페이지가 가리키는 이 서버의 파일들 (/download 같은 코드 주소와 # 는 뺀다) */
function localFiles(html: string): string[] {
  const found = [...html.matchAll(/(?:href|src)="(\/[^"#?]+)"/g)].map((m) => m[1]!);
  return [...new Set(found)].filter((path) => path !== '/download');
}

describe('웹 페이지 (public/)', () => {
  it('첫 화면에 제목과 내려받기 버튼이 있다', async () => {
    const html = await read('/');
    expect(html).toContain('<title>유니버스 Univ-Us</title>');
    expect(html).toContain('href="/download"');
    expect(html).toMatch(/<h1[^>]*>[^<]+/);
  });

  it('페이지마다 가리키는 파일이 전부 있다', async () => {
    for (const page of PAGES) {
      const files = localFiles(await read(page));
      expect(files.length, page).toBeGreaterThan(2);
      for (const file of files) await exists(file);
    }
  });

  it('글꼴 CSS 가 가리키는 글꼴 파일이 전부 있다', async () => {
    const pretendard = await read('/fonts/pretendard/pretendardvariable-dynamic-subset.css');
    const subsets = [...pretendard.matchAll(/url\(\.\/(woff2-dynamic-subset\/[^)]+\.woff2)\)/g)].map((m) => m[1]!);
    expect(subsets.length).toBeGreaterThan(50);
    for (const file of subsets) await exists(`/fonts/pretendard/${file}`);

    const styles = await read('/styles.css');
    const fonts = [...styles.matchAll(/url\('(\/fonts\/[^']+)'\)/g)].map((m) => m[1]!);
    expect(fonts.length).toBeGreaterThan(0);
    for (const file of fonts) await exists(file);
  });

  it('인라인 스타일·스크립트가 없다 — _headers 의 CSP 가 막기 때문', async () => {
    for (const page of PAGES) {
      const html = await read(page);
      expect(html, page).not.toMatch(/\sstyle="/);
      expect(html, page).not.toMatch(/<style[\s>]/);
      expect(html, page).not.toMatch(/<script(?![^>]*\ssrc=)[^>]*>/);
      expect(html, page).not.toMatch(/\son[a-z]+="/);
    }
  });
});

describe('휴대폰 화면 (public/m/)', () => {
  it('홈 화면에 추가할 때 쓰는 정보와 그림이 전부 있다', async () => {
    const manifest = JSON.parse(await read('/m/manifest.webmanifest'));
    expect(manifest).toMatchObject({ start_url: '/m/', scope: '/m/', display: 'standalone' });
    expect(manifest.icons.map((icon: { purpose?: string }) => icon.purpose)).toContain('maskable');
    for (const icon of manifest.icons) await exists(icon.src);
    const worker = await read('/m/sw.js');
    for (const file of worker.match(/\/m\/[a-z0-9-]+\.png/g) ?? []) await exists(file);
  });

  it('화면을 바꾸는 코드가 찾는 자리가 HTML 에 전부 있다', async () => {
    const html = await read('/m/');
    const code = (await read('/m/views.js')) + (await read('/m/phone.js'));
    const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]!));
    for (const [, id] of code.matchAll(/\$\('([a-z-]+)'\)/g)) expect(ids, `#${id}`).toContain(id);
    for (const [, name] of code.matchAll(/setText\('([a-z-]+)'/g)) expect(html).toContain(`data-text="${name}"`);
    for (const [, view] of code.matchAll(/show\('([a-z]+)'/g)) expect(html).toContain(`data-view="${view}"`);
    for (const [, step] of code.matchAll(/'(addhome|oldios|unsupported|notready|denied|off)'/g)) expect(html).toContain(`data-push="${step}"`);
    for (const [, act] of html.matchAll(/data-do="([a-z-]+)"/g)) expect(code).toContain(`act === '${act}'`);
    for (const [, icon] of html.matchAll(/href="#(i-[a-z]+)"/g)) expect(ids).toContain(icon);
    for (const [, icon] of code.matchAll(/(?:: \[|icon\()'([a-z]+)', '/g)) expect(ids, `i-${icon}`).toContain(`i-${icon}`);
  });
});

describe('스케치북', () => {
  it('종이 한 장(.leaf)마다 앞뒤 두 쪽이 있다', async () => {
    const html = await read('/');
    const leaves = html.match(/class="leaf"/g)?.length ?? 0;
    const faces = html.match(/class="page[ "]/g)?.length ?? 0;
    expect(leaves).toBeGreaterThan(1);
    expect(faces).toBe(leaves * 2);
  });

  it('# 링크마다 가리키는 곳이 있고, 쪽마다 겹치지 않는 주소(id)가 있다', async () => {
    const html = await read('/');
    const ids = [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]!);
    expect(new Set(ids).size, '겹치는 id 가 있다').toBe(ids.length);
    const anchors = [...html.matchAll(/href="#([^"]+)"/g)].map((m) => m[1]!);
    expect(anchors.length).toBeGreaterThan(0);
    for (const anchor of anchors) expect(ids, `#${anchor}`).toContain(anchor);

    // 쪽의 id 는 /#attendance 처럼 그 장을 펼친 채 여는 주소로 쓰인다
    const plates = [...html.matchAll(/<article class="page plate[^"]*" id="([^"]+)"/g)].map((m) => m[1]!);
    expect(plates.length).toBeGreaterThan(8);
  });

  it('쪽마다 제목(data-title)이 있다 — 화면 낭독기에 지금 쪽을 알려 줄 때 쓴다', async () => {
    const html = await read('/');
    const pages = [...html.matchAll(/<article class="page [^>]*>/g)].map((m) => m[0]);
    expect(pages.length).toBeGreaterThan(8);
    for (const tag of pages) expect(tag).toMatch(/data-title="[^"]+"/);
  });

  it('기능 쪽마다 제목 옆에 아이콘이 있다 — 책 아래 색인표가 이 그림을 베껴 쓴다', async () => {
    const html = await read('/');
    const css = await read('/styles.css');
    const plates = html.split('<article class="page plate').slice(1);
    expect(plates.length).toBeGreaterThan(8);
    for (const plate of plates) {
      const id = plate.match(/\sid="([^"]+)"/)?.[1];
      const crayon = plate.match(/<div class="plate__head">\s*<svg class="mark mark--([a-z]+)"/)?.[1];
      expect(crayon, `#${id} 의 제목 옆 아이콘`).toBeTruthy();
      expect(css, `#${id} 의 색 ${crayon}`).toContain(`.mark--${crayon} {`);
    }
  });
});
