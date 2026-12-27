// 설명서 글의 표기를 조각으로 푼다. 그리는 것은 components/guide/GuideText.tsx.

export type Piece =
  | { kind: "text"; text: string }
  | { kind: "ui"; text: string }
  | { kind: "strong"; text: string }
  | { kind: "code"; text: string }
  | { kind: "link"; text: string; href: string };

const MARKUP = /\[\[([^\]]+)\]\]|\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)/g;

export function pieces(source: string): Piece[] {
  const out: Piece[] = [];
  let at = 0;
  for (const m of source.matchAll(MARKUP)) {
    if (m.index > at) out.push({ kind: "text", text: source.slice(at, m.index) });
    if (m[1] !== undefined) out.push({ kind: "ui", text: m[1] });
    else if (m[2] !== undefined) out.push({ kind: "strong", text: m[2] });
    else if (m[3] !== undefined) out.push({ kind: "code", text: m[3] });
    else out.push({ kind: "link", text: m[4], href: m[5] });
    at = m.index + m[0].length;
  }
  if (at < source.length) out.push({ kind: "text", text: source.slice(at) });
  return out;
}

/** 표기를 뺀 글 — 찾기와 미리 보기에 쓴다 */
export const plain = (source: string) => pieces(source).map((p) => p.text).join("");
