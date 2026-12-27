// 설명서 찾기 — 서버 없이 화면에서 바로 찾는다.
// 낱말마다 네 칸(제목 · 주제 이름 · 숨은 찾기 말 · 본문)을 보고, 맞은 낱말이 많은 것부터 놓는다.
// 우리말은 낱말에 조사와 어미가 붙는다("결석은" · "밀렸어요"). 그대로 찾아 없으면 뒤에서부터 한 글자씩 줄여 본다.

import { TOPICS } from "./index";
import { plain } from "./text";
import type { Topic } from "./types";

export interface Hit {
  topic: Topic;
  /** 주제 안에서의 자리 — null 이면 주제 자체 */
  at: string | null;
  title: string;
  body: string;
}

interface Entry {
  hit: Hit;
  fields: { raw: string; tight: string }[]; // 제목 · 주제 이름 · 숨은 찾기 말 · 본문
}

const WEIGHT = [6, 4, 3, 1];
const MAX_HITS = 8;

// 무엇을 찾는지 알려 주지 않는 말
const NOISE = new Set(
  "어떻게 어떡해 어디 어디서 어디에 언제 무엇 뭐 뭔가요 왜 좀 하는 하는법 방법 법 하고 하기 하려면 해요 하나요 되나요 돼요 싶어 싶어요 있나요 있어요 있어 알려줘 알려주세요 보여줘 수 때 것 거 제 내 the a to".split(" "),
);

const norm = (s: string) => s.toLowerCase();
const field = (s: string) => ({ raw: norm(s), tight: norm(s).replace(/\s+/g, "") });

const ENTRIES: Entry[] = TOPICS.flatMap((topic) => {
  const make = (at: string | null, title: string, hidden: string, body: string[]): Entry => {
    const text = body.filter(Boolean).map(plain);
    return { hit: { topic, at, title, body: text[0] ?? "" }, fields: [field(title), field(topic.label), field(hidden), field(text.join(" "))] };
  };
  return [
    make(null, topic.title, topic.search ?? "", [topic.line, ...(topic.auto ?? []), ...(topic.notes ?? [])]),
    ...topic.howto.map((h) =>
      make(h.id, h.ask, h.search ?? "", [h.text ?? h.steps?.[0] ?? h.tip ?? "", ...(h.steps?.slice(1) ?? []), h.tip ?? "", ...(h.keys ?? []).map((k) => k.join(" "))]),
    ),
    ...(topic.signs ?? []).map((s) => make("signs", `'${s.text}' 표시의 뜻`, "", [s.means])),
    ...(topic.table ? [make("table", topic.table.title, "", topic.table.rows.map((r) => r.join(" — ")))] : []),
  ];
});

/** 한 칸에 낱말이 있는가. 한 글자는 따로 떨어진 글자로 있을 때만 친다("F" 가 온갖 영어 낱말에 걸리지 않게) */
function has(f: { raw: string; tight: string }, word: string): boolean {
  if (word.length === 1) return f.raw.split(/[^\p{L}\p{N}]+/u).includes(word);
  return f.raw.includes(word) || (word.length > 2 && f.tight.includes(word));
}

const score = (e: Entry, word: string, fields = e.fields.length) =>
  e.fields.slice(0, fields).reduce((sum, f, i) => sum + (has(f, word) ? WEIGHT[i] : 0), 0);

/** 낱말이 어디에도 없으면 끝을 줄여 본다. 반보다 짧아지면 다른 말이 되므로 그만둔다 */
function reach(word: string): { word: string; fields: number } | null {
  if (ENTRIES.some((e) => score(e, word) > 0)) return { word, fields: 4 };
  for (let n = word.length - 1; n >= Math.max(2, Math.ceil(word.length / 2)); n--) {
    const cut = word.slice(0, n);
    const fields = n > 2 ? 4 : 3; // 두 글자로 줄인 것은 본문에서 찾지 않는다 — 아무 데나 걸린다
    if (ENTRIES.some((e) => score(e, cut, fields) > 0)) return { word: cut, fields };
  }
  return null;
}

export function searchGuide(query: string): Hit[] {
  const all = norm(query).split(/[^\p{L}\p{N}/]+/u).filter(Boolean);
  const meant = all.filter((w) => !NOISE.has(w));
  const words = [...new Set(meant.length ? meant : all)];
  // 한 글자짜리("안 보여요"의 '안')는 다른 낱말이 있으면 뺀다
  const longer = words.filter((w) => w.length > 1);
  const used = longer.length ? longer : words;
  if (!used.length) return [];

  const reached = used.map(reach);
  const need = Math.ceil(used.length / 2);
  return ENTRIES.map((e, order) => {
    const scores = reached.map((r) => (r ? score(e, r.word, r.fields) : 0));
    return { hit: e.hit, order, words: scores.filter(Boolean).length, score: scores.reduce((a, b) => a + b, 0) };
  })
    .filter((x) => x.words >= need)
    .sort((a, b) => b.words - a.words || b.score - a.score || a.order - b.order)
    .slice(0, MAX_HITS)
    .map((x) => x.hit);
}
