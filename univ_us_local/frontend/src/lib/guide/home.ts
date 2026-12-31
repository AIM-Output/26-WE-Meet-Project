// 설명서 첫 화면에만 있는 글 — 대시보드 둘러보기 · 이럴 때 이렇게 · 자주 찾는 것

import type { TopicKey } from "./types";

export type TourId = "top" | "today" | "briefing" | "actions" | "calendar" | "next" | "todo" | "tiles";

export interface TourStop {
  id: TourId;
  title: string;
  text: string;
  more?: { label: string; topic: TopicKey; at?: string };
}

/** 대시보드를 위에서 아래로 읽는 차례 — 번호가 지도(components/guide/DashboardMap)의 번호다 */
export const TOUR: TourStop[] = [
  {
    id: "top",
    title: "위쪽 줄",
    text: "어느 화면에서나 따라다닙니다. 로고는 대시보드로, 종은 알림으로, 톱니바퀴는 설정으로 갑니다. 물음표를 누르면 지금 보는 화면의 사용법이 열립니다.",
    more: { label: "점 색의 뜻", topic: "dashboard", at: "signs" },
  },
  {
    id: "today",
    title: "오늘",
    text: "날짜와 지금 학기, 그리고 오늘 일정·3일 안 마감·과목 수입니다.",
  },
  {
    id: "briefing",
    title: "오늘 브리핑",
    text: "아침마다 그날 볼 것을 한 장으로 모아 둡니다. 다 봤으면 접어 두세요.",
    more: { label: "브리핑 사용법", topic: "briefing" },
  },
  {
    id: "actions",
    title: "등록과 빠른 실행",
    text: "일정과 할 일을 넣고, 학교 자료를 지금 새로 모으고, 빈 시간에 할 일을 나눠 넣습니다. 맨 아래 칸에는 말로 물어볼 수 있습니다.",
    more: { label: "공강 배치 사용법", topic: "placement" },
  },
  {
    id: "calendar",
    title: "캘린더",
    text: "마감, 내 일정, 할 일, 수업이 한데 모입니다. 빈칸을 누르면 일정을 넣고, 칸을 누르면 자세히 봅니다.",
    more: { label: "캘린더 사용법", topic: "calendar" },
  },
  {
    id: "next",
    title: "먼저 할 것",
    text: "지금 시작해야 할 과제 세 건과, 왜 그것부터인지입니다.",
    more: { label: "순서를 매기는 법", topic: "assignments", at: "first" },
  },
  {
    id: "todo",
    title: "할 일",
    text: "직접 적은 할 일은 네모를 눌러 끝냅니다. e클래스 과제는 제출이 확인되면 저절로 완료됩니다.",
    more: { label: "할 일 적고 지우기", topic: "dashboard", at: "todo" },
  },
  {
    id: "tiles",
    title: "기능 판",
    text: "열한 가지 기능의 지금 숫자입니다. 누르면 그 화면으로 갑니다. 주황이나 빨강이면 볼 것이 있다는 뜻입니다.",
  },
];

/** 여러 기능을 이어서 쓰는 때 */
export const MOMENTS: { when: string; text: string }[] = [
  { when: "매일 아침", text: "대시보드에서 [브리핑](/guide?topic=briefing)을 훑고, '먼저 할 것' 세 건부터 합니다." },
  { when: "수업이 끝나면", text: "출결에서 한 번 누릅니다. 번거로우면 [빠진 날만 적도록](/guide?topic=attendance&at=default) 바꿔 두세요." },
  { when: "과제가 쌓이면", text: "[걸리는 시간](/guide?topic=assignments&at=hours)을 적고 [빈 시간에 넣습니다](/guide?topic=placement&at=run). 언제 무엇을 할지가 캘린더에 생깁니다." },
  { when: "시험 2~3주 전", text: "[공부 계획](/guide?topic=exams&at=plan)을 만들어 둡니다. 그다음부터는 공부 캘린더에서 하루치만 보면 됩니다." },
  { when: "장학금을 찾을 때", text: "[모르는 조건을 채우면](/guide?topic=scholarships&at=unknown) 받을 수 있는 것이 또렷해집니다. 신청할 것은 [마감 전에 알려 주게](/guide?topic=scholarships&at=plan) 해 두세요." },
  { when: "공모전을 찾을 때", text: "[관심사](/guide?topic=opportunities&at=interests)를 정해 두면 맞는 공지만 위로 올라옵니다. 마음에 드는 것은 [담아 두세요](/guide?topic=opportunities&at=save)." },
  { when: "학기가 시작되면", text: "학년을 확인하고 [시간표를 새로 가져옵니다](/guide?topic=semester&at=start)." },
  { when: "학기가 끝나면", text: "성적이 나온 뒤 [이수 내역을 다시 가져옵니다](/guide?topic=semester&at=end). 졸업까지 남은 학점이 맞춰집니다." },
];

/** 찾기 칸 아래에 미리 보여 주는 것 — 사용법 제목을 그대로 쓴다 */
export const OFTEN: { topic: TopicKey; at: string }[] = [
  { topic: "attendance", at: "read" },
  { topic: "exams", at: "behind" },
  { topic: "login", at: "creds" },
  { topic: "notifications", at: "feed" },
  { topic: "semester", at: "past" },
];
