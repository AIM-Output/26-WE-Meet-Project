import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';
import ts from 'typescript';

// 학기 규칙(전역 결정 G8)의 화면 쪽 — 서버가 준 값을 고르는 순수 함수만 본다. 학기 계산은 C1 tests/test_terms.py 가 본다.
const source = readFileSync(new URL('../src/lib/term.ts', import.meta.url), 'utf8');
const output = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020}}).outputText;
const term = {};
runInNewContext(output, {exports: term});

const SPANS = [
  {id: '2026-S', label: '2026학년도 여름 계절학기', from: '2026-06', to: '2026-08', since: '2026-06-24'},
  {id: '2026-2', label: '2026학년도 2학기', from: '2026-09', to: '2026-12', since: '2026-09-01'},
  {id: '2026-W', label: '2026학년도 겨울 계절학기', from: '2026-12', to: '2027-02', since: '2026-12-22'},
  {id: '2027-1', label: '2027학년도 1학기', from: '2027-03', to: '2027-06', since: '2027-03-01'},
];
const option = (id, count, current = false) => ({id, label: term.termLabel(id), name: term.termLabel(id).slice(8), current, start: null, end: null, count});

test('캘린더 학기 보기는 그날이 든 학기를 연다 — 12월은 종강일로 가른다', () => {
  const days = {'2026-12-01': '2026-2', '2026-12-21': '2026-2', '2026-12-22': '2026-W', '2027-02-10': '2026-W', '2027-03-01': '2027-1', '2026-08-31': '2026-S'};
  for (const [day, id] of Object.entries(days)) assert.equal(term.spanOf(SPANS, day).id, id, day);
  assert.equal(term.spanOf(SPANS, '2020-01-01').id, '2026-S'); // 목록보다 앞이면 첫 칸
  assert.equal(term.spanOf([], '2026-12-26'), null);
});

test('지금 학기 화면 — 그 학기 것과 이어지는 지난 학기 것만, 학기를 모르면 숨기지 않는다', () => {
  assert.equal(term.inThisTerm({semester: '2026-W'}, '2026-W'), true);
  assert.equal(term.inThisTerm({semester: '2026-2'}, '2026-W'), false);
  assert.equal(term.inThisTerm({semester: '2026-2', carry: true}, '2026-W'), true);
  assert.equal(term.inThisTerm({}, '2026-W'), true);
  assert.equal(term.inThisTerm({semester: '2026-2'}, null), true);
});

test('빈 화면의 지난 학기 단추 — 모아 둔 것이 있는 가장 가까운 학기, 다른 해면 학년도를 붙인다', () => {
  const list = [option('2026-W', 0, true), option('2026-2', 0), option('2026-1', 12), option('2025-2', 9)];
  assert.equal(term.previousTerm(list).id, '2026-1');
  assert.equal(term.previousTerm([option('2026-W', 0, true)]), null);
  assert.equal(term.previousTerm(undefined), null);
  assert.equal(term.termButton(list[2], '2026-W'), '1학기');
  assert.equal(term.termButton(list[3], '2026-W'), '2025학년도 2학기');
});

test('학기 이름과 조사', () => {
  assert.equal(term.termLabel('2026-W'), '2026학년도 겨울 계절학기');
  assert.equal(term.termLabel('2026-9'), '2026-9');
  assert.deepEqual([term.josa('과제', '이', '가'), term.josa('시험', '이', '가')], ['과제가', '시험이']);
});
