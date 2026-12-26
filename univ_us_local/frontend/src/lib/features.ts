// 라우트 목록 — Frontend-Route 2-1. 새 라우트를 더하면 여기(=대시보드 기능 판)만 늘린다. 헤더는 고치지 않는다(3절).
// 그림은 여기 적지 않는다 — ui/CategoryIcon 의 `feature.<key>` · `setting.<key>`. 화면 제목·알림도 같은 그림을 쓴다.

export type FeatureKey =
  | "assignments"
  | "attendance"
  | "exams"
  | "courses"
  | "academic"
  | "graduation"
  | "scholarships"
  | "opportunities"
  | "briefing"
  | "chat";

export interface Feature {
  key: FeatureKey;
  label: string;
  href: string;
  fid: string;
}

/** 기능 판의 네 묶음 — 묶음 순서·묶음 안 순서가 그대로 판의 순서다 (2026-12-27) */
export const FEATURE_GROUPS: { label: string; items: Feature[] }[] = [
  {
    label: "수업",
    items: [
      { key: "assignments", label: "E클래스", href: "/assignments", fid: "F6·F7" }, // 과제·동영상 + 공지·자료 (/eclass/posts)
      { key: "attendance", label: "출결", href: "/attendance", fid: "F3" },
      { key: "exams", label: "시험·발표", href: "/exams", fid: "F5" },
      { key: "courses", label: "강의자료", href: "/courses", fid: "F4" },
    ],
  },
  {
    label: "학교",
    items: [
      { key: "academic", label: "학사일정", href: "/academic", fid: "F1" },
      { key: "graduation", label: "졸업요건", href: "/graduation", fid: "F2" },
    ],
  },
  {
    // 2026-10-09 '기회'(F11~13 한 화면)를 나눴다 — 장학(F11)은 /scholarships, 대외활동·사업단(F12·F13)은 /opportunities.
    // 팀플(F16, /team) 자리에 대외활동을 둔다(10칸 배치 유지). /team 화면은 남아 있고 판에서만 빠졌다.
    label: "기회",
    items: [
      { key: "scholarships", label: "장학", href: "/scholarships", fid: "F11" },
      { key: "opportunities", label: "대외활동", href: "/opportunities", fid: "F12·F13" },
    ],
  },
  {
    label: "도우미",
    items: [
      { key: "briefing", label: "브리핑", href: "/briefing", fid: "C4" }, // 공통 기능 (계획서의 F10 아침 브리핑)
      { key: "chat", label: "대화", href: "/chat", fid: "F9" },
    ],
  },
];

const ALL = FEATURE_GROUPS.flatMap((g) => g.items);
/** 기능 열쇠 → 화면 이름 ('이 값은 졸업요건에 씁니다' 같은 자리) */
export const FEATURE_LABEL = Object.fromEntries(ALL.map((f) => [f.key, f.label])) as Record<FeatureKey, string>;

export const SETTINGS = [
  { key: "profile", href: "/settings/profile", label: "내 프로필" },
  { key: "sources", href: "/settings/sources", label: "수집 원천" },
  { key: "requirements", href: "/settings/requirements", label: "졸업요건 기준" },
  { key: "availability", href: "/settings/availability", label: "가용 시간" },
  { key: "notifications", href: "/settings/notifications", label: "알림·브리핑" },
] as const;
