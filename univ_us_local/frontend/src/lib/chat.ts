// F9 자연어 대화 (Frontend-Route 14절) — 백엔드 F9_Chat_agent/chat/api.py 와 짝이다.
// 메시지는 서버가 만들어 저장하고 그대로 내려준다. `at` 은 'YYYY-MM-DDTHH:MM' 로컬.
// 쓰기(등록·수정·삭제)는 preview 메시지(카드)로만 오고, 확인(confirm)해야 서버가 실행한다.
//
// 답하는 곳(엔진)은 둘이다 (2026-12-26 — 요구사항 F9 D6):
//   local    이 PC 안의 내장 모델 — 기본. 질문도 내 정보도 밖으로 나가지 않는다.
//   external 외부 AI — 사용자가 동의하고 자기 API 키를 넣었을 때만. 메시지마다 어느 엔진으로 보낼지 화면이 적어 보낸다.

import type { CategoryKey } from "./types";

export type ChatEngine = "local" | "external";

/** 눌러서 바로 물어보는 문장 — 대시보드 대화 카드와 빈 대화 화면 */
export const CHAT_EXAMPLES = ["이번 주 마감 뭐 남았어?", "내일 오후 3시 스터디 2시간", "학사일정 열어줘"];

export type ChatMsg =
  | {
      id: string;
      role: "user";
      text: string;
      at: string;
      /** "external" 이면 외부 AI 로 보낸 질문이다 (없으면 이 PC 안에서) */
      engine?: ChatEngine;
    }
  | {
      id: string;
      role: "assistant";
      text: string;
      at: string;
      /** 목록 카드 — when 은 서버가 만든 표시 문자열 (예 "오늘 23:59" · "11/6(금) 18:00") */
      list?: { title: string; when: string; sub: string; href?: string }[];
      /** 근거 화면 링크 (내부 경로만) */
      link?: { label: string; href: string };
      /** "external" 이면 외부 AI 가 쓴 답이다 — model 은 그때 쓴 모델 이름 */
      engine?: ChatEngine;
      model?: string;
      /** 외부 AI 의 답이 근거로 삼은 화면들 (내부 경로만) */
      links?: { label: string; href: string }[];
    }
  | {
      /** == PendingAction id */
      id: string;
      role: "preview";
      at: string;
      kind: "create" | "update" | "delete";
      /** start/end: 종일 "YYYY-MM-DD"(end exclusive), 아니면 "YYYY-MM-DDTHH:MM" */
      title: string;
      start: string;
      end: string;
      allDay: boolean;
      category: "personal" | "study" | "team" | "etc";
      categoryLabel: string;
      /** update/delete 대상(숫자 id) */
      targetId?: string;
      /** update: 바꾸기 전 값 */
      before?: { title: string; start: string; end: string; allDay: boolean; category: string };
      /** "겹치는 일정 1건 — 팀 회의 20:00~21:00" */
      conflict?: string;
      /** "지난 날짜입니다" 등 (확인하면 그대로 등록) */
      warning?: string;
      state: "pending" | "confirmed" | "canceled" | "expired";
      expiresAt: string;
    }
  /** 실행 기록: "e클래스 수집을 시작했습니다", 오류 안내 */
  | {
      id: string;
      role: "system";
      text: string;
      at: string;
      /** 화면에서만 붙인다 — 답을 받지 못했을 때 그 자리에 남기는 줄(서버에 저장되지 않아 새로 열면 사라진다) */
      failed?: boolean;
    };

export type ChatPreview = Extract<ChatMsg, { role: "preview" }>;
export type ChatListItem = NonNullable<Extract<ChatMsg, { role: "assistant" }>["list"]>[number];

