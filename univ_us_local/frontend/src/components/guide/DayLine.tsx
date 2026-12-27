"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { dayPlan, type DayRow } from "@/lib/guide/day";
import type { Automation } from "./useAutomation";

// 앱이 알아서 하는 하루 — 0~24시 위에 점 하나가 '그 시각에 한 번'. 색으로 종류를 나누지 않는다(이름이 바로 옆에 있다).
// 폰에서는 이름과 시각이 윗줄, 눈금이 아랫줄로 접힌다.
const ROW = "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 md:grid-cols-[244px_minmax(0,1fr)_84px]";
const TRACK = "relative order-last col-span-2 mx-3 md:order-none md:col-span-1 md:mx-0";
const HOURS = [0, 6, 12, 18, 24];
const at = (minutes: number) => ({ left: `${(minutes / 1440) * 100}%` });

/** 지금이 몇 분째인지. 미리 그려 둔 화면에서는 모르므로 null 에서 시작한다 */
function useNow(): number | null {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const read = () => {
      const d = new Date();
      setNow(d.getHours() * 60 + d.getMinutes());
    };
    const first = window.setTimeout(read, 0);
    const every = window.setInterval(read, 60_000);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(every);
    };
  }, []);
  return now;
}

export default function DayLine({ automation: { eclass, academic, briefing } }: { automation: Automation }) {
  const now = useNow();
  const groups = dayPlan({
    eclass: eclass && { hours: eclass.intervalHours, slots: eclass.slots, on: !eclass.task.available || eclass.task.registered },
    academic: academic && { at: academic.at, on: !academic.available || academic.registered },
    briefing: briefing && { time: briefing.time, on: briefing.enabled },
  });
  return (
    <div>
      <div className={`${ROW} h-5 text-[12px] font-semibold text-accent-text`} aria-hidden>
        <span className={`${TRACK} h-5 md:col-start-2`}>
          {now !== null && (
            <span className="absolute -translate-x-1/2" style={at(now)}>
              지금
            </span>
          )}
        </span>
      </div>
      {groups.map((g) => (
        <section key={g.title}>
          <div className={ROW}>
            <h3 className="col-span-2 pt-2 pb-1 text-[14px] font-bold md:col-span-1">
              {g.title} <span className="font-medium text-muted">{g.note}</span>
            </h3>
            <Track now={now} className="hidden h-full md:block" />
          </div>
          <ul>
            {g.rows.map((r) => (
              <Row key={r.key} row={r} now={now} />
            ))}
          </ul>
        </section>
      ))}
      <div className={`${ROW} text-[12px] text-faint`} aria-hidden>
        <span className={`${TRACK} num h-6 md:col-start-2`}>
          {HOURS.map((h) => (
            <span key={h} className="absolute top-1 -translate-x-1/2 whitespace-nowrap" style={at(h * 60)}>
              {h}시
            </span>
          ))}
        </span>
      </div>
    </div>
  );
}

/** 여섯 시간마다 눈금, 그리고 지금 */
function Track({ now, className, children }: { now: number | null; className: string; children?: ReactNode }) {
  return (
    <span className={`${TRACK} ${className}`} aria-hidden>
      {HOURS.map((h) => (
        <span key={h} className="absolute inset-y-0 w-px bg-border" style={at(h * 60)} />
      ))}
      {now !== null && <span className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-accent" style={at(now)} />}
      {children}
    </span>
  );
}

function Row({ row, now }: { row: DayRow; now: number | null }) {
  return (
    <li className={`${ROW} py-1 md:py-0`}>
      <span className={`flex items-center gap-2.5 text-[14px] ${row.off ? "text-faint" : ""}`}>
        <CategoryIcon of={row.mark} quiet={!!row.off} className="size-5" />
        {row.label}
      </span>
      <Track now={now} className="h-9">
        <span className="absolute inset-x-0 top-1/2 h-px bg-border" />
        {row.times.map((t) => (
          <span
            key={t}
            title={`${Math.floor(t / 60)}시${t % 60 ? ` ${t % 60}분` : ""}`}
            className={`absolute top-1/2 size-2.5 -translate-1/2 rounded-full ring-2 ring-bg ${row.off ? "border-[1.5px] border-faint bg-bg" : "bg-primary"}`}
            style={at(t)}
          />
        ))}
      </Track>
      <span className="text-right text-[13px] md:text-left">
        {row.off ? (
          <Link href={row.off} prefetch={false} className="font-semibold text-primary underline decoration-primary-line underline-offset-4 hover:decoration-primary">
            꺼짐 · 켜기
          </Link>
        ) : (
          <span className="num text-muted">{row.text}</span>
        )}
      </span>
    </li>
  );
}
