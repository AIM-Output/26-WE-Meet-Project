// 날짜 유틸 — 전부 로컬 시간 기준. 백엔드도 tz 없는 ISO 문자열을 그대로 저장한다.

const pad = (n: number) => String(n).padStart(2, "0");

export const WEEKDAY_KO = ["일", "월", "화", "수", "목", "금", "토"];

/** Date → 'YYYY-MM-DD' */
export function toDateStr(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Date → 'YYYY-MM-DDTHH:MM:SS' (로컬, tz 없음) */
export function toLocalIso(d: Date): string {
  return `${toDateStr(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/** Date → datetime-local input 값 'YYYY-MM-DDTHH:MM' */
export function toInputDateTime(d: Date): string {
  return `${toDateStr(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** 'YYYY-MM-DD' 또는 ISO → Date (로컬) */
export function parseLocal(s: string): Date {
  // Date 생성자는 'YYYY-MM-DD' 를 UTC 로 해석하므로 직접 쪼갠다.
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/);
  if (!m) return new Date(s);
  return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] ?? 0), +(m[5] ?? 0), +(m[6] ?? 0));
}

export function startOfDay(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

export function addDays(d: Date, n: number): Date {
  const r = new Date(d);
  r.setDate(r.getDate() + n);
  return r;
}

export function isSameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

/** 오늘 기준 D-day (양수 = 남음, 0 = 오늘, 음수 = 지남) */
export function daysUntil(target: Date, now = new Date()): number {
  const ms = startOfDay(target).getTime() - startOfDay(now).getTime();
  return Math.round(ms / 86_400_000);
}

export function ddayLabel(n: number): string {
  if (n === 0) return "D-Day";
  return n > 0 ? `D-${n}` : `D+${-n}`;
}

export function fmtTime(d: Date): string {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** '9월 16일 (수) 16:00' */
export function fmtDateTime(d: Date, withTime = true): string {
  const base = `${d.getMonth() + 1}월 ${d.getDate()}일 (${WEEKDAY_KO[d.getDay()]})`;
  return withTime ? `${base} ${fmtTime(d)}` : base;
}

/** '2026년 9월 21일 월요일' */
export function fmtLongDate(d: Date): string {
  return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 ${WEEKDAY_KO[d.getDay()]}요일`;
}

/** '3분 전' · '2시간 전' · '어제' · '9/21' */
export function fmtRelative(s: string | Date | null | undefined, now = new Date()): string {
  if (!s) return "-";
  const d = typeof s === "string" ? parseLocal(s.replace(" ", "T")) : s;
  if (isNaN(d.getTime())) return String(s);
  const min = Math.round((now.getTime() - d.getTime()) / 60_000);
  if (min < 1) return "방금";
  if (min < 60) return `${min}분 전`;
  const h = Math.floor(min / 60);
  if (h < 24 && isSameDay(d, now)) return `${h}시간 전`;
  const days = daysUntil(now, d);
  if (days === 1) return `어제 ${fmtTime(d)}`;
  if (days < 7) return `${days}일 전`;
  return `${d.getMonth() + 1}/${d.getDate()}`;
}

/** 자동 수집이 이만큼 조용하면 화면이 알린다. 예약이 살아 있으면 PC 를 켤 때 놓친 것을 따라잡으므로, 나흘이 지났으면 예약이 꺼졌거나
 *  지워진 것이다(사흘은 주말 동안 PC 를 꺼 둔 것일 수 있다). */
export const QUIET_DAYS = 4;

/** 마지막으로 성공한 수집이 나흘 넘게 지났으면 그 날수, 아니면 null. 한 번도 없었으면 null — '아직 수집하지 않았습니다'가 따로 말한다 */
export function quietDays(at: string | null | undefined, now = new Date()): number | null {
  if (!at) return null;
  const n = daysUntil(now, parseLocal(at.replace(" ", "T")));
  return n >= QUIET_DAYS ? n : null;
}

/** 마감 표시: '오늘 23:59' · '내일 18:00' · '9/28(월) 23:59' */
export function fmtDue(d: Date, now = new Date()): string {
  const n = daysUntil(d, now);
  const t = fmtTime(d);
  if (n === 0) return `오늘 ${t}`;
  if (n === 1) return `내일 ${t}`;
  if (n === -1) return `어제 ${t}`;
  return `${d.getMonth() + 1}/${d.getDate()}(${WEEKDAY_KO[d.getDay()]}) ${t}`;
}

const isMidnight = (d: Date) => d.getHours() === 0 && d.getMinutes() === 0;

/** 과제 마감이 속한 날 — 00:00 마감은 전날 밤으로 본다. '10월 4일 자정까지'가 e클래스에는 10/5 00:00 으로 적힌다
 *  (F6 알림 D-3·D-1·당일과 같은 규칙). D-day 칩·캘린더 태그에 쓴다. */
export function deadlineDay(d: Date): Date {
  return isMidnight(d) ? addDays(startOfDay(d), -1) : d;
}

/** 과제 마감 표시 — fmtDue 와 같되 00:00 마감은 전날 '24:00' ('오늘 24:00' · '10/4(일) 24:00') */
export function fmtDeadline(d: Date, now = new Date()): string {
  if (!isMidnight(d)) return fmtDue(d, now);
  const day = deadlineDay(d);
  const n = daysUntil(day, now);
  if (n === 0) return "오늘 24:00";
  if (n === 1) return "내일 24:00";
  if (n === -1) return "어제 24:00";
  return `${day.getMonth() + 1}/${day.getDate()}(${WEEKDAY_KO[day.getDay()]}) 24:00`;
}

/** 과제 마감 긴 표시 — '10월 4일 (일) 24:00' */
export function fmtDeadlineLong(d: Date): string {
  return isMidnight(d) ? `${fmtDateTime(deadlineDay(d), false)} 24:00` : fmtDateTime(d);
}

/** '9/28(월)' */
export function fmtMD(d: Date): string {
  return `${d.getMonth() + 1}/${d.getDate()}(${WEEKDAY_KO[d.getDay()]})`;
}

/** 시간 수 → '30분' · '3시간' · '1시간 30분' */
export function fmtHours(h: number): string {
  const m = Math.round(h * 60);
  if (m < 60) return `${m}분`;
  const hh = Math.floor(m / 60);
  const mm = m % 60;
  return mm ? `${hh}시간 ${mm}분` : `${hh}시간`;
}

/** 'YYYY-MM-DD HH:MM' (동기화 시각 표시용) → '9/21 12:51' */
export function fmtShortStamp(s: string | null | undefined): string {
  if (!s) return "-";
  const d = parseLocal(s.replace(" ", "T"));
  if (isNaN(d.getTime())) return s;
  return `${d.getMonth() + 1}/${d.getDate()} ${fmtTime(d)}`;
}
