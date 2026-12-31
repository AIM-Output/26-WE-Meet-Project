// 사용 설명서의 차례 — 묶음과 순서가 그대로 화면의 순서다. 기능 네 묶음은 대시보드 기능 판(features.ts)과 같다.

import { DATA, LOGIN, NOTIFICATIONS, PHONE, PLACEMENT, SEMESTER, TROUBLE } from "./topics/app";
import { CALENDAR, DASHBOARD, START } from "./topics/basics";
import { OPPORTUNITIES, SCHOLARSHIPS } from "./topics/chances";
import { ASSIGNMENTS, ATTENDANCE, COURSES, EXAMS } from "./topics/classes";
import { BRIEFING, CHAT, TEAM } from "./topics/helpers";
import { ACADEMIC, GRADUATION } from "./topics/school";
import type { Topic, TopicKey } from "./types";

export type { DayGroup, DayRow } from "./day";
export type { Howto, OpenLink, Sign, SignLook, Topic, TopicKey } from "./types";

export const GUIDE_GROUPS: { label: string; topics: Topic[] }[] = [
  { label: "시작하기", topics: [START, DASHBOARD, CALENDAR] },
  { label: "수업", topics: [ASSIGNMENTS, ATTENDANCE, EXAMS, COURSES] },
  { label: "학교", topics: [ACADEMIC, GRADUATION] },
  { label: "기회", topics: [SCHOLARSHIPS, OPPORTUNITIES] },
  { label: "도우미", topics: [BRIEFING, CHAT, TEAM] },
  { label: "앱 전체", topics: [PLACEMENT, LOGIN, NOTIFICATIONS, PHONE, SEMESTER, DATA, TROUBLE] },
];

export const TOPICS: Topic[] = GUIDE_GROUPS.flatMap((g) => g.topics);

export const topicOf = (key: string | null | undefined): Topic | null => TOPICS.find((t) => t.key === key) ?? null;

/** 설명서 안의 한 곳을 가리키는 주소. at 은 사용법의 id 또는 'signs'(표시 읽는 법) */
export function guideHref(topic?: TopicKey | null, at?: string | null): string {
  if (!topic) return "/guide";
  return `/guide?topic=${topic}${at ? `&at=${at}` : ""}`;
}

/** 지금 화면을 설명하는 주제 — 헤더의 물음표가 쓴다. 정적으로 내보낸 앱에서는 주소 끝에 / 가 붙어 온다 */
export function topicForPath(pathname: string): Topic | null {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  return TOPICS.find((t) => t.paths?.includes(path)) ?? null;
}
