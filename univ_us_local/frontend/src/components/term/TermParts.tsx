"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowsClockwiseIcon, ClockCounterClockwiseIcon } from "@/components/ui/icons";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { useAppData } from "@/components/app/AppData";
import { LoginButton } from "@/components/assignments/EclassSyncBanner";
import { Chip } from "@/components/ui/Chip";
import { Banner, EmptyState, SkeletonList } from "@/components/ui/Feedback";
import { josa, previousTerm, termButton, termLabel, type TermMark, type TermOption, type TermReason } from "@/lib/term";
import { useTerm, useTermParam } from "@/lib/useTerm";

// 과목에 딸린 화면(과제 · 공지 · 강의자료 · 시험 · 출결)이 같이 쓰는 학기 부품 (전역 결정 G8).
//   고르기 = 모아 둔 것이 있는 학기만 · 기본은 지금 학기 · 비었으면 '없음' 대신 왜 없는지와 할 수 있는 일을 말한다.
// 학기·이유·문장은 전부 서버가 정한다(/api/status 의 term) — 화면마다 다른 말을 하지 않게 여기서 지어내지 않는다.

/** 학기 고르기. 고를 것이 하나뿐이면 이름만 보여 준다 */
export function TermSelect({ options, value, onChange }: { options: TermOption[] | undefined; value: string | null; onChange: (id: string) => void }) {
  const rows = options ?? [];
  const id = value ?? rows.find((o) => o.current)?.id;
  if (!rows.length || !id) return null;
  if (rows.length === 1 && rows[0].id === id) return <span className="text-[13px] font-semibold text-muted">{rows[0].label}</span>;
  return (
    <>
      <label className="sr-only" htmlFor="semester">
        학기
      </label>
      <select id="semester" className="field field-sm w-auto max-w-full" value={id} onChange={(e) => onChange(e.target.value)}>
        {!rows.some((o) => o.id === id) && <option value={id}>{termLabel(id)}</option>}
        {rows.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
            {o.current ? " (이번 학기)" : ""}
          </option>
        ))}
      </select>
    </>
  );
}

/** 수집 원천마다 '무엇을 언제 것까지 모으나' 한 줄 (/settings/sources) — 숫자는 각 기능 config 의 상수와 같다 */
export function RangeNote({ children }: { children: ReactNode }) {
  return (
    <p className="text-[13px] text-muted">
      <b className="font-semibold text-text">모으는 범위</b> — {children}
    </p>
  );
}

/** 지난 학기를 보고 있다는 띠 — 지금 것으로 착각하지 않게. children 은 그 화면에서만 다른 점 */
export function PastTermBanner({ semester, onBack, children }: { semester: string; onBack: () => void; children?: ReactNode }) {
  return (
    <Banner
      tone="info"
      icon={<ClockCounterClockwiseIcon aria-hidden />}
      action={
        <button type="button" className="btn btn-sm" onClick={onBack}>
          이번 학기로
        </button>
      }
    >
      {termLabel(semester)} 기록을 보고 있습니다
      {children}
    </Banner>
  );
}

/** 지금 학기 화면에 함께 보이는 다른 학기 것 — 학기 이름을 달아 준다 (그 학기를 골라 보고 있으면 달지 않는다) */
export function CarryChip({ p }: { p: TermMark }) {
  const [semester] = useTermParam();
  if (semester || !p.carry || !p.semesterName) return null;
  return (
    <Chip square className="flex-none" title={`${p.semesterName} 과목 — 놓치지 않게 이번 학기 화면에도 함께 보여 줍니다`}>
      {p.semesterName}
    </Chip>
  );
}

/** 이유에 맞는 단추 하나 — 로그인 · 지금 수집 · 프로필. 할 수 있는 일이 없으면(계절학기를 안 듣는다) 그리지 않는다 */
export function ReasonAction({ reason, className = "btn btn-sm" }: { reason: TermReason | null | undefined; className?: string }) {
  const { startSync, syncing } = useAppData();
  const action = reason ? reason.action : "sync";
  if (action === "login") return <LoginButton className={className} />;
  if (action === "profile")
    return (
      <Link href="/settings/profile" className={className}>
        <CategoryIcon of="setting.profile" look="line" />
        프로필 고치기
      </Link>
    );
  if (action === "sync")
    return (
      <button type="button" className={className} disabled={syncing} onClick={() => void startSync()}>
        <ArrowsClockwiseIcon className={syncing ? "animate-spin" : ""} aria-hidden />
        {syncing ? "수집 중…" : "지금 수집"}
      </button>
    );
  return null;
}

/** 이번 학기 과목은 없는데 지난 학기에서 이어지는 것이 보일 때 — 목록이 있어도 왜 이것뿐인지 말한다 */
export function CarryNote({ count }: { count: number }) {
  const [semester] = useTermParam();
  const reason = useTerm()?.reason;
  if (semester || !reason || !count) return null;
  return (
    <Banner tone="neutral" action={reason.action && <ReasonAction reason={reason} />}>
      {reason.title}
      <span className="font-normal"> — 아래는 지난 학기에서 이어지는 것입니다</span>
    </Banner>
  );
}

/** 학기 화면이 비었을 때 — 왜 비었는지 · 할 수 있는 일 · 모아 둔 지난 학기로 가는 길.
 *  noun 은 그 화면이 모으는 것('과제' · '강의자료'), extra 는 그 화면에만 있는 단추 */
export function TermEmpty({
  icon,
  noun,
  options,
  semester,
  onTerm,
  extra,
}: {
  icon: ReactNode;
  noun: string;
  options: TermOption[] | undefined;
  semester: string | null;
  onTerm: (id: string | null) => void;
  extra?: ReactNode;
}) {
  const { loading, syncing } = useAppData();
  const term = useTerm();
  if (loading) return <SkeletonList rows={3} />; // 이유를 아직 모른다 — 잠깐이라도 틀린 말을 하지 않는다
  if (semester)
    return (
      <EmptyState
        icon={icon}
        title={`${termLabel(semester)}에 모아 둔 ${josa(noun, "이", "가")} 없습니다`}
        action={
          <>
            <button type="button" className="btn btn-sm" onClick={() => onTerm(null)}>
              이번 학기 보기
            </button>
            {extra}
          </>
        }
      />
    );

  const reason = term?.reason;
  const before = previousTerm(options);
  const past = before && (
    <button type="button" className="btn btn-sm" onClick={() => onTerm(before.id)}>
      {termButton(before, term?.id)} {noun} 보기
    </button>
  );
  if (syncing)
    return (
      <EmptyState icon={icon} title="e클래스에서 모으는 중입니다" action={past}>
        끝나면 저절로 나타납니다.
      </EmptyState>
    );
  return (
    <EmptyState
      icon={icon}
      title={reason ? reason.title : `아직 올라온 ${josa(noun, "이", "가")} 없습니다`}
      action={
        <>
          <ReasonAction reason={reason} className={reason ? "btn btn-primary btn-sm" : "btn btn-sm"} />
          {past}
          {extra}
        </>
      }
    >
      {reason?.text ?? term?.watching ?? "e클래스 동기화를 하면 여기에 모입니다."}
    </EmptyState>
  );
}
