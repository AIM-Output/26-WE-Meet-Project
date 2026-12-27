"use client";

import { useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";
import { BrandMark } from "@/components/app/BrandMark";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { BellIcon, CaretDownIcon, CaretRightIcon, GearSixIcon, PlusIcon, QuestionIcon } from "@/components/ui/icons";
import { FEATURE_GROUPS } from "@/lib/features";
import { TOUR, type TourId, type TourStop } from "@/lib/guide/home";
import GuideText from "./GuideText";
import TopicLink from "./TopicLink";

// 줄여 그린 대시보드 + 이름 목록. 어느 쪽을 눌러도 같은 자리가 골라진다.
// 사진을 넣지 않는 까닭: 화면이 바뀌면 낡고, 내 일정이 찍힌다. 토큰과 분류 그림으로 그리면 앱과 함께 바뀐다.
// 그림은 눈으로 보는 사람을 위한 것이라 보조 기술에는 숨기고(aria-hidden), 목록이 같은 내용을 글로 준다.

const SPRING = { type: "spring", bounce: 0, visualDuration: 0.26 } as const;

export default function DashboardMap() {
  const [on, setOn] = useState<TourId | null>("top");
  return (
    // 창이 아니라 본문의 폭으로 가른다 — 왼쪽 차례가 있는 1100px 창은 좁고, 차례가 접힌 960px 창은 넓다
    <div className="@container">
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-x-8 gap-y-6 @min-[800px]:grid-cols-[minmax(0,1fr)_336px]">
        <Drawing on={on} pick={setOn} />
        <ol>
          {TOUR.map((s, i) => (
            <Stop key={s.id} stop={s} n={i + 1} open={s.id === on} toggle={() => setOn(s.id === on ? null : s.id)} />
          ))}
        </ol>
      </div>
    </div>
  );
}

function Stop({ stop: s, n, open, toggle }: { stop: TourStop; n: number; open: boolean; toggle: () => void }) {
  return (
    <li className="border-t border-border first:border-t-0">
      <button type="button" className="group flex w-full items-center gap-3 py-2.5 text-left" aria-expanded={open} aria-controls={`tour-${s.id}`} onClick={toggle}>
        <Pin n={n} on={open} />
        <span className={`flex-1 text-[15px] font-semibold transition-colors ${open ? "text-primary" : "group-hover:text-primary"}`}>{s.title}</span>
        <CaretDownIcon className={`size-4 text-faint transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      <div id={`tour-${s.id}`}>
        <AnimatePresence initial={false}>
          {open && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0, transition: { duration: 0.12 } }}
              transition={SPRING}
              className="overflow-hidden"
            >
              <div className="pb-4 pl-8 text-[14px] text-muted">
                <p>
                  <GuideText>{s.text}</GuideText>
                </p>
                {s.more && (
                  <TopicLink topic={s.more.topic} at={s.more.at} className="mt-1.5 inline-flex items-center gap-1 text-[13px] font-semibold text-primary hover:underline">
                    {s.more.label}
                    <CaretRightIcon className="size-3.5" aria-hidden />
                  </TopicLink>
                )}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </li>
  );
}

/** 지도와 목록을 잇는 번호 */
function Pin({ n, on }: { n: number; on: boolean }) {
  return (
    <span
      className={`num grid size-5 flex-none place-items-center rounded-full border text-[11px] leading-none font-bold transition-colors ${
        on ? "border-primary bg-primary text-on-primary" : "border-primary-line bg-surface text-primary"
      }`}
      aria-hidden
    >
      {n}
    </span>
  );
}

/* ------------------------------------------------------------------ 그림 — 실제 대시보드(Dashboard.tsx)의 자리를 그대로 줄였다 */

const Bar = ({ w, strong }: { w: string; strong?: boolean }) => (
  <span className={`block rounded-full ${strong ? "h-1.5 bg-border-strong" : "h-1 bg-border"}`} style={{ width: w }} />
);
const SHEET = "rounded-lg border border-border bg-surface";

function Drawing({ on, pick }: { on: TourId | null; pick: (id: TourId) => void }) {
  const region = (id: TourId, className: string, children: ReactNode) => (
    <Region id={id} on={on === id} pick={pick} className={className}>
      {children}
    </Region>
  );
  return (
    <div className="flex flex-col gap-3.5 rounded-2xl border border-border bg-surface-2 p-4 select-none sm:p-5" aria-hidden="true">
      {region(
        "top",
        "",
        <span className="flex h-8 items-center gap-1.5 rounded-xl border border-border bg-surface px-2.5 text-muted">
          <BrandMark size={16} className="flex-none" />
          <span className="flex-1 text-[11px] font-bold text-text">유니버스</span>
          <span className="size-1.5 rounded-full bg-ok" />
          <Bar w="34px" strong />
          <BellIcon className="ml-1 size-3.5" />
          <QuestionIcon className="size-3.5" />
          <span className="flex h-4 items-center gap-1 rounded bg-primary px-1.5 text-on-primary">
            <PlusIcon className="size-2.5" />
            <span className="block h-1 w-5 rounded-full bg-on-primary/70" />
          </span>
          <GearSixIcon className="size-3.5" />
        </span>,
      )}
      {region(
        "today",
        "",
        <span className="flex items-end justify-between gap-4">
          <span className="min-w-0 flex-1 space-y-1.5">
            <span className="block h-3.5 w-32 max-w-full rounded bg-text/75" />
            <Bar w="min(180px, 100%)" strong />
          </span>
          <span className="flex divide-x divide-border rounded-lg border border-border bg-sand-soft">
            {[14, 10, 12].map((w, i) => (
              <span key={i} className="space-y-1 px-3 py-1.5">
                <Bar w="26px" strong />
                <span className="block h-2.5 rounded-sm bg-text/70" style={{ width: w }} />
              </span>
            ))}
          </span>
        </span>,
      )}
      {region(
        "briefing",
        "",
        <span className={`flex items-center gap-2.5 px-3 py-2 ${SHEET}`}>
          <CategoryIcon of="feature.briefing" className="size-5" />
          <span className="flex-1 space-y-1.5">
            <Bar w="38%" strong />
            <Bar w="72%" />
          </span>
          <CaretDownIcon className="size-3 text-faint" />
        </span>,
      )}
      <div className="grid grid-cols-[23%_minmax(0,1fr)_23%] gap-3.5">
        {region(
          "actions",
          "",
          <span className={`flex h-full flex-col gap-2 p-2 ${SHEET}`}>
            <span className="grid grid-cols-2 gap-1.5">
              <span className="h-4 rounded border border-border" />
              <span className="h-4 rounded border border-border" />
            </span>
            {(["feature.assignments", "feature.academic", "day.fill"] as const).map((m) => (
              <span key={m} className="flex items-center gap-1.5 rounded border border-border px-1.5 py-1">
                <CategoryIcon of={m} className="size-[18px]" />
                <span className="flex-1 space-y-1">
                  <Bar w="80%" strong />
                  <Bar w="55%" />
                </span>
              </span>
            ))}
            <span className="mt-auto flex items-center gap-1.5 rounded border border-border px-1.5 py-1">
              <CategoryIcon of="feature.chat" className="size-[18px]" />
              <Bar w="60%" />
            </span>
          </span>,
        )}
        {region("calendar", "", <CalendarDrawing />)}
        <div className="flex flex-col gap-3.5">
          {region(
            "next",
            "",
            <span className={`block space-y-2 p-2 ${SHEET}`}>
              <Bar w="46%" strong />
              {["88%", "72%", "80%"].map((w) => (
                <span key={w} className="flex items-center gap-1.5">
                  <span className="size-1.5 flex-none rounded-full bg-accent" />
                  <Bar w={w} />
                </span>
              ))}
            </span>,
          )}
          {region(
            "todo",
            "flex-1",
            <span className={`block h-full space-y-2 p-2 ${SHEET}`}>
              <Bar w="34%" strong />
              {["84%", "64%", "76%", "58%"].map((w, i) => (
                <span key={w} className="flex items-center gap-1.5">
                  <span className={`size-2 flex-none rounded-[2px] ${i === 3 ? "bg-primary" : "border border-border-strong"}`} />
                  <Bar w={w} />
                </span>
              ))}
            </span>,
          )}
        </div>
      </div>
      {region(
        "tiles",
        "",
        <span className={`flex justify-between px-3 py-2 ${SHEET}`}>
          {FEATURE_GROUPS.flatMap((g, i) => [
            ...(i ? [<span key={g.label} className="w-px self-stretch bg-border" />] : []),
            ...g.items.map((f) => <CategoryIcon key={f.key} of={`feature.${f.key}`} className="size-6" />),
          ])}
        </span>,
      )}
    </div>
  );
}

function Region({ id, on, pick, className, children }: { id: TourId; on: boolean; pick: (id: TourId) => void; className: string; children: ReactNode }) {
  return (
    <button type="button" tabIndex={-1} onClick={() => pick(id)} className={`group relative block w-full text-left ${className}`}>
      {children}
      {/* 고른 자리의 테두리가 앞 자리에서 옮겨 간다 — 어디서 어디로 갔는지 보이게 */}
      {on ? (
        <motion.span layoutId="guide-tour" transition={SPRING} className="pointer-events-none absolute -inset-1 border-2 border-primary" style={{ borderRadius: 13 }} />
      ) : (
        <span className="pointer-events-none absolute -inset-1 rounded-[13px] border-2 border-transparent transition-colors group-hover:border-primary-soft-2" />
      )}
      <span className="absolute -top-2.5 -left-2.5">
        <Pin n={TOUR.findIndex((s) => s.id === id) + 1} on={on} />
      </span>
    </button>
  );
}

// 달력에 얹힌 칩 — [칸, 색]. 색은 실제 캘린더의 과제 · 시험 · 내 일정 · 공부
const CHIPS: Record<number, string> = { 2: "bg-info-soft", 5: "bg-primary-soft-2", 9: "bg-info-soft", 11: "bg-danger-soft", 16: "bg-study-soft", 17: "bg-primary-soft-2", 22: "bg-info-soft", 26: "bg-danger-soft" };

function CalendarDrawing() {
  return (
    <span className="block h-full rounded-xl border border-border bg-sand-soft p-1">
      <span className="flex h-full flex-col gap-2 rounded-lg border border-border bg-surface p-2">
        <span className="flex items-center gap-2">
          <span className="block h-1.5 w-5 rounded-full bg-primary" />
          <Bar w="20px" strong />
          <Bar w="20px" strong />
          <Bar w="20px" strong />
          <span className="ml-auto block h-2.5 w-14 rounded bg-surface-3" />
        </span>
        <span className="grid flex-1 grid-cols-7 gap-px overflow-hidden rounded border border-border bg-border">
          {Array.from({ length: 28 }, (_, i) => (
            <span key={i} className="flex min-h-7 flex-col gap-1 bg-surface p-1">
              <span className={`block size-1 rounded-full ${i === 11 ? "bg-primary ring-2 ring-primary-soft-2" : "bg-border-strong"}`} />
              {CHIPS[i] && <span className={`block h-1.5 rounded-sm ${CHIPS[i]}`} />}
            </span>
          ))}
        </span>
      </span>
    </span>
  );
}
