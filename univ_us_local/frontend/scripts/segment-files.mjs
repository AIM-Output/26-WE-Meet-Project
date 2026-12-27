// `npm run build` 뒤에 저절로 돈다(package.json 의 postbuild) — 화면 이동용 파일의 이름을 바로잡는다.
//
// 다른 화면으로 옮길 때 앱은 `/settings/sources/__next.settings.sources.__PAGE__.txt` 를 미리 받는다. 그런데 윈도우에서
// 만들면(Next 16.3.5) 경로 구분자가 `\` 라 점으로 바뀌지 않고 `__next.settings/sources/__PAGE__.txt` 처럼 폴더가 된다.
// 그러면 화면마다 404 가 나고, 미리 받기가 실패해 이동이 한 박자 늦는다. 맥·리눅스에서 만든 것은 처음부터 맞아 할 일이 없다.
import { readdirSync, renameSync, rmSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/** out 아래의 `__next.*` 폴더를 풀어 점으로 이은 파일로 옮긴다. 옮긴 수. */
export function flatten(out) {
  let moved = 0;
  const walk = (dir) => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      if (!e.isDirectory()) continue;
      const here = path.join(dir, e.name);
      if (!e.name.startsWith("__next.")) {
        walk(here);
        continue;
      }
      for (const f of readdirSync(here, { recursive: true, withFileTypes: true })) {
        if (!f.isFile()) continue;
        const from = path.join(f.parentPath ?? f.path, f.name);
        renameSync(from, path.join(dir, path.relative(dir, from).split(path.sep).join(".")));
        moved += 1;
      }
      rmSync(here, { recursive: true });
    }
  };
  walk(out);
  return moved;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const n = flatten(path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "out"));
  if (n) console.log(`화면 이동용 파일 ${n}개의 이름을 바로잡았습니다`);
}
