// 화면 코드에서 사용자에게 보일 수 있는 글자(문자열 · 템플릿 · JSX 글자)만 뽑는다. 주석은 들어가지 않는다.
import { readdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const SRC = new URL('../../src/', import.meta.url);

/** src 아래의 모든 .ts · .tsx — 'components/pages/ExamsPage.tsx' 꼴 */
export const sourceFiles = () =>
  readdirSync(fileURLToPath(SRC), { recursive: true })
    .map((f) => String(f).replaceAll('\\', '/'))
    .filter((f) => /\.tsx?$/.test(f));

export const sourceText = (file) => readFileSync(new URL(file, SRC), 'utf8');

/** 한 파일의 글자들 — [{ line, text }] */
export function texts(file) {
  const tree = ts.createSourceFile(file, sourceText(file), ts.ScriptTarget.Latest, true, file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const found = [];
  const visit = (node) => {
    const template = [ts.SyntaxKind.TemplateHead, ts.SyntaxKind.TemplateMiddle, ts.SyntaxKind.TemplateTail].includes(node.kind);
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) || ts.isJsxText(node) || template)
      found.push({ line: tree.getLineAndCharacterOfPosition(node.getStart()).line + 1, text: node.text });
    ts.forEachChild(node, visit);
  };
  visit(tree);
  return found;
}
