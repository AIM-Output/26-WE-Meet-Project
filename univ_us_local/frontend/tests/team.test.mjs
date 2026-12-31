import assert from 'node:assert/strict';
import {test} from 'node:test';
import {loadTs} from './support/load-ts.mjs';

// 팀플 화면의 계산(lib/team.ts) — 날짜 글자 · 초대 코드 · 칸 칠하기 · 누가 되는지 · 목록과 대시보드의 한 줄.
// 방의 날짜와 분은 한국 시각이고, 이 PC 의 시간대로 옮기지 않는다 — 그래서 어느 시간대에서 돌려도 같은 답이어야 한다.
const T = loadTs('lib/team.ts');

const ROOM = {dates: ['2027-01-04', '2027-01-05', '2027-01-07'], from: 9 * 60, to: 12 * 60}; // 하루 여섯 칸
const member = (id, slots, more = {}) => ({id, name: id, dept: '', sid: '', isHost: false, isMe: false, slots, answeredAt: slots ? 'x' : null, joinedAt: 'x', ...more});

test('날짜는 글자로만 세고 요일을 붙인다', () => {
  assert.equal(T.addDays('2026-12-31', 1), '2027-01-01');
  assert.equal(T.addDays('2028-03-01', -1), '2028-02-29');
  assert.equal(T.weekday('2027-01-05'), '화');
  assert.equal(T.dayLabel('2027-01-05'), '1월 5일(화)');
  assert.equal(T.dayShort('2027-01-05'), '1/5');
  assert.equal(T.whenLabel('2027-01-05', 14 * 60, 90), '1월 5일(화) 14:00–15:30');
  assert.equal(T.clock(24 * 60), '24:00');
  assert.deepEqual([30, 60, 90, 480].map(T.lengthLabel), ['30분', '1시간', '1시간 30분', '8시간']);
});

test('후보 날짜를 한 줄로 줄인다', () => {
  assert.equal(T.datesLabel([]), '');
  assert.equal(T.datesLabel(['2027-01-04']), '1월 4일(월)');
  assert.equal(T.datesLabel(['2027-01-04', '2027-01-05', '2027-01-06']), '1월 4일(월) ~ 6일(수)');
  assert.equal(T.datesLabel(['2027-01-30', '2027-01-31', '2027-02-01']), '1월 30일(토) ~ 2월 1일(월)');
  assert.equal(T.datesLabel(ROOM.dates), '1월 4일(월) 외 2일', '이어지지 않은 날은 첫날과 나머지 수');
});

test('초대 코드는 빈칸 · 줄표 · 소문자를 받아 준다', () => {
  assert.equal(T.cleanCode(' abcd-2345 '), 'ABCD2345');
  assert.equal(T.cleanCode('abcd 2345 xyz'), 'ABCD2345', '여덟 자리에서 끊는다');
  assert.equal(T.spacedCode('ABCD2345'), 'ABCD-2345');
  assert.equal(T.spacedCode('ABC'), 'ABC');
});

test('되는 시간을 방의 날짜와 칸 수에 맞춘다', () => {
  assert.equal(T.cellCount(ROOM), 6);
  assert.deepEqual(T.emptySlots(ROOM), {'2027-01-04': '000000', '2027-01-05': '000000', '2027-01-07': '000000'});
  // 빠진 날 · 칸 수가 다른 날 · 방에 없는 날
  assert.deepEqual(T.fitSlots(ROOM, {'2027-01-04': '110000', '2027-01-05': '11', '2027-01-06': '111111'}), {'2027-01-04': '110000', '2027-01-05': '000000', '2027-01-07': '000000'});
  assert.deepEqual(T.fitSlots(ROOM, null), T.emptySlots(ROOM));
  assert.equal(T.isEmptySlots(T.emptySlots(ROOM)), true);
  assert.equal(T.isEmptySlots({a: '0010'}), false);
  assert.equal(T.countOn({a: '0110', b: '1000'}), 3);
});

