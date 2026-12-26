import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';
import ts from 'typescript';

// 학사일정 목록을 오늘 기준으로 나누는 규칙 (F1-S06) — 맨 위는 오늘, 지난 것은 접어 둔다. 날짜는 전부 로컬 시간이라 어느 시간대에서 돌아도 같다.
const load = (name) => {
  const source = readFileSync(new URL(`../src/lib/${name}.ts`, import.meta.url), 'utf8');
  const output = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020}}).outputText;
  const exports = {};
  runInNewContext(output, {exports, require: (path) => load(path.replace('./', ''))});
  return exports;
};
const {splitByToday, byMonth} = load('academic');

const TODAY = '2026-12-26';
/** 종일 일정의 end 는 다음 날(exclusive) — 서버가 주는 모양 그대로 */
const event = (title, start, end = null, allDay = true) => ({title, start, end, allDay});
const titles = (list) => [...list].map((e) => e.title);

test('어제까지 끝난 것만 지난 것이다 — 오늘 끝나는 것과 진행 중인 것은 남는다', () => {
  const {past, now, next} = splitByToday([
    event('어제 하루', '2026-12-25'),
    event('어제까지', '2026-12-20', '2026-12-26'),
    event('오늘까지', '2026-12-20', '2026-12-27'),
    event('오늘 하루', '2026-12-26'),
    event('오늘 아침에 끝남', '2026-12-26T09:00:00', '2026-12-26T10:00:00', false),
    event('자정에 끝남 = 어제까지', '2026-12-25T09:00:00', '2026-12-26T00:00:00', false),
    event('내일', '2026-12-27'),
  ], TODAY);
  assert.deepEqual(titles(past), ['어제 하루', '어제까지', '자정에 끝남 = 어제까지']);
  assert.deepEqual(titles(now).sort(), ['오늘 아침에 끝남', '오늘 하루', '오늘까지'].sort());
  assert.deepEqual(titles(next), ['내일']);
});

test('오늘 걸친 것은 먼저 끝나는 순서, 앞으로의 것은 받은 순서 그대로', () => {
  const {now, next} = splitByToday([
    event('휴학 신청', '2026-08-18', '2027-01-29'),
    event('수업평가', '2026-12-15', '2027-01-01'),
    event('납부', '2026-12-21', '2026-12-29'),
    event('계절학기', '2026-12-28'),
    event('성적 마감', '2027-01-28'),
  ], TODAY);
  assert.deepEqual(titles(now), ['납부', '수업평가', '휴학 신청']);
  assert.deepEqual(titles(next), ['계절학기', '성적 마감']);
});

test('날짜를 못 읽은 일정은 지난 것으로 치지 않는다 — 앞으로의 맨 뒤', () => {
  const {past, now, next} = splitByToday([event('내일', '2026-12-27'), event('날짜 미확인', null)], TODAY);
  assert.deepEqual([past.length, now.length], [0, 0]);
  assert.deepEqual([...byMonth(next)].map(([month, items]) => [month, titles(items)]), [['2026-12', ['내일']], ['', ['날짜 미확인']]]);
});

test('끝이 시작보다 앞인 잘못된 일정도 한 곳에만 들어간다', () => {
  const {past, now, next} = splitByToday([event('뒤집힘', '2027-01-10', '2026-12-01')], TODAY);
  assert.equal(past.length + now.length + next.length, 1);
});
