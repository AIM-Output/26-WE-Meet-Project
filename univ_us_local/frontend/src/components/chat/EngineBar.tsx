"use client";

import { useId } from "react";
import { motion } from "motion/react";
import { CloudIcon, DesktopIcon, SlidersHorizontalIcon } from "@/components/ui/icons";
import type { ChatEngine, ChatStatus } from "@/lib/chat";

// 답하는 곳 고르기 — 입력창 바로 위에 늘 떠 있다(Frontend-Route 14-9). 지금 쓰는 글이 어디로 가는지를 보내기 전에 보여 준다.
//   이 PC 안에서  내장 모델 — 기본. 질문도 내 정보도 밖으로 나가지 않는다.
//   외부 AI       사용자가 동의하고 자기 API 키를 넣었을 때만. 준비가 안 됐으면 누를 때 동의·연결 창을 연다(고르는 것은 부모가 정한다).
// 두 칸은 탭이 아니라 '눌린 버튼'이다(aria-pressed) — 외부 AI 는 바로 바뀌지 않고 창이 먼저 뜰 수 있어서다.

const ITEMS: { key: ChatEngine; label: string; icon: typeof DesktopIcon }[] = [
  { key: "local", label: "이 PC 안에서", icon: DesktopIcon },
  { key: "external", label: "외부 AI", icon: CloudIcon },
];

/** 지금 고른 엔진으로 보내면 글이 어디로 가는지 — 한 줄 */
function Where({ status, engine }: { status: ChatStatus | null; engine: ChatEngine }) {
  const ext = status?.external;
  if (engine !== "external" || !ext)
    return (
      <>
        <b className="font-semibold text-text">내장 모델</b>이 답합니다 · 질문과 내 정보는 밖으로 나가지 않습니다
      </>
    );
  const name = [ext.provider, ext.model].filter(Boolean).join(" · ") || "외부 AI";
  if (ext.local)
    return (
      <>
        <b className="font-semibold text-text">{name}</b> · 내 PC 의 모델 서버라 밖으로 나가지 않습니다
      </>
    );
  return (
    <>
      <b className="font-semibold text-accent-text">{name}</b> 로 전송됩니다 · 질문과, 답에 필요한 일정 · 과제 정보
    </>
  );
}

export function EngineBar({
  status,
  engine,
  disabled,
  onPick,
  onSetup,
}: {
  status: ChatStatus | null;
  engine: ChatEngine;
  /** 답을 기다리는 동안 — 보내는 중에 엔진을 바꾸지 못하게 */
  disabled?: boolean;
  onPick: (engine: ChatEngine) => void;
  /** 외부 AI 연결 창 열기 (동의한 뒤에만 버튼이 보인다) */
  onSetup: () => void;
}) {
  const id = useId();
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <div role="group" aria-label="답하는 곳" className="flex flex-none items-center gap-1 rounded-lg bg-surface-3 p-1">
        {ITEMS.map((it) => {
          const on = it.key === engine;
          const Icon = it.icon;
          return (
            <button
              key={it.key}
              type="button"
              aria-pressed={on}
              disabled={disabled}
              onClick={() => onPick(it.key)}
              className={`relative flex h-8 flex-none items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 text-[13px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                on ? (it.key === "external" ? "text-accent-text" : "text-primary") : "text-muted hover:text-text"
              }`}
            >
              {on && (
                <motion.span
                  layoutId={`engine-${id}`}
                  className="absolute inset-0 rounded-md bg-surface"
                  style={{ boxShadow: "var(--shadow-card), var(--inner-hi)" }}
                  transition={{ type: "spring", bounce: 0, visualDuration: 0.22 }}
                  aria-hidden
                />
              )}
              <Icon className="relative size-3.5" aria-hidden />
              <span className="relative">{it.label}</span>
            </button>
          );
        })}
      </div>
      {/* 좁은 화면에서는 안내 글이 한 줄을 통째로 쓴다(막대와 버튼 사이에 끼면 한 글자씩 꺾인다) */}
      <p className="order-last min-w-0 basis-full text-[12px] leading-snug text-muted [overflow-wrap:anywhere] md:order-none md:flex-1" aria-live="polite">
        <Where status={status} engine={engine} />
      </p>
      {status?.external?.consented && (
        <button type="button" className="btn btn-ghost btn-sm ml-auto flex-none md:ml-0" onClick={onSetup} aria-label="외부 AI 연결 설정">
          <SlidersHorizontalIcon aria-hidden />
          <span className="max-md:sr-only">연결 설정</span>
        </button>
      )}
    </div>
  );
}