test('끌어서 네모로 칠하고 지운다', () => {
  const empty = T.emptySlots(ROOM);
  // 둘째 날 넷째 칸에서 첫째 날 둘째 칸으로 — 어느 모서리에서 시작해도 같은 네모
  const painted = T.paintRect(ROOM, empty, {d: 1, i: 3}, {d: 0, i: 1}, true);
  assert.deepEqual(painted, {'2027-01-04': '011100', '2027-01-05': '011100', '2027-01-07': '000000'});
  assert.deepEqual(empty['2027-01-04'], '000000', '받은 것은 바꾸지 않는다');
  assert.deepEqual(T.paintRect(ROOM, painted, {d: 0, i: 2}, {d: 0, i: 5}, false)['2027-01-04'], '010000');
  // 지난 칸은 칠하지 않는다 — 4일 10:10 이면 9:00 · 9:30 · 10:00 칸이 지났다. 지우는 것은 된다
  const now = {date: '2027-01-04', minute: 10 * 60 + 10};
  assert.deepEqual(T.paintRect(ROOM, empty, {d: 0, i: 0}, {d: 1, i: 5}, true, now), {'2027-01-04': '000111', '2027-01-05': '111111', '2027-01-07': '000000'});
  assert.deepEqual(T.paintRect(ROOM, painted, {d: 0, i: 0}, {d: 0, i: 5}, false, now)['2027-01-04'], '000000');
  assert.equal(T.isPast(now, '2027-01-04', 10 * 60), true, '시작한 칸은 지난 것');
  assert.equal(T.isPast(now, '2027-01-04', 10 * 60 + 30), false);
  assert.equal(T.isPast(now, '2027-01-03', 23 * 60), true);
});

test('그 시간에 되는 사람 · 안 되는 사람 · 아직 모르는 사람을 가른다', () => {
  const room = {...ROOM, members: [member('하람', {...T.emptySlots(ROOM), '2027-01-05': '111100'}, {isMe: true}), member('지욱', {...T.emptySlots(ROOM), '2027-01-05': '011000'}), member('수빈', null)]};
  const who = (start, length) => {
    const w = T.whoCan(room, '2027-01-05', start, length);
    return [w.can.map((m) => m.id), w.cannot.map((m) => m.id), w.unknown.map((m) => m.id), w.outside];
  };
  assert.deepEqual(who(9 * 60 + 30), [['하람', '지욱'], [], ['수빈'], false]);
  assert.deepEqual(who(9 * 60 + 30, 60), [['하람', '지욱'], [], ['수빈'], false], '한 시간 내내 되는 사람');
  assert.deepEqual(who(9 * 60 + 30, 90), [['하람'], ['지욱'], ['수빈'], false]);
  assert.deepEqual(who(11 * 60, 90), [[], ['하람', '지욱'], ['수빈'], true], '방의 시간대를 넘는다');
  assert.equal(T.whoCan(room, '2027-01-06', 9 * 60).outside, true, '방에 없는 날');
  assert.deepEqual(T.answered(room).map((m) => m.id), ['하람', '지욱']);
  assert.equal(T.names(room.members), '나, 지욱, 수빈');
  assert.equal(T.cardLine({dept: '인공지능학부', sid: '22학번'}), '인공지능학부 · 22학번');
  assert.equal(T.cardLine({dept: '', sid: '22학번'}), '22학번');
});

test('방 만들기 — 달력 · 평일 · 값 확인', () => {
  const january = T.monthGrid('2027-01');
  assert.equal(january.length, 42);
  assert.deepEqual(january.slice(0, 6), [null, null, null, null, null, '2027-01-01'], '2027년 1월 1일은 금요일');
  assert.equal(january.filter(Boolean).length, 31);
  assert.equal(T.monthGrid('2027-02').length, 35);
  assert.equal(T.addMonths('2026-12', 1), '2027-01');
  assert.equal(T.addMonths('2027-01', -1), '2026-12');
  assert.equal(T.monthLabel('2027-01'), '2027년 1월');
  assert.deepEqual(T.nextWeekdays('2026-12-31', 5), ['2026-12-31', '2027-01-01', '2027-01-04', '2027-01-05', '2027-01-06'], '주말을 건너뛴다');
  assert.deepEqual(T.clockOptions(9 * 60, 10 * 60), [540, 570, 600]);

  const limits = {dates: 14, length: 480};
  const ok = {name: '캡스톤 3조', dates: ['2027-01-04'], from: 9 * 60, to: 22 * 60, length: 60};
  assert.equal(T.roomProblem(ok, limits), null);
  assert.match(T.roomProblem({...ok, name: '  '}, limits), /방 이름/);
  assert.match(T.roomProblem({...ok, dates: []}, limits), /후보 날짜/);
  assert.match(T.roomProblem({...ok, dates: Array.from({length: 15}, (_, i) => T.addDays('2027-01-04', i))}, limits), /14일까지/);
  assert.match(T.roomProblem({...ok, from: 600, to: 600}, limits), /끝나는 시각/);
  assert.match(T.roomProblem({...ok, from: 600, to: 630}, limits), /만날 길이/);
});

