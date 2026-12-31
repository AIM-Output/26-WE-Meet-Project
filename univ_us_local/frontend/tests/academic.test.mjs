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
const {splitByToday, byMonth, comingSemester} = load('academic');
const {quietDays} = load('dates');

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

test('코앞의 다음 학기 일정은 학기와 건수를 알려 준다 — 1월의 전과 · 재입학 신청은 다음 학기 일정이다', () => {
  const of = (semester, ...rest) => ({...event(...rest), semester});
  const list = [
    of('2026-2', '성적 공시', '2027-01-04'),
    of('2027-1', '재입학 신청', '2027-01-04', '2027-01-09'),
    of('2027-1', '이미 시작한 신청', '2026-12-20', '2027-01-02'),
    of('2027-1', '이미 끝난 것', '2026-12-01', '2026-12-05'),
    of('2027-1', '날짜 미확인', null),
    of('2027-1', '개강', '2027-03-02'),
    of('2027-2', '다다음 학기', '2027-01-10'),
  ];
  assert.deepEqual({...comingSemester(list, '2026-2', '2026-12-31')}, {semester: '2027-1', count: 2});
  assert.equal(comingSemester(list, '2027-2', '2026-12-31'), null);
  assert.equal(comingSemester(list.slice(0, 1), '2026-2', '2026-12-31'), null);
  assert.equal(comingSemester([of('2027-1', '31일 뒤', '2027-01-31')], '2026-2', '2026-12-31'), null);
  assert.deepEqual({...comingSemester([of('2027-1', '30일 뒤', '2027-01-30')], '2026-2', '2026-12-31')}, {semester: '2027-1', count: 1});
});

test('자동 수집이 나흘 넘게 조용할 때만 날수를 준다 — 주말 동안 PC 를 꺼 둔 것은 알리지 않는다', () => {
  const now = new Date(2026, 11, 28, 9, 0);                       // 월요일 아침
  assert.equal(quietDays('2026-12-25T08:00:10', now), null);      // 금요일
  assert.equal(quietDays('2026-12-24 23:59:00', now), 4);         // 목요일 밤
  assert.equal(quietDays('2026-12-01T08:00:00', now), 27);
  for (const none of [null, undefined, '']) assert.equal(quietDays(none, now), null);
});
