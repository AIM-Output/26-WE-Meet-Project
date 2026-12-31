// F16 팀플 (Frontend-Route 18절) — 서버: F16_Team_agent/team/api.py
//
// 방의 날짜와 분은 한국 시각이다. 날짜는 'YYYY-MM-DD' 글자 그대로 다루고(이 PC 의 시간대로 옮기지 않는다), 하루의 시각은 0시부터 센 분이다.
// 한 사람의 되는 시간은 날짜마다 칸 수만큼의 '0' · '1' 글자 — 칸 하나가 30분.
// 이 파일은 화면 부품을 부르지 않는다 — tests/team.test.mjs 가 그대로 읽는다.

export const STEP = 30;

/** 이름표 — 방의 사람들에게 보인다. 이름만 꼭 있어야 한다 */
export interface TeamCard {
  name: string;
  dept: string;
  sid: string;
}

/** {날짜: '0011…'} */
export type Slots = Record<string, string>;

/** 방장이 확정한 만날 시간 */
export interface Confirmed {
  date: string;
  start: number;
  length: number;
  place: string;
  note: string;
  at: string;
}

interface RoomBase {
  id: string;
  name: string;
  code: string;
  dates: string[];
  from: number;
  to: number;
  /** 만날 길이(분) */
  length: number;
  confirmed: Confirmed | null;
  isHost: boolean;
  createdAt: string;
  expiresAt: string;
}

/** 목록의 방 — 사람은 수만 */
export interface RoomBrief extends RoomBase {
  members: number;
  answered: number;
  /** 내가 되는 시간을 냈다 */
  mine: boolean;
}

export interface Member extends TeamCard {
  id: string;
  isHost: boolean;
  isMe: boolean;
  slots: Slots | null;
  answeredAt: string | null;
  joinedAt: string;
}

export interface Room extends RoomBase {
  rev: number;
  members: Member[];
}

/** 추천 시간 — from~to 안의 어디서 시작해도 같은 사람들이 된다 */
export interface BestTime {
  date: string;
  from: number;
  to: number;
  count: number;
  /** 되는 시간을 낸 사람 수 */
  of: number;
  /** 낸 사람 가운데 안 되는 사람의 id */
  missing: string[];
}

/** 지금 — 방과 같은 한국 시각 */
export interface Clock {
  date: string;
  minute: number;
}

export interface RoomView {
  room: Room;
  /** 칸마다 되는 사람 수 */
  heat: Record<string, number[]>;
  best: BestTime[];
  now: Clock;
  /** 서버에 닿지 못해 마지막으로 본 것을 보여 줄 때의 까닭 */
  error: string | null;
}

export interface TeamLimits {
  dates: number;
  members: number;
  rooms: number;
  aheadDays: number;
  length: number;
}

export interface TeamView {
  consented: boolean;
  card: TeamCard;
  rooms: RoomBrief[];
  now: Clock;
  checkedAt: string | null;
  error: string | null;
  limits: TeamLimits;
}

export interface Autofill {
  slots: Slots;
  /** 방의 칸과 겹쳐 비워 둔 일정의 수. allDay 는 하루 종일이라 칸으로 옮기지 못한 것 */
  seen: { classes: number; exams: number; events: number; allDay: number };
}

/** /api/status 의 team 칸 */
export interface TeamStatus {
  available: boolean;
  error?: string;
  rooms?: number;
  /** 내가 아직 시간을 내지 않은 방 */
  waiting?: number;
  next?: { id: string; name: string; date: string; start: number; length: number; place: string } | null;
  updatedAt?: string | null;
  /** 캘린더에 넣은 확정들의 도장 — 달라지면 캘린더를 다시 읽는다 */
  calendar?: string | null;
}

export interface RoomInput {
  name: string;
  dates: string[];
  from: number;
  to: number;
  length: number;
}

