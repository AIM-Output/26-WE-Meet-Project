"use client";

import type { ReactNode } from "react";
import { ArrowsClockwiseIcon, CircleNotchIcon, InfoIcon, WarningIcon, WarningOctagonIcon } from "@/components/ui/icons";

// 상태 부품 — 배너 · 동기화 상태 띠 · 빈 화면 · 스켈레톤 · 패널 에러.
// 원칙: 실패를 숨기지 않는다(③), 모르는 것은 모른다고 쓴다(⑤) — Frontend-Screens 5절.

type BannerTone = "info" | "warn" | "danger" | "neutral" | "primary";

const BANNER: Record<BannerTone, { cls: string; icon: ReactNode }> = {
  info: { cls: "bg-info-soft text-info-text border-info-line", icon: <InfoIcon aria-hidden /> },
  warn: { cls: "bg-warn-soft text-warn-text border-warn-line", icon: <WarningIcon aria-hidden /> },
  danger: { cls: "bg-danger-soft text-danger-text border-danger-line", icon: <WarningOctagonIcon aria-hidden /> },
  neutral: { cls: "bg-surface-2 text-muted border-border", icon: <InfoIcon aria-hidden /> },
  primary: { cls: "bg-primary-soft text-primary border-primary-soft-2", icon: <InfoIcon aria-hidden /> },
};

export function Banner({
  tone = "info",
  icon,
  children,
  action,
  className = "",
}: {
  tone?: BannerTone;
  icon?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const b = BANNER[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : undefined}
      className={`flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border px-4 py-3 text-[14px] font-medium ${b.cls} ${className}`}
    >
      <span className="flex min-w-0 flex-1 items-start gap-2.5 [&>svg]:mt-0.5 [&>svg]:size-4 [&>svg]:flex-none">
        {icon ?? b.icon}
        <span className="min-w-0">{children}</span>
      </span>
      {action && <span className="flex flex-none items-center gap-2">{action}</span>}
    </div>
  );
}

export type SyncTone = "ok" | "running" | "retry" | "login" | "partial" | "quiet" | "failed";

/** 동기화 상태 띠 — 정상(숨김) / 진행 중 / 로그인·일부 확인(노랑) / 실패(빨강) */
export function SyncBanner({ state, children, action }: { state: SyncTone; children: ReactNode; action?: ReactNode }) {
  if (state === "ok") return null;
  if (state === "running" || state === "retry")
    return (
      <Banner tone="neutral" icon={<CircleNotchIcon className="animate-spin" aria-hidden />} action={action}>
        {children}
      </Banner>
    );
  return (
    <Banner tone={state === "failed" ? "danger" : "warn"} action={action}>
      {children}
    </Banner>
  );
}

/** 다른 게시판은 되는데 잇달아 못 읽는 게시판 — '새 공지 없음'과 가른다 (장학 · 대외활동 목록 위) */
export function BrokenBoards({ boards, onShow }: { boards: { name: string }[] | undefined; onShow: () => void }) {
  if (!boards?.length) return null;
  const rest = boards.length - 2;
  return (
    <Banner
      tone="warn"
      action={
        <button type="button" className="btn btn-sm" onClick={onShow}>
          원천 보기
        </button>
      }
    >
      읽지 못하고 있는 게시판이 있습니다: {boards.slice(0, 2).map((b) => b.name).join(", ")}
      {rest > 0 ? ` 외 ${rest}곳` : ""}. 새 공지가 올라와도 여기에 나오지 않으니 그 게시판에서 직접 확인하세요.
    </Banner>
  );
}

/** `as="h1"` 은 화면 전체가 빈 화면일 때(없는 주소) — 그 화면의 제목이 된다 */
export function EmptyState({
  icon,
  title,
  children,
  action,
  compact,
  as: Title = "p",
}: {
  icon?: ReactNode;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
  as?: "p" | "h1";
}) {
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-xl border border-dashed border-border-strong text-center ${
        compact ? "gap-2 px-4 py-6" : "gap-3 px-6 py-12"
      }`}
    >
      {icon && <span className={`text-faint ${compact ? "[&>svg]:size-7" : "[&>svg]:size-10"}`}>{icon}</span>}
      <Title className={`font-semibold text-text ${compact ? "text-[14px]" : "text-[15px]"}`}>{title}</Title>
      {children && <p className="max-w-md text-[13px] text-muted">{children}</p>}
      {action && <div className="mt-1 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

/** 패널 하나만 실패 — 다른 패널은 정상 동작(19절 6번) */
export function ErrorPanel({ message = "불러오지 못했습니다", onRetry }: { message?: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-danger-line bg-danger-soft px-6 py-8 text-center">
      <WarningOctagonIcon className="size-5 text-danger-text" aria-hidden />
      <p className="text-[14px] font-semibold text-danger-text">{message}</p>
      {onRetry && (
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          <ArrowsClockwiseIcon aria-hidden />
          다시 시도
        </button>
      )}
    </div>
  );
}

export function SkeletonList({ rows = 6 }: { rows?: number }) {
  return (
    <div className="space-y-2" role="status" aria-label="불러오는 중">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-3 rounded-xl border border-border bg-surface px-4 py-3">
          <div className="skeleton size-8 rounded-full" />
          <div className="min-w-0 flex-1 space-y-2">
            <div className="skeleton h-3.5" style={{ width: `${60 - (i % 3) * 12}%` }} />
            <div className="skeleton h-3 w-1/3" />
          </div>
          <div className="skeleton h-6 w-12 rounded-full" />
        </div>
      ))}
    </div>
  );
}

export function SkeletonCards({ count = 3, className = "" }: { count?: number; className?: string }) {
  return (
    <div className={`grid gap-3 ${className}`} role="status" aria-label="불러오는 중">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="card space-y-3 p-4">
          <div className="skeleton h-4 w-2/5" />
          <div className="skeleton h-3 w-4/5" />
          <div className="skeleton h-3 w-3/5" />
        </div>
      ))}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-[13px] text-muted">
      <span className="spin spin-dark" aria-hidden />
      {label}
    </span>
  );
}
