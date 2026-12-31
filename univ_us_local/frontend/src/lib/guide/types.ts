// 사용 설명서(/guide)의 글이 갖추는 모양. 글은 topics/*.ts 에, 그리는 부품은 components/guide/* 에 있다.
//
// 이 폴더는 화면 부품을 부르지 않는 순수 데이터다(타입만 빌려 온다) — tests/guide.test.mjs 가 그대로 읽어
// 글에 적은 버튼 이름이 실제 화면에 있는지, 링크가 살아 있는지 본다. 화면에서 이름을 바꾸면 여기도 같이 고친다.
//
// 글 표기 (text.ts 가 푼다)
//   [[버튼 이름]]   화면에 있는 버튼·탭·스위치 이름. 글자가 화면과 똑같아야 한다
//   **강조**        꼭 봐야 하는 말
//   `N`             키보드 키 · 파일 경로
//   [글](/경로)     앱 안의 다른 화면이나 설명서의 다른 곳

import type { MarkPath } from "@/components/ui/CategoryIcon";
import type { Tone } from "@/components/ui/Chip";
import type { Level } from "../attendance";
import type { FeatureKey } from "../features";

export type TopicKey =
  | FeatureKey
  | "start"
  | "dashboard"
  | "calendar"
  | "placement"
  | "login"
  | "notifications"
  | "phone"
  | "semester"
  | "data"
  | "trouble";

export interface OpenLink {
  label: string;
  href: string;
}

/** 하고 싶은 일 하나 → 하는 법 */
export interface Howto {
  /** 주소의 at 값 — 한 번 정하면 바꾸지 않는다(다른 화면이 이 이름으로 잇는다) */
  id: string;
  /** 하고 싶은 일. 문제 해결에서는 화면에 나온 말 */
  ask: string;
  /** 차례가 있을 때만. 네 줄을 넘기지 않는다 */
  steps?: string[];
  /** 차례가 없을 때 */
  text?: string;
  keys?: [string, string][];
  /** 알면 좋은 것 한두 문장 */
  tip?: string;
  open?: OpenLink;
  /** 찾을 때만 보는 말 — 학생이 실제로 칠 법한 낱말. 화면에는 나오지 않는다 */
  search?: string;
}

/** 화면에 나오는 표시 — 실제 부품으로 그린다 */
export type SignLook =
  | { as: "chip"; tone?: Tone; square?: boolean; dashed?: boolean; strike?: boolean }
  | { as: "badge"; tone: Tone; unknown?: boolean }
  | { as: "level"; level: Level }
  | { as: "dot"; dot: "ok" | "warn" | "danger" | "none" };

export interface Sign {
  text: string;
  look: SignLook;
  means: string;
}

export interface Topic {
  key: TopicKey;
  /** 차례·링크에 쓰는 짧은 이름 */
  label: string;
  /** 화면 제목 */
  title: string;
  mark: MarkPath;
  /** 무엇에 쓰는지 한 문장 */
  line: string;
  /** 이 주제가 설명하는 화면들 — 헤더의 물음표가 여기서 찾는다 */
  paths?: string[];
  open?: OpenLink;
  howto: Howto[];
  signs?: Sign[];
  /** 손대지 않아도 되는 것 */
  auto?: string[];
  /** 모르면 헷갈리거나 손해 보는 것 */
  notes?: string[];
  table?: { title: string; head: [string, string]; rows: [string, string][] };
  /** 글과 함께 놓는 그림 */
  figure?: "day";
  search?: string;
}
