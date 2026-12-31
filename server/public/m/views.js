'use strict';
// 휴대폰에서 보는 것 (요구사항정의서 C5) — PC 에서 고른 종류마다 화면 하나. 받은 것을 그리기만 하고 고치지는 않는다.
// 자료의 모양은 PC 가 정하고(C5_Phone_agent/phone/picks.py) 서버는 속을 보지 않고 맡아 둔다. 빈 칸은 아예 오지 않는다.
// 오늘 · D-3 · 지남은 볼 때마다 여기서 센다. PC 가 며칠 꺼져 있었으면 그사이 지난 것이 섞여 온다.
// 글은 글자로만 넣고(innerHTML 을 쓰지 않는다) 링크는 http(s) 만 건다. phone.js 보다 먼저 읽히고, 두 파일은 이름을 함께 쓴다.

// ---------- 날짜 ----------

const DAY = 86_400_000;

const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
/** 오늘부터 며칠 뒤인가. 지났으면 음수 */
const daysLeft = (date) => Math.round((startOfDay(date) - startOfDay(new Date())) / DAY);
/** '2026-10-20' · '2026-10-20T13:00'. 앞의 것은 new Date() 가 세계시로 읽으므로 쪼개서 읽는다 */
const localDate = (text) => {
  const [year, month, day, hour = 0, minute = 0] = text.split(/\D/).map(Number);
  return new Date(year, month - 1, day, hour, minute);
};

const NEAR = { [-1]: '어제', 0: '오늘', 1: '내일' };
const longDay = new Intl.DateTimeFormat('ko', { month: 'long', day: 'numeric', weekday: 'long' });
const clock = (date) => `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
const dayName = (date) => NEAR[daysLeft(date)] ?? longDay.format(date);
const shortDay = (date) => NEAR[daysLeft(date)] ?? `${date.getMonth() + 1}/${date.getDate()}(${'일월화수목금토'[date.getDay()]})`;
const moment = (date) => `${dayName(date)} ${clock(date)}`;

/** 마감 — 00:00 은 앞날의 24:00 으로 읽는다(PC 와 같다). 시각이 없으면 그날이 끝날 때까지다 */
function dueOf(text) {
  const at = localDate(text);
  const timed = text.length > 10;
  const midnight = timed && clock(at) === '00:00';
  const day = new Date(at.getFullYear(), at.getMonth(), at.getDate() - (midnight ? 1 : 0));
  const time = midnight ? '24:00' : timed ? clock(at) : '';
  const over = timed ? at < new Date() : daysLeft(day) < 0;
  return { day, time, over, words: `${shortDay(day)}${time && ` ${time}`}까지`, tag: over ? ['지남', 'hot'] : countdown(day) };
}

function countdown(day) {
  const n = daysLeft(day);
  return n ? [`D-${n}`, n <= 3 ? 'hot' : ''] : ['오늘', 'hot'];
}

const spanOf = (minutes) =>
  [minutes >= 60 && `${Math.floor(minutes / 60)}시간`, minutes % 60 > 0 && `${minutes % 60}분`].filter(Boolean).join(' ');

// ---------- 조각 ----------

function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child || child === 0));
  return node;
}

const SVG = 'http://www.w3.org/2000/svg';
function icon(name, className) {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', className);
  svg.setAttribute('aria-hidden', 'true');
  svg.append(document.createElementNS(SVG, 'use'));
  svg.firstChild.setAttribute('href', `#i-${name}`);
  return svg;
}
const mark = ([name, color]) => icon(name, `mark mark--${color}`);

/** 가운뎃점으로 잇는다. 줄이 바뀌어도 점이 줄 앞으로 오지 않게 앞 글자에 붙여 둔다('해외·교환' 안의 점도) */
const join = (...words) => words.filter(Boolean).map((word) => word.replaceAll('·', '\u2060·')).join('\u00a0· ');
const list = (rows) => el('ul', 'items', ...rows);
const head = (words, more) => el('h2', 'day', words, more && el('span', 'day__more', more));
const dayHead = (date) => head(dayName(date), daysLeft(date) in NEAR && longDay.format(date));
const note = (words) => el('p', 'note', words);
const empty = (words, picture) => el('div', 'empty', mark(picture), el('p', '', words));