test('목록의 방 하나가 지금 어떤 형편인지', () => {
  const now = {date: '2027-01-05', minute: 15 * 60};
  const room = {confirmed: null, dates: ['2027-01-05', '2027-01-06'], mine: false, answered: 1, members: 3};
  assert.equal(T.roomState(room, now), 'mine', '내가 아직 안 냈으면 그것이 먼저');
  assert.equal(T.roomState({...room, mine: true, answered: 2}, now), 'waiting');
  assert.equal(T.roomState({...room, mine: true, answered: 3}, now), 'all');
  assert.equal(T.roomState({...room, mine: true, answered: 1, members: 1}, now), 'waiting', '혼자 있는 방은 모두 낸 것이 아니다');
  assert.equal(T.roomState({...room, dates: ['2027-01-03', '2027-01-04']}, now), 'over');
  const confirmed = {date: '2027-01-05', start: 14 * 60, length: 60, place: '', note: '', at: 'x'};
  assert.equal(T.roomState({...room, confirmed}, {...now, minute: 14 * 60 + 30}), 'confirmed', '만나는 중');
  assert.equal(T.roomState({...room, confirmed}, {...now, minute: 15 * 60}), 'confirmed', '끝나는 그 분까지');
  assert.equal(T.roomState({...room, confirmed}, {...now, minute: 15 * 60 + 1}), 'done');
  assert.equal(T.roomState({...room, confirmed}, {date: '2027-01-06', minute: 0}), 'done');
});

test('대시보드 칸 — 내가 시간을 낼 방이 먼저, 그다음 다가오는 만남', () => {
  const today = '2027-01-04';
  const next = {id: 'r1', name: '캡스톤 3조', date: '2027-01-05', start: 15 * 60, length: 60, place: '공대 7호관 302호'};
  assert.deepEqual(T.teamTile(undefined, today), {value: '—', sub: '팀플 기능을 불러오지 못했습니다'});
  assert.deepEqual(T.teamTile({available: false}, today), {value: '—', sub: '팀플 기능을 불러오지 못했습니다'});
  assert.equal(T.teamTile({available: true, rooms: 0, waiting: 0, next: null}, today).value, '방 만들기');
  assert.equal(T.teamTile({available: true, rooms: 2, waiting: 0, next: null}, today).value, '방 2개');
  assert.deepEqual(T.teamTile({available: true, rooms: 2, waiting: 0, next}, today), {value: '내일 15:00', sub: '캡스톤 3조 · 공대 7호관 302호'});
  assert.deepEqual(T.teamTile({available: true, rooms: 2, waiting: 1, next}, today), {value: '시간 낼 방 1개', sub: '다음 만남 내일 15:00 · 캡스톤 3조 · 공대 7호관 302호', tone: 'warn'});
  assert.equal(T.teamTile({available: true, rooms: 1, waiting: 1, next: null}, today).sub, '되는 시간을 아직 내지 않았습니다');
  assert.equal(T.soonLabel('2027-01-04', 9 * 60, today), '오늘 09:00');
  assert.equal(T.soonLabel('2027-01-08', 9 * 60, today), '1월 8일(금) 09:00');
  assert.equal(T.teamTile({available: true, rooms: 1, waiting: 0, next: {...next, place: ''}}, today).sub, '캡스톤 3조');
});

test('오늘은 한국 날짜로 — PC 가 어느 시간대에 있어도', () => {
  assert.equal(T.kstToday(new Date('2026-12-31T14:59:59Z')), '2026-12-31'); // 한국 23:59
  assert.equal(T.kstToday(new Date('2026-12-31T15:00:00Z')), '2027-01-01'); // 한국 00:00
});
