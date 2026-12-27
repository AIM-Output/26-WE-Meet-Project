"use client";

import Link from "next/link";
import { useState } from "react";
import { useAppData } from "@/components/app/AppData";
import { CheckIcon } from "@/components/ui/icons";
import { setupLeft, setupSteps, type SetupStep } from "@/lib/guide/setup";
import TopicLink from "./TopicLink";
import type { Automation } from "./useAutomation";

/** '처음이라면 이 순서로' — 체크는 사용자가 하지 않는다. 앱의 지금 상태를 보고 끝난 것을 표시한다 */
export default function SetupSteps({ eclass, academic, read }: Automation) {
  const { status, profile, error } = useAppData();
  const [again, setAgain] = useState(false);
  const steps = setupSteps({ profile, status, eclassTask: eclass?.task ?? null, academicTask: academic });
  const left = setupLeft(steps);

  if (left === null && !error && !(read && status && profile)) return <div className="skeleton h-14 rounded-xl" aria-busy="true" aria-label="어디까지 했는지 보는 중" />;
  const waiting = steps.find((s) => !s.done && s.wait);
  if (left === 0 && !again)
    return (
      <p className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[14px] text-muted">
        <span className="inline-flex items-center gap-2 font-semibold text-ok-text">
          <CheckIcon className="size-4" aria-hidden />
          {waiting ? "지금 할 수 있는 설정은 모두 마쳤습니다" : "처음 설정을 모두 마쳤습니다"}
        </span>
        {waiting && `${waiting.label}는 ${waiting.wait}`}
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAgain(true)}>
          다시 보기
        </button>
      </p>
    );

  // 지금 할 차례 하나만 채운 단추로 — 나머지는 테두리만
  const next = steps.find((s) => s.done === false && !s.wait && !s.optional)?.key;
  return (
    <ol className="card divide-y divide-border px-4 md:px-5">
      {steps.map((s, i) => (
        <li key={s.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3.5">
          <StepMark step={s} n={i + 1} />
          <div className="min-w-[200px] flex-1">
            <p className={`text-[15px] font-semibold ${s.done ? "text-muted" : ""}`}>
              {s.label}
              {s.optional && <span className="font-medium text-faint"> (선택)</span>}
              {s.done && <span className="sr-only"> — 마쳤습니다</span>}
            </p>
            <p className="text-[13px] text-muted">{!s.done && s.wait ? s.wait : s.why}</p>
          </div>
          <div className="ml-7 flex items-center gap-1 sm:ml-0">
            <TopicLink topic="start" at={s.at} className="btn btn-ghost btn-sm" aria-label={`${s.label} — 하는 법`}>
              하는 법
            </TopicLink>
            {!s.done && !s.wait && (
              <Link href={s.open.href} prefetch={false} className={`btn btn-sm min-w-[76px] ${s.key === next ? "btn-primary" : ""}`}>
                {s.open.label}
              </Link>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}

function StepMark({ step, n }: { step: SetupStep; n: number }) {
  return (
    <span
      className={`num grid size-6 flex-none place-items-center rounded-full text-[13px] font-bold ${step.done ? "bg-ok-soft text-ok-text" : "border border-border-strong text-muted"}`}
      aria-hidden
    >
      {step.done ? <CheckIcon className="size-3.5" /> : n}
    </span>
  );
}
