import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {loadTs} from './support/load-ts.mjs';
import {sourceFiles, sourceText, texts} from './support/ui-text.mjs';

// 사용 설명서(/guide)가 앱보다 낡지 않게 지킨다 — 화면에서 버튼 이름이나 주소를 바꾸면 여기서 걸린다.
const loaded = new Map();
const guide = loadTs('lib/guide/index.ts', loaded);
const {pieces, plain} = loadTs('lib/guide/text.ts', loaded);
const {searchGuide} = loadTs('lib/guide/search.ts', loaded);
const {setupLeft, setupSteps} = loadTs('lib/guide/setup.ts', loaded);
const {dayPlan} = loadTs('lib/guide/day.ts', loaded);
const {TOUR, MOMENTS, OFTEN} = loadTs('lib/guide/home.ts', loaded);
const {FEATURE_GROUPS, SETTINGS} = loadTs('lib/features.ts', loaded);
const {TOPICS, GUIDE_GROUPS, guideHref, topicForPath} = guide;

const root = (p) => readFileSync(new URL(`../../../${p}`, import.meta.url), 'utf8');
const tidy = (s) => s.replace(/\s+/g, ' ').trim();
const files = sourceFiles();
const isGuide = (f) => /^(lib|components|app)\/guide\//.test(f) || f === 'components/pages/GuidePage.tsx';

/** 실제 화면에 나오는 글자 — 설명서 자신은 뺀다 */
const SCREEN = new Set([
  ...files.filter((f) => !isGuide(f)).flatMap((f) => texts(f).map((t) => tidy(t.text))),
  // 공부 캘린더는 백엔드가 주는 따로 만든 화면, 트레이 메뉴는 데스크톱 껍데기에 있다
  ...[...root('F5_Test_agent/web/study_calendar.html').matchAll(/>([^<>{}]+)</g)].map((m) => tidy(m[1])),
  ...[...root('desktop/src-tauri/src/main.rs').matchAll(/"([^"\n]*)"/g)].map((m) => tidy(m[1])),
  // 휴대폰에서 여는 화면은 서버가 준다
  ...[...root('server/public/m/index.html').matchAll(/>([^<>{}]+)</g)].map((m) => tidy(m[1])),
]);

/** 주제 안의 모든 글 — [자리, 글] */
const sources = (t) => [
  [`${t.key} 한 줄`, t.line],
  ...t.howto.flatMap((h) => [...(h.steps ?? []), h.text, h.tip].filter(Boolean).map((s) => [`${t.key}#${h.id}`, s])),
  ...(t.signs ?? []).map((s) => [`${t.key} 표시 '${s.text}'`, s.means]),
  ...[...(t.auto ?? []), ...(t.notes ?? [])].map((s) => [`${t.key} 알아 두기`, s]),
  ...(t.table?.rows ?? []).flat().map((s) => [`${t.key} 표`, s]),
];
const everything = [
  ...TOPICS.flatMap(sources),
  ...TOUR.map((s) => [`둘러보기 '${s.title}'`, s.text]),
  ...MOMENTS.map((m) => [`이럴 때 '${m.when}'`, m.text]),
];
const allPieces = everything.flatMap(([where, s]) => pieces(s).map((p) => ({where, ...p})));
/** 주제와 자리가 실제로 있는가 — signs · table 은 주제에 그 절이 있을 때만 */
const placeExists = (topic, at) => !at || topic.howto.some((h) => h.id === at) || (at === 'signs' && !!topic.signs) || (at === 'table' && !!topic.table);

test('글에 적은 버튼 이름이 실제 화면에 있다', () => {
  const missing = allPieces.filter((p) => p.kind === 'ui' && !SCREEN.has(p.text)).map((p) => `${p.where}: ${p.text}`);
  assert.deepEqual([...new Set(missing)], []);
});

