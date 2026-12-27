// 화면 부품을 부르지 않는 순수 TS 모듈을 테스트에서 그대로 읽는다. 상대 경로 import 만 따라간다.
import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { compileFunction } from 'node:vm';
import ts from 'typescript';

const SRC = fileURLToPath(new URL('../../src/', import.meta.url));

export function loadTs(file, seen = new Map()) {
  const path = resolve(SRC, file);
  if (seen.has(path)) return seen.get(path);
  const exports = {};
  seen.set(path, exports);
  const { outputText } = ts.transpileModule(readFileSync(path, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  const require = (name) => {
    if (!name.startsWith('.')) throw new Error(`${file}: '${name}' 은 테스트에서 읽을 수 없다 — 상대 경로만`);
    const base = resolve(dirname(path), name);
    return loadTs([`${base}.ts`, resolve(base, 'index.ts')].find((p) => existsSync(p)), seen);
  };
  compileFunction(outputText, ['exports', 'require'], { filename: path })(exports, require); // 같은 영역에서 돌려야 배열 비교가 된다
  return exports;
}