/** 칸의 자리 — d 는 날짜의 차례, i 는 그날의 칸 차례 */
export interface Cell {
  d: number;
  i: number;
}

// ---------------------------------------------------------------- 날짜와 시각

const WEEKDAYS = "일월화수목금토";
const pad = (n: number) => String(n).padStart(2, "0");
const parts = (day: string) => day.split("-").map(Number) as [number, number, number];
const utc = (day: string) => {
  const [y, m, d] = parts(day);
  return new Date(Date.UTC(y, m - 1, d));
};

/** 날짜에 n일을 더한다 — 글자로만 센다 */
export function addDays(day: string, n: number): string {
  const d = utc(day);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export const weekday = (day: string) => WEEKDAYS[utc(day).getUTCDay()];
/** 0 = 일요일 */
export const weekdayIndex = (day: string) => utc(day).getUTCDay();

/** '14:00' — 하루의 끝은 '24:00' */
export const clock = (minute: number) => `${pad(Math.floor(minute / 60))}:${pad(minute % 60)}`;

/** '1월 5일(화)' */
export function dayLabel(day: string): string {
  const [, m, d] = parts(day);
  return `${m}월 ${d}일(${weekday(day)})`;
}

/** '1/5' */
export function dayShort(day: string): string {
  const [, m, d] = parts(day);
  return `${m}/${d}`;
}

/** '1월 5일(화) 14:00–15:30' */
export const whenLabel = (day: string, start: number, length: number) => `${dayLabel(day)} ${clock(start)}–${clock(start + length)}`;

/** '30분' · '1시간' · '1시간 30분' */
export function lengthLabel(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return [h ? `${h}시간` : "", m ? `${m}분` : ""].filter(Boolean).join(" ") || "0분";
}

/** 후보 날짜를 한 줄로 — 이어진 날이면 '1월 5일(월) ~ 9일(금)', 아니면 '1월 5일(월) 외 3일' */
export function datesLabel(dates: string[]): string {
  if (!dates.length) return "";
  const [first, last] = [dates[0], dates[dates.length - 1]];
  if (dates.length === 1) return dayLabel(first);
  if (addDays(first, dates.length - 1) !== last) return `${dayLabel(first)} 외 ${dates.length - 1}일`;
  const sameMonth = first.slice(0, 7) === last.slice(0, 7);
  return `${dayLabel(first)} ~ ${sameMonth ? `${parts(last)[2]}일(${weekday(last)})` : dayLabel(last)}`;
}

/** 그 칸이 이미 지났다 — 시작한 칸은 지난 것으로 본다 */
export const isPast = (now: Clock, day: string, minute: number) => day < now.date || (day === now.date && minute < now.minute);

// ---------------------------------------------------------------- 초대 코드

export const CODE_LENGTH = 8;

/** 넣은 글자 → 코드. 빈칸 · 줄표는 빼고 대문자로 */
export const cleanCode = (text: string) => text.replace(/[\s-]/g, "").toUpperCase().slice(0, CODE_LENGTH);

/** 읽기 쉽게 네 글자씩 — 'ABCD-2345' */
export const spacedCode = (code: string) => (code.length > 4 ? `${code.slice(0, 4)}-${code.slice(4)}` : code);

// ---------------------------------------------------------------- 되는 시간

export const cellCount = (room: Pick<RoomBase, "from" | "to">) => Math.max(0, Math.floor((room.to - room.from) / STEP));

export function emptySlots(room: Pick<RoomBase, "dates" | "from" | "to">): Slots {
  const row = "0".repeat(cellCount(room));
  return Object.fromEntries(room.dates.map((day) => [day, row]));
}

/** 방의 날짜와 칸 수에 맞춘 되는 시간 — 빠진 날은 안 되는 것으로 */
export function fitSlots(room: Pick<RoomBase, "dates" | "from" | "to">, slots: Slots | null | undefined): Slots {
  const n = cellCount(room);
  const row = "0".repeat(n);
  return Object.fromEntries(room.dates.map((day) => [day, slots?.[day]?.length === n ? slots[day] : row]));
}

export const isEmptySlots = (slots: Slots) => Object.values(slots).every((row) => !row.includes("1"));

/** 칠한 칸의 수 */
export const countOn = (slots: Slots) => Object.values(slots).reduce((n, row) => n + row.split("1").length - 1, 0);

/** 두 칸을 모서리로 하는 네모를 켜거나 끈다. 지난 칸은 켜지 않는다 */
export function paintRect(room: Pick<RoomBase, "dates" | "from" | "to">, slots: Slots, a: Cell, b: Cell, on: boolean, now?: Clock): Slots {
  const [d0, d1] = [Math.min(a.d, b.d), Math.max(a.d, b.d)];
  const [i0, i1] = [Math.min(a.i, b.i), Math.max(a.i, b.i)];
  const next = { ...slots };
  room.dates.forEach((day, d) => {
    if (d < d0 || d > d1) return;
    const row = next[day].split("");
    for (let i = i0; i <= i1 && i < row.length; i++) {
      if (on && now && isPast(now, day, room.from + i * STEP)) continue;
      row[i] = on ? "1" : "0";
    }
    next[day] = row.join("");
  });
  return next;
}

export const answered = (room: Room) => room.members.filter((m) => m.slots);

export interface Who {
  can: Member[];
  cannot: Member[];
  /** 아직 시간을 내지 않은 사람 — 안 되는 것이 아니라 모르는 것이다 */
  unknown: Member[];
  /** 방의 시간대 밖이 섞여 있어 알 수 없다 */
  outside: boolean;
}

/** 그 날 start 분부터 length 분 동안 내내 되는 사람 */
export function whoCan(room: Room, day: string, start: number, length: number = STEP): Who {
  const first = (start - room.from) / STEP;
  const need = Math.max(1, Math.round(length / STEP));
  const outside = !room.dates.includes(day) || first < 0 || first + need > cellCount(room) || !Number.isInteger(first);
  const who: Who = { can: [], cannot: [], unknown: [], outside };
  for (const m of room.members) {
    if (!m.slots) who.unknown.push(m);
    else if (!outside && m.slots[day]?.slice(first, first + need) === "1".repeat(need)) who.can.push(m);
    else who.cannot.push(m);
  }
  return who;
}

/** 이름들을 한 줄로 — 나는 '나'로 */
export const names = (members: Member[]) => members.map((m) => (m.isMe ? "나" : m.name)).join(", ");

/** 이름표 한 줄 — '인공지능학부 · 22학번' */
export const cardLine = (card: Pick<TeamCard, "dept" | "sid">) => [card.dept, card.sid].filter(Boolean).join(" · ");

// ---------------------------------------------------------------- 방 만들기

/** 하루의 시각 고르기 — 30분마다. 끝 시각에는 24:00 까지 */
export const clockOptions = (from: number, to: number) => Array.from({ length: Math.floor((to - from) / STEP) + 1 }, (_, i) => from + i * STEP);

export const LENGTHS = [30, 60, 90, 120, 180, 240];

/** 그 달의 달력 — 일요일부터, 빈칸은 null */
export function monthGrid(month: string): (string | null)[] {
  const first = `${month}-01`;
  const [y, m] = parts(first);
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const cells: (string | null)[] = Array.from({ length: weekdayIndex(first) }, () => null);
  for (let d = 1; d <= days; d++) cells.push(`${month}-${pad(d)}`);
  while (cells.length % 7) cells.push(null);
  return cells;
}

/** 'YYYY-MM' 에 n 달을 더한다 */
export function addMonths(month: string, n: number): string {
  const [y, m] = parts(`${month}-01`);
  const d = new Date(Date.UTC(y, m - 1 + n, 1));
  return d.toISOString().slice(0, 7);
}

/** '2027년 1월' */
export const monthLabel = (month: string) => `${Number(month.slice(0, 4))}년 ${Number(month.slice(5, 7))}월`;

/** 오늘부터 이어지는 평일 n일 — 방 만들기의 '평일 5일' */
export function nextWeekdays(today: string, n: number): string[] {
  const out: string[] = [];
  for (let day = today; out.length < n; day = addDays(day, 1)) {
    const w = weekdayIndex(day);
    if (w !== 0 && w !== 6) out.push(day);
  }
  return out;
}

/** 방을 만들 수 있는 값인가 — 안 되면 까닭 */
export function roomProblem(room: RoomInput, limits: Pick<TeamLimits, "dates" | "length">): string | null {
  if (!room.name.trim()) return "방 이름을 적어 주세요";
  if (!room.dates.length) return "후보 날짜를 하나 이상 골라 주세요";
  if (room.dates.length > limits.dates) return `후보 날짜는 ${limits.dates}일까지 고를 수 있습니다`;
  if (room.to <= room.from) return "끝나는 시각이 시작보다 뒤여야 합니다";
  if (room.length > room.to - room.from) return "만날 길이가 하루의 시간대보다 깁니다";
  if (room.length > limits.length) return `만날 길이는 ${lengthLabel(limits.length)}까지입니다`;
  return null;
}

// ---------------------------------------------------------------- 목록 · 대시보드

/** 목록에서 방 하나의 형편
 *  confirmed 만날 시간이 정해졌다 · done 정한 시간이 지났다 · over 후보 날짜가 다 지났다
 *  mine 내가 아직 시간을 내지 않았다 · all 모두 냈다 · waiting 남을 기다린다 */
export type RoomState = "confirmed" | "done" | "over" | "mine" | "all" | "waiting";

export function roomState(room: Pick<RoomBrief, "confirmed" | "dates" | "mine" | "answered" | "members">, now: Clock): RoomState {
  const c = room.confirmed;
  if (c) return isPast(now, c.date, c.start + c.length) ? "done" : "confirmed";
  if (room.dates[room.dates.length - 1] < now.date) return "over";
  if (!room.mine) return "mine";
  return room.members > 1 && room.answered >= room.members ? "all" : "waiting";
}

/** 오늘 — 방과 같은 한국 시각의 날짜 */
export const kstToday = (at: Date = new Date()) => new Date(at.getTime() + 9 * 3_600_000).toISOString().slice(0, 10);

/** '오늘 15:00' · '내일 15:00' · '1월 5일(화) 15:00' */
export function soonLabel(day: string, start: number, today: string): string {
  const near = day === today ? "오늘" : day === addDays(today, 1) ? "내일" : dayLabel(day);
  return `${near} ${clock(start)}`;
}

export interface TeamTile {
  value: string;
  sub: string;
  tone?: "default" | "warn";
}

/** 대시보드 기능 판의 팀플 칸 — 내가 할 일(시간 내기)이 먼저, 그다음 다가오는 만남 */
export function teamTile(status: TeamStatus | undefined, today: string): TeamTile {
  if (!status?.available) return { value: "—", sub: "팀플 기능을 불러오지 못했습니다" };
  const next = status.next ? `${soonLabel(status.next.date, status.next.start, today)} · ${[status.next.name, status.next.place].filter(Boolean).join(" · ")}` : null;
  if (status.waiting) return { value: `시간 낼 방 ${status.waiting}개`, sub: next ? `다음 만남 ${next}` : "되는 시간을 아직 내지 않았습니다", tone: "warn" };
  if (status.next) return { value: soonLabel(status.next.date, status.next.start, today), sub: [status.next.name, status.next.place].filter(Boolean).join(" · ") };
  if (status.rooms) return { value: `방 ${status.rooms}개`, sub: "겹치는 시간을 찾는 중입니다" };
  return { value: "방 만들기", sub: "팀원들과 만날 시간을 한 번에 맞춥니다" };
}