/** 과목 색 — 받은 값이 색 모양일 때만 칠한다 */
function strip(color) {
  const node = el('span', 'strip');
  if (/^#[0-9a-f]{6}$/i.test(color)) node.style.backgroundColor = color;
  return node;
}

const timeCell = (from, to) => el('p', 'entry__time', from, to && el('span', '', to));

function gauge(value, max, words, tone) {
  const bar = el('span', tone && `is-${tone}`);
  bar.style.width = `${max > 0 ? Math.min(100, (100 * value) / max) : 0}%`;
  return el('div', 'gauge', el('span', 'gauge__track', bar), el('span', 'gauge__words', words));
}

function titleOf(words, url) {
  if (!/^https?:\/\//.test(url)) return el('p', 'entry__title', words);
  const link = el('a', '', words.slice(0, -4), el('span', 'keep', words.slice(-4), icon('open', 'glyph'))); // 그림만 다음 줄로 떨어지지 않게
  Object.assign(link, { href: url, target: '_blank', rel: 'noopener noreferrer' });
  return el('p', 'entry__title', link);
}

/** 목록의 한 줄. 앞(시각 · 색 · 그림) | 제목과 글 | 딱지. quiet 는 지나갔거나 끝낸 것, off 는 없어진 것(휴강) */
function entry({ lead = [], title, url, lines = [], tags = [], quiet, off }) {
  const text = lines.filter(Boolean).map((line) => (typeof line === 'string' ? el('p', 'entry__line', line) : line));
  const labels = tags.filter(Boolean).map(([words, tone]) => el('span', `tag${tone ? ` tag--${tone}` : ''}`, words));
  return el(
    'li',
    `entry${quiet ? ' is-quiet' : ''}${off ? ' is-off' : ''}`,
    ...lead,
    el('div', 'entry__text', titleOf(title, url), ...text),
    labels.length > 0 && el('p', 'entry__tags', ...labels),
  );
}

/** 접어 둔 것 — 한 번 펼치면 새 내용이 와서 다시 그려도 펼친 채로 둔다 */
const unfolded = new Set();
function fold(key, words, ...children) {
  const box = el('details', 'soon', el('summary', '', el('b', '', words), icon('caret', 'glyph soon__caret')), el('div', 'soon__body', ...children));
  box.open = unfolded.has(key);
  box.addEventListener('toggle', () => (box.open ? unfolded.add(key) : unfolded.delete(key)));
  return box;
}

function groupBy(rows, keyOf) {
  const groups = new Map();
  for (const row of rows) {
    const key = keyOf(row);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return groups;
}

// ---------- 일정 ----------

const NEAR_DAYS = 14; // 두 주까지 펼쳐 두고 그 뒤는 접는다

/** 과제 마감과 시험은 그것도 골랐을 때만 섞여 보인다. 고르지 않은 것은 이 휴대폰에 오지 않는다 */
function drawSchedule({ events = [] }, picks) {
  const today = startOfDay(new Date());
  const rows = [
    ...events.map((event) => eventRow(event, today)),
    ...(picks.assignments?.items ?? []).filter((a) => a.due && !a.done).map(deadlineRow),
    ...(picks.exams?.items ?? []).map(examRow),
  ]
    .filter((row) => (row.last ?? row.day) >= today)
    .sort((a, b) => a.day - b.day || a.time.localeCompare(b.time)); // 시각이 없는 것이 먼저 온다
  const near = [];
  const far = [];
  let later = 0;
  for (const [, group] of groupBy(rows, (row) => +row.day)) {
    const { day } = group[0];
    const isNear = daysLeft(day) < NEAR_DAYS;
    if (!isNear) later += group.length;
    (isNear ? near : far).push(dayHead(day), list(group.map((row) => row.node)));
  }
  if (!rows.length || rows[0].day > today) near.unshift(dayHead(today), el('p', 'none', '오늘은 일정이 없습니다'));
  return [...near, later > 0 && fold('later', `두 주 뒤부터 ${later}건 보기`, ...far)];
}

const EVENT_KINDS = { todo: '할 일', academic: '학사일정' };

function eventRow(event, today) {
  const now = new Date();
  const from = localDate(event.start);
  const to = event.end ? localDate(event.end) : null;
  const timed = event.start.length > 10;
  const began = startOfDay(from) < today; // 며칠째 이어지는 것은 오늘에 둔다
  const long = to && startOfDay(to) > startOfDay(from);
  const live = timed && to && !event.off && from <= now && now < to;
  return {
    day: began ? today : startOfDay(from),
    last: startOfDay(to ?? from),
    time: timed && !began ? clock(from) : '',
    node: entry({
      lead: [timeCell(!timed ? '종일' : began ? '계속' : clock(from), timed && to && !long && clock(to)), strip(event.color)],
      title: event.title,
      lines: [join(EVENT_KINDS[event.kind], event.place, long && `${shortDay(to)}${timed ? ` ${clock(to)}` : ''}까지`), event.memo],
      tags: [live && ['지금', 'ok'], event.off && ['휴강', 'warn'], event.extra && ['보강', 'ok'], event.done && ['끝냄', 'ok']],
      quiet: event.off || event.done || (timed && (to ?? from) < now),
      off: event.off,
    }),
  };
}

function deadlineRow(a) {
  const due = dueOf(a.due);
  return {
    day: due.day,
    time: due.time,
    node: entry({
      lead: [timeCell(due.time || '종일'), strip(a.color)],
      title: a.title,
      url: a.url,
      lines: [`${a.course} ${a.type} 마감`],
      tags: [due.over && due.tag],
    }),
  };
}

function examRow(exam) {
  return {
    day: localDate(exam.date),
    time: exam.time ?? '',
    node: entry({
      lead: [timeCell(exam.time ?? '미정', exam.end), strip(exam.color)],
      title: `${exam.course} ${exam.title}`,
      lines: [exam.place],
      tags: examTags(exam),
    }),
  };
}

// ---------- 과제 ----------

function drawAssignments({ items = [], setup }) {
  const picture = VIEWS.assignments.mark;
  if (setup) return [empty('PC에서 E클래스를 연결하면 과제가 보입니다', picture)];
  const todo = [];
  const late = [];
  const done = [];
  for (const a of items) {
    const due = a.due && dueOf(a.due);
    const group = a.done ? done : due?.over ? late : todo;
    group.push(
      entry({
        lead: [strip(a.color)],
        title: a.title,
        url: a.url,
        lines: [`${a.course} ${a.type}`, due ? due.words : '마감 없음'],
        tags: [a.done ? [a.submitted ? '제출함' : '끝냄', 'ok'] : due && due.tag],
        quiet: a.done,
      }),
    );
  }
  return [
    ...(todo.length ? [head('해야 할 것', todo.length), list(todo)] : [empty('지금 해야 할 과제가 없습니다', picture)]),
    ...(late.length ? [head('마감이 지난 것', late.length), list(late.reverse())] : []),
    done.length > 0 && fold('done', `끝낸 것 ${done.length}건 보기`, list(done.reverse())),
  ];
}

// ---------- 시험 · 발표 ----------

const examTags = (exam) => [exam.ready && ['준비 완료', 'ok'], exam.check && ['확인 필요', 'warn'], exam.guess && ['임의 일정', 'warn']];

function drawExams({ items = [], days = [] }) {
  const coming = items.filter((exam) => daysLeft(localDate(exam.date)) >= 0);
  const plan = days.filter((day) => daysLeft(localDate(day.date)) >= 0);
  const rows = coming.map((exam) => {
    const day = localDate(exam.date);
    const time = exam.time ? `${exam.time}${exam.end ? `~${exam.end}` : ''}${exam.classTime ? ' (수업 시간)' : ''}` : '시각 미정';
    return entry({
      lead: [strip(exam.color)],
      title: `${exam.course} ${exam.title}`,
      lines: [
        join(`${shortDay(day)} ${time}`, exam.place),
        exam.scope && `범위 ${exam.scope}`,
        exam.percent >= 0 && gauge(exam.percent, 100, `공부 ${exam.percent}%`),
      ],
      tags: [countdown(day), ...examTags(exam)],
    });
  });
  return [
    rows.length ? list(rows) : empty('다가오는 시험이 없습니다', VIEWS.exams.mark),
    coming.some((exam) => exam.guess) &&
      note('임의 일정은 아직 공지가 없어서 PC가 수업 요일에 맞춰 잡아 둔 날짜입니다. 공지가 나오면 바뀝니다.'),
    plan.length > 0 && el('h2', 'part', '공부 계획'),
    ...plan.flatMap((day) => [dayHead(localDate(day.date)), list(day.blocks.map(blockRow))]),
  ];
}

const blockRow = (block) =>
  entry({
    lead: [block.time && timeCell(block.time, block.end), strip(block.color)],
    title: `${block.course}${block.review ? ' 복습' : ''}`,
    lines: [join(block.pages && `${block.pages}쪽`, spanOf(block.minutes))],
    tags: [block.done && ['끝냄', 'ok']],
    quiet: block.done,
  });

// ---------- 출결 ----------

const LEVELS = { safe: ['안전', 'ok'], caution: ['주의', 'warn'], danger: ['위험', 'hot'], over: ['초과', 'hot'] };

function drawAttendance({ items = [] }) {
  if (!items.length) return [empty('이번 학기에 출결을 세는 과목이 없습니다', VIEWS.attendance.mark)];
  return [list(items.map(courseRow)), note('PC에 적은 출결로 센 것입니다. 어느 날 빠졌는지는 PC에서 볼 수 있습니다.')];
}

function courseRow(course) {
  const about = { lead: [strip(course.color)], title: course.title };
  const level = LEVELS[course.level];
  if (!level) return entry({ ...about, lines: [course.when, course.when ? '이번 학기 수업이 없어 셀 수 없습니다' : 'PC에서 요일과 교시를 넣으면 셉니다'] });
  const room = { over: `허용한 횟수를 ${course.over}회 넘었습니다`, danger: '한 번 더 빠지면 F입니다' };
  return entry({
    ...about,
    lines: [
      course.when,
      gauge(course.absent, course.allowed, `결석 ${course.absent} / ${course.allowed}회`, level[1]),
      room[course.level] ?? `${course.left}번 더 빠질 수 있습니다`,
      join(`출석 ${course.present}`, `지각 ${course.late}`, `공결 ${course.excused}`),
    ],
    tags: [level],
  });
}

// ---------- E클래스 글 ----------

const POST_MARKS = {
  공지: ['notice', 'yellow'],
  '자료실 글': ['board', 'blue'],
  강의자료: ['material', 'blue'],
};

function drawPosts({ items = [], setup }) {
  const picture = VIEWS.posts.mark;
  if (setup) return [empty('PC에서 E클래스를 연결하면 글이 보입니다', picture)];
  if (!items.length) return [empty('아직 올라온 글이 없습니다', picture)];
  const days = groupBy(items, (post) => (post.at ? dayName(localDate(post.at)) : '올라온 날 모름'));
  return [...days].flatMap(([day, posts]) => [head(day), list(posts.map(postRow))]);
}

const postRow = (post) =>
  entry({
    lead: [mark(POST_MARKS[post.type] ?? VIEWS.posts.mark)],
    title: post.title,
    url: post.url,
    lines: [join(`${post.course} ${post.type}`, post.files && `첨부 ${post.files}개`), post.text && el('p', 'entry__line entry__line--short', post.text)],
  });

// ---------- 장학 · 대외활동 ----------

const FIRST = 30; // 이만큼 펼쳐 두고 나머지는 접는다

/** 마감이 지난 공고는 뺀다. 내가 진행 상태를 적어 둔 것은 지나도 둔다 */
function drawPostings(items, key) {
  const rows = items
    .map((item) => ({ ...item, due: item.deadline && dueOf(item.deadline) }))
    .filter((item) => item.progress || !item.due?.over)
    .map((item) =>
      entry({
        title: item.title,
        url: item.url,
        lines: [
          join(item.org, item.type, item.place),
          item.due ? item.due.words : join('마감이 적혀 있지 않습니다', item.posted && `${shortDay(localDate(item.posted))}에 올라온 글`),
        ],
        tags: [item.due && item.due.tag, item.progress && [item.progress], item.match && ['내 관심사', 'ok']],
        quiet: item.due?.over,
      }),
    );
  return rows.length > 0 && [list(rows.slice(0, FIRST)), rows.length > FIRST && fold(key, `나머지 ${rows.length - FIRST}건 보기`, list(rows.slice(FIRST)))];
}

const drawScholarships = ({ items = [] }) => [
  ...(drawPostings(items, 'scholarships') || [empty('지금 신청할 수 있는 장학금이 없습니다', VIEWS.scholarships.mark)]),
  note('나에게 맞는 장학금인지는 PC의 장학 화면에서 볼 수 있습니다. 신청은 공고에 적힌 곳에서 직접 합니다.'),
];

const drawOpportunities = ({ items = [] }) =>
  drawPostings(items, 'opportunities') || [empty('모집 중인 활동이 없습니다', VIEWS.opportunities.mark)];

// ---------- 졸업요건 ----------

const VERDICTS = { 충족: 'ok', 부족: 'hot', '확인 필요': 'warn' };
const CERTS = { done: ['충족', 'ok'], todo: ['미충족', 'hot'], unknown: ['확인 필요', 'warn'] };
const credits = (n) => Math.round(n * 10) / 10;

function drawGraduation({ setup, verdict, required, earned, left = 0, areas = [], checks = [], certs = [] }) {
  if (setup) return [empty('PC에서 이수한 과목을 가져오면 졸업요건이 보입니다', VIEWS.graduation.mark)];
  const total = entry({
    title: '전체 학점',
    lines: required
      ? [gauge(earned, required, `${credits(earned)} / ${credits(required)}학점`, left > 0 ? '' : 'ok'), left > 0 ? `${credits(left)}학점 남았습니다` : '필요한 학점을 채웠습니다']
      : [`${credits(earned)}학점`],
    tags: [[verdict, VERDICTS[verdict]]],
  });
  const part = (words, rows) => (rows.length ? [head(words), list(rows)] : []);
  return [
    list([total]),
    ...part('영역별', areas.map(creditRow)),
    ...part('교양 영역 조건', checks.map(creditRow)),
    ...part('졸업인증', certs.map((cert) => entry({ title: cert.title, tags: [CERTS[cert.state] ?? CERTS.unknown] }))),
    note('참고용입니다. 공식 졸업사정이 아닙니다. 최종 확인은 학과 사무실이나 학사정보시스템에서 하세요.'),
  ];
}

/** 영역(ok) 또는 교양 조건(state). 영역은 학점을 다 채웠는데 ok 가 아니면 꼭 들어야 할 과목이 남은 것이다 */
function creditRow({ title, required = 0, earned, ok, state }) {
  if (!required) return entry({ title, lines: [`${credits(earned)}학점`] });
  const met = ok || state === 'ok';
  const short = credits(required - earned);
  const unsure = state === 'unknown' || short <= 0;
  return entry({
    title,
    lines: [gauge(earned, required, `${credits(earned)} / ${credits(required)}학점`, met ? 'ok' : ''), !met && !state && short <= 0 && '학점은 채웠습니다. 남은 필수 과목은 PC에서 확인해 주세요'],
    tags: [met ? ['충족', 'ok'] : unsure ? ['확인 필요', 'warn'] : [`부족 ${short}`, 'hot']],
  });
}

// ---------- 차례 ----------

/** 종류 → 이름 · 그림(PC 앱과 같다) · 그리기. 탭이 이 순서로 놓인다. 브리핑은 알림뿐이라 없다 */
const VIEWS = {
  schedule: { label: '일정', mark: ['schedule', 'green'], draw: drawSchedule },
  assignments: { label: '과제', mark: ['assignment', 'blue'], draw: drawAssignments },
  exams: { label: '시험·발표', mark: ['exam', 'apricot'], draw: drawExams },
  attendance: { label: '출결', mark: ['attendance', 'blue'], draw: drawAttendance },
  posts: { label: 'E클래스 글', mark: ['notice', 'yellow'], draw: drawPosts },
  scholarships: { label: '장학', mark: ['scholarship', 'yellow'], draw: drawScholarships },
  opportunities: { label: '대외활동', mark: ['opportunity', 'rose'], draw: drawOpportunities },
  graduation: { label: '졸업요건', mark: ['graduation', 'green'], draw: drawGraduation },
};