/** 내장 모델(이 PC 에서 도는 llama-server) 상태 — GET /api/chat/model · /api/chat/status 의 local 칸 */
export interface ChatLocalModel {
  /** off: 바깥 서버를 쓰거나 꺼 둠 · unsupported: 이 PC 에서 못 씀 · absent: 아직 안 받음 · ready: 받아 둠 · starting·running: 서버가 뜨는 중·떠 있음 */
  state: "off" | "unsupported" | "absent" | "downloading" | "ready" | "starting" | "running";
  model?: { name?: string | null; bytes?: number | null };
  /** 내려받는 중 — what: server(실행 파일) · model(모델 파일) · verify(받은 파일 확인). 단위는 바이트 */
  progress?: { what: "server" | "model" | "verify" | null; done: number; total: number };
  /** unsupported 인 이유 */
  message?: string;
  /** 마지막 실패 (내려받기 · 서버 시작) */
  error?: string;
}

/** 외부 AI 연결 요약 — /api/chat/status 의 external 칸 */
export interface ChatExternalSummary {
  /** 외부 AI 사용에 동의했는가 */
  consented: boolean;
  /** 주소 · 모델 · 키가 다 저장돼 있는가 */
  configured: boolean;
  /** 지금 외부 AI 로 보낼 수 있는가 (동의 + 연결) */
  ready: boolean;
  model: string;
  /** 제공자 이름 (예 "OpenAI") — 직접 입력이면 그 이름표 */
  provider: string;
  /** 주소가 내 PC(localhost)다 — 밖으로 나가지 않는다 */
  local: boolean;
}

/** GET /api/chat/status · /api/status 의 chat 칸 */
export interface ChatStatus {
  available: boolean;
  /** '이 PC 안에서' 엔진으로 지금 대화를 보낼 수 있는가 — 내장 모델이면 모델 파일까지 받아 둔 상태 */
  llmConfigured: boolean;
  error?: string;
  model?: string;
  /** 내장 모델을 쓰는 설정일 때만 온다 */
  local?: ChatLocalModel;
  /** 고른 엔진 — external 은 지금 쓸 수 있을 때만 온다 (없으면 local) */
  engine?: ChatEngine;
  external?: ChatExternalSummary;
}

/** 지금 고른 엔진 */
export const engineOf = (s?: ChatStatus | null): ChatEngine => (s?.engine === "external" && s.external?.ready ? "external" : "local");

/** 그 엔진으로 지금 보낼 수 있는가 — 입력창을 잠글지 정한다 */
export const canSend = (s: ChatStatus | null | undefined, engine: ChatEngine): boolean =>
  !!s && (engine === "external" ? !!s.external?.ready : s.available && s.llmConfigured);

/** GET /api/chat/external — 외부 AI 연결 보기. API 키는 오지 않는다(있는지와 끝 4글자만) */
export interface ChatExternal {
  providers: { key: string; label: string; baseUrl: string }[];
  provider: string;
  baseUrl: string;
  model: string;
  configured: boolean;
  hasKey: boolean;
  /** "…1a2b" — 키가 짧으면 빈 문자열 */
  keyHint: string;
  local: boolean;
  consented: boolean;
  consentedAt: string | null;
  /** 이 OS 에 키를 맡길 금고가 있는가 (Windows · 맥) */
  vault: boolean;
  engine: ChatEngine;
}

/** POST /api/chat/external/test — 저장된 연결 시험. tools: 이 모델이 도구 호출을 하는가 */
export interface ChatProbe {
  ok: boolean;
  tools: boolean;
  error: string | null;
}

/** POST /api/chat — messages 는 이번 턴에 새로 생긴 것(사용자 메시지 echo 포함, 모두 저장됨) */
export interface ChatTurn {
  /** warn 이 오면 null */
  reply: string | null;
  messages: ChatMsg[];
  /** 외부 AI 로 보내기 전 확인 — 학번 · 비밀번호처럼 보이는 글이 있다. 이때는 아무것도 저장 · 전송되지 않았다 */
  warn?: { kinds: string[]; text: string };
}

/** POST /api/chat/actions/{id}/confirm — 카드에서 고친 값 (create/update 만) */
export interface PreviewEdits {
  title?: string;
  start?: string;
  end?: string;
  allDay?: boolean;
  category?: CategoryKey;
}
