// 학기 — 지금 학기 · 학기 선택 · '왜 비었는지' (전역 결정 G8).
// 계산은 전부 서버가 한다: C1 calendar_core/terms·empty → /api/status 의 term 칸. 화면은 그 말을 그대로 쓴다.
// 학기 id = '2026-1' · '2026-S'(여름 계절) · '2026-2' · '2026-W'(겨울 계절, 2027년 1월도 2026-W). F1 학사일정만 정규 학기 둘로 묶는다.

/** 학기 선택 한 줄 — 모아 둔 것이 있는 학기 + 지금 학기. 서버가 최근 학기부터 준다 */
export interface TermOption {
  id: string;
  label: string; // '2026학년도 겨울 계절학기'
  name: string; // '겨울 계절학기'
  current: boolean;
  start: string | null;
  end: string | null;
  count: number; // 그 학기 화면에 보이는 건수 (지금 학기는 이어지는 지난 학기 것까지)
}

/** 캘린더 '학기' 보기 한 칸 — 그 학기의 달들 (2학기 9~12월 · 겨울 계절학기 12~2월, C1-R04). 학기가 갈리는 12월은 두 칸에 다 있다 */
export interface TermSpan {
  id: string;
  label: string;
  from: string; // 첫 달 'YYYY-MM'
  to: string; // 마지막 달 'YYYY-MM'
  since: string; // 이날부터 이 칸으로 연다 'YYYY-MM-DD'
}

/** 그날('YYYY-MM-DD')이 들어 있는 칸 — 목록은 오래된 학기부터 */
export const spanOf = (spans: TermSpan[], day: string): TermSpan | null => spans.filter((s) => s.since <= day).pop() ?? spans[0] ?? null;

/** 이번 학기 과목이 하나도 없는 까닭 — 과목에 딸린 화면이 모두 같은 말을 쓴다 */
export interface TermReason {
  code: "not_connected" | "leave" | "completed" | "pending" | "seasonal_none" | "before_open" | "no_courses";
  title: string;
  short: string; // 기능 타일 한 줄
  text: string;
  action: "login" | "sync" | "profile" | null; // 화면이 붙일 단추
}

interface TermSide {
  id: string;
  label: string;
  name: string;
  start: string | null;
  end: string | null;
}

/** 오늘의 학기 — 종강 다음 날부터 계절학기, 계절학기가 끝나면 (개강 전이어도) 다음 정규 학기 */
export interface TermInfo extends TermSide {
  available: true;
  kind: "regular" | "seasonal";
  phase: "in" | "before"; // before = 아직 시작하지 않았다
  vacation: boolean; // 정규 학기 수업 중이 아니다
  today: string;
  prev: TermSide | null;
  next: TermSide | null;
  source: "academic" | "estimate"; // estimate = 학사일정에 없어 해마다 비슷한 날짜로 짐작했다
  text: string; // 화면에 그대로 쓰는 한두 문장
  courses: number; // 이번 학기 과목 수
  semesters: TermOption[]; // 과목이 있는 학기 (count = 과목 수)
  spans: TermSpan[]; // 캘린더 '학기' 보기가 한 화면에 놓을 달
  eclass: { semester: string | null; label: string; courses: number; checkedAt: string | null; semesterLabel?: string } | null; // 마지막으로 본 e클래스 목록
  watching: string | null; // 과목은 있는데 아직 올라온 것이 없을 때 덧붙이는 문장
  reason: TermReason | null;
}

/** /api/status 의 term 칸 */
export type TermStatus = TermInfo | { available: false; error?: string };

/** 항목에 붙어 오는 학기 (과제 · 공지 · 시험). carry = 지난 학기 것이지만 놓치면 안 돼 지금 화면에도 보인다 */
export interface TermMark {
  semester?: string;
  semesterName?: string;
  carry?: boolean;
}

/** 지금 학기 화면에 보이는가 — 그 학기 것 + 이어지는 지난 학기 것. 학기를 모르면(옛 서버) 숨기지 않는다 */
export const inThisTerm = (p: TermMark, id: string | null | undefined) => !id || !p.semester || p.semester === id || !!p.carry;

/** 지금 학기보다 앞선 학기 중 모아 둔 것이 있는 가장 가까운 학기 — 빈 화면의 '2학기 과제 보기' */
export function previousTerm(options: TermOption[] | undefined): TermOption | null {
  const list = options ?? [];
  const i = list.findIndex((o) => o.current);
  return list.slice(i + 1).find((o) => o.count > 0) ?? null;
}

/** 단추에 쓰는 짧은 이름 — 같은 학년도면 '2학기', 다른 해면 '2025학년도 2학기' */
export const termButton = (o: TermOption, current: string | null | undefined) => (current && o.id.slice(0, 4) === current.slice(0, 4) ? o.name : o.label);

const NAMES: Record<string, string> = { "1": "1학기", S: "여름 계절학기", "2": "2학기", W: "겨울 계절학기" };

/** '2026-W' → '2026학년도 겨울 계절학기' — 서버가 이름 없이 id 만 줄 때 쓴다(목록에 없는 학기를 주소로 바로 연 때 · 장학·대외활동 이력) */
export function termLabel(id: string): string {
  const [year, code] = id.split("-");
  return NAMES[code] ? `${year}학년도 ${NAMES[code]}` : id;
}

/** 받침에 맞는 조사 — josa('과제', '이', '가') → '과제가' */
export function josa(word: string, withFinal: string, without: string): string {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  return word + (code >= 0 && code <= 11171 && code % 28 !== 0 ? withFinal : without);
}