test('표시 읽는 법에 적은 표시가 실제 화면에 있다', () => {
  const all = [...SCREEN];
  const missing = TOPICS.flatMap((t) =>
    (t.signs ?? []).filter((s) => s.look.as !== 'dot' && !/^D-\d+$/.test(s.text) && !all.some((x) => x.includes(s.text))).map((s) => `${t.key}: ${s.text}`),
  );
  assert.deepEqual(missing, []);
});

/** 화면이 주소에서 읽는 이름들 — useQueryValue("edit") 처럼 바로 적은 것과 const KEY = "creds" 로 적은 것 */
function queryKeys() {
  const keys = new Set();
  for (const f of files.filter((x) => !isGuide(x))) {
    const code = sourceText(f);
    for (const [, literal, name] of code.matchAll(/(?:useQuery(?:Value|Param)(?:<[^\n]*?>)?|\bget)\((?:"(\w+)"|([A-Z_]+)\b)/g)) {
      const key = literal ?? code.match(new RegExp(`const ${name} = "(\\w+)"`))?.[1];
      if (key) keys.add(key);
    }
  }
  return keys;
}

test('설명서의 링크가 모두 살아 있다', () => {
  const routes = new Set(files.filter((f) => /^app\/.*page\.tsx$/.test(f)).map((f) => `/${f.slice(4).replace(/\/?page\.tsx$/, '')}`));
  routes.add('/study-calendar'); // 백엔드가 주는 화면
  const read = queryKeys();
  const steps = setupSteps({profile: null, status: null, eclassTask: null, academicTask: null});
  const links = [
    ...allPieces.filter((p) => p.kind === 'link').map((p) => [p.where, p.href]),
    ...TOPICS.flatMap((t) => [t.open, ...t.howto.map((h) => h.open)].filter(Boolean).map((o) => [t.key, o.href])),
    ...TOPICS.flatMap((t) => (t.paths ?? []).map((p) => [`${t.key} paths`, p])),
    ...steps.map((s) => ['처음이라면', s.open.href]),
  ];
  assert.ok(links.length > 60);
  for (const [where, href] of links) {
    const url = new URL(href, 'http://app');
    if (url.protocol === 'https:') continue; // 바깥 주소 — 기본 브라우저가 연다
    if (href === '/guide') continue; // 설명서 첫 화면
    assert.ok(routes.has(url.pathname), `${where}: ${href} — 없는 화면`);
    if (url.pathname === '/guide') {
      const topic = guide.topicOf(url.searchParams.get('topic'));
      const at = url.searchParams.get('at');
      assert.ok(topic, `${where}: ${href} — 없는 주제`);
      assert.ok(placeExists(topic, at), `${where}: ${href} — 없는 자리`);
      continue;
    }
    for (const key of url.searchParams.keys()) {
      assert.ok(read.has(key), `${where}: ${href} — 화면이 '${key}' 를 읽지 않는다`);
    }
  }
  for (const s of steps) assert.ok(guide.topicOf('start').howto.some((h) => h.id === s.at), `'처음 설정'에 ${s.at} 이 없다`);
  for (const {title, more} of TOUR) if (more) assert.ok(guide.topicOf(more.topic) && placeExists(guide.topicOf(more.topic), more.at), `둘러보기 '${title}' 의 링크가 끊겼다`);
  for (const {topic, at} of OFTEN) assert.ok(guide.topicOf(topic)?.howto.some((h) => h.id === at), `자주 찾는 것: ${topic}#${at} 이 없다`);
});

test('모든 기능과 설정 화면에 주제가 있고, 그 화면에서 찾아갈 수 있다', () => {
  for (const f of FEATURE_GROUPS.flatMap((g) => g.items)) {
    assert.equal(topicForPath(f.href)?.key, f.key, f.href);
    assert.equal(topicForPath(f.href)?.label, f.label, `${f.href} 이름이 기능 판과 다르다`);
    assert.equal(topicForPath(`${f.href}/`)?.key, f.key, '정적으로 내보낸 앱의 끝 / ');
  }
  for (const s of SETTINGS) assert.ok(topicForPath(s.href), `${s.href} 를 설명하는 주제가 없다`);
  assert.equal(topicForPath('/eclass/posts/')?.key, 'assignments');
  assert.equal(topicForPath('/'), null);
  assert.equal(topicForPath('/guide/'), null);
  // 기능 네 묶음은 대시보드 기능 판과 같은 이름·순서
  const middle = GUIDE_GROUPS.slice(1, 5);
  assert.deepEqual(middle.map((g) => [g.label, ...g.topics.map((t) => t.key)]), FEATURE_GROUPS.map((g) => [g.label, ...g.items.map((i) => i.key)]));
});

test('사용법마다 하는 법이 있고 자리 이름이 겹치지 않는다', () => {
  assert.equal(new Set(TOPICS.map((t) => t.key)).size, TOPICS.length);
  for (const t of TOPICS) {
    const ids = t.howto.map((h) => h.id);
    assert.equal(new Set(ids).size, ids.length, `${t.key} 의 자리 이름이 겹친다`);
    assert.ok(!ids.includes('signs') && !ids.includes('table'), `${t.key}: signs · table 은 쓸 수 없는 이름`);
    for (const h of t.howto) {
      const where = `${t.key}#${h.id}`;
      assert.ok([h.steps, h.text, h.keys].filter(Boolean).length === 1, `${where}: 차례 · 글 · 키 가운데 하나만`);
      if (h.steps) assert.ok(h.steps.length >= 2 && h.steps.length <= 4, `${where}: 차례는 둘에서 넷까지 — 하나면 글로 적는다`);
    }
  }
  assert.equal(guideHref('exams', 'plan'), '/guide?topic=exams&at=plan');
  assert.equal(guideHref(null), '/guide');
});

test('글 표기를 조각으로 푼다', () => {
  const got = pieces('[[저장]]을 누르면 **바로** 바뀝니다. `Esc` 또는 [설정](/settings/profile)');
  assert.deepEqual(got.map((p) => p.kind), ['ui', 'text', 'strong', 'text', 'code', 'text', 'link']);
  assert.equal(plain('[[저장]]을 **꼭** 누르고 [설정](/a)'), '저장을 꼭 누르고 설정');
  // 풀리지 않은 표기가 글에 남아 있지 않다
  assert.deepEqual(allPieces.filter((p) => p.kind === 'text' && /\[\[|\]\]|\*\*|`/.test(p.text)).map((p) => `${p.where}: ${p.text}`), []);
});

test('학생이 칠 법한 말로 찾는다', () => {
  const places = (q) => searchGuide(q).map((h) => `${h.topic.key}${h.at ? `#${h.at}` : ''}`);
  const within = (q, place, n = 3) => assert.ok(places(q).slice(0, n).includes(place), `'${q}' → ${places(q).join(', ')}`);
  within('결석 몇 번까지', 'attendance#read');
  within('계획 밀렸을 때', 'exams#behind', 1);
  within('계획이 밀렸어요', 'exams#behind', 1);
  within('재수강', 'graduation#retake', 1);
  within('임의 일정', 'exams#signs');
  within('공강배치', 'placement', 1);
  within('로그인이 자꾸 풀려요', 'login#creds', 1);
  within('공지 알림 끄기', 'notifications#feed', 1);
  within('소득분위', 'scholarships#unknown', 1);
  within('자료 다운로드', 'courses#open');
  within('휴강', 'attendance#canceled');
  within('F', 'attendance#read', 8);
  within('앱 삭제', 'data#uninstall');
  within('휴대폰 연결', 'phone#connect', 1);
  within('아이폰 알림', 'phone#iphone', 1);
  within('핸드폰으로 알림 받기', 'phone#connect');
  within('휴대폰 분실', 'phone#cut', 1);
  within('휴대폰에서 일정 보기', 'phone#see', 1);
  within('휴대폰에 과제만 올리기', 'phone#pick');
  within('개인정보 서버', 'phone#pick');
  assert.equal(places('출결')[0], 'attendance');
  assert.deepEqual(places(''), []);
  assert.deepEqual(places('   '), []);
  assert.deepEqual(places('쀍뛟 zzqx'), []);
  assert.ok(places('일정').length <= 8);
});

test('처음 설정이 어디까지 됐는지 실제 상태로 센다', () => {
  const none = setupSteps({profile: null, status: null, eclassTask: null, academicTask: null});
  assert.ok(none.every((s) => s.done === null));
  assert.equal(setupLeft(none), null);

  const fresh = setupSteps({
    profile: {exists: false, complete: false},
    status: {eclass: {available: true, lastOkAt: null}, attendance: {available: true, courses: 0, withTimetable: 0}, activity: {available: true, interestsSet: false}, chat: {available: true, llmConfigured: false}},
    eclassTask: {available: true, registered: false},
    academicTask: {available: true, registered: false},
  });
  assert.equal(setupLeft(fresh), 4, '아직 할 수 없는 시간표는 세지 않는다');
  assert.equal(fresh.find((s) => s.key === 'profile').open.href, '/onboarding');
  assert.ok(fresh.find((s) => s.key === 'timetable').wait, '과목이 없으면 시간표는 나중 일');

  const ready = {
    profile: {exists: true, complete: true},
    status: {eclass: {available: true, lastOkAt: '2026-12-27T08:00', needLogin: false}, attendance: {available: true, courses: 6, withTimetable: 5}, activity: {available: true, interestsSet: true}, chat: {available: true, llmConfigured: false}},
    eclassTask: {available: true, registered: true},
    academicTask: {available: true, registered: true},
  };
  const done = setupSteps(ready);
  assert.equal(setupLeft(done), 0, '대화 모델은 선택이라 세지 않는다');
  assert.equal(done.find((s) => s.key === 'model').done, false);
  assert.equal(done.find((s) => s.key === 'phone').done, false, '휴대폰도 선택이다');
  const linked = setupSteps({...ready, status: {...ready.status, phone: {available: true, phones: 1}}});
  assert.equal(linked.find((s) => s.key === 'phone').done, true);
  const half = setupSteps({...ready, academicTask: {available: true, registered: false}});
  assert.equal(half.find((s) => s.key === 'schedule').done, false, '두 예약을 모두 켜야 끝');
  const expired = setupSteps({...ready, status: {...ready.status, eclass: {...ready.status.eclass, needLogin: true}}});
  assert.equal(expired.find((s) => s.key === 'login').done, false);
  // 예약 실행을 쓰지 않는 환경에서는 그 단계를 보여 주지 않는다
  const dev = setupSteps({...ready, eclassTask: {available: false, registered: false}, academicTask: {available: false, registered: false}});
  assert.ok(!dev.some((s) => s.key === 'schedule'));
});

test('하루 시간표는 설정한 값을 따른다', () => {
  const row = (groups, key) => groups.flatMap((g) => g.rows).find((r) => r.key === key);
  const base = dayPlan();
  assert.deepEqual(row(base, 'eclass').times, [0, 240, 480, 720, 960, 1200]);
  assert.equal(row(base, 'eclass').text, '4시간마다');
  const mine = dayPlan({
    eclass: {hours: 12, slots: ['00:00', '12:00'], on: false},
    academic: {at: '08:00', on: true},
    briefing: {time: '07:30', on: true},
  });
  assert.deepEqual(row(mine, 'eclass').times, [0, 720]);
  assert.equal(row(mine, 'eclass').off, '/settings/sources');
  assert.equal(row(mine, 'academic').off, undefined);
  assert.deepEqual([row(mine, 'briefing').times[0], row(mine, 'briefing').text], [450, '7시 30분']);
});
