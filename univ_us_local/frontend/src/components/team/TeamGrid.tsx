"use client";

import { useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import { STEP, addDays, cellCount, clock, dayLabel, dayShort, isPast, paintRect, weekday, type Cell, type Clock, type Member, type Room, type Slots } from "@/lib/team";

// 팀플 방의 시간 칸 — 날짜가 세로 줄, 30분이 한 칸.
//   paint  내 시간 칠하기: 누르고 끌면 네모로 칠하거나 지운다(처음 누른 칸이 비어 있었으면 칠하고, 칠해져 있었으면 지운다).
//          날짜를 누르면 그날 전체. 키보드는 화살표로 옮기고 Space · Enter 로 한 칸씩.
//   heat   모두의 시간: 되는 사람이 많을수록 진하다. 가리키면 누가 되는지 위쪽 줄에 나오고(부모가 그린다), 누르면 그 시각을 고른다.
// 지난 칸은 빗금이고 칠할 수 없다. 방의 날짜와 분은 한국 시각이다 — now 도 같은 시각으로 받는다.

const ROW = 20; // 30분 한 칸의 높이(px)

/** 칸 위에 얹는 표시 — 확정한 시간 · 가리킨 추천 시간 */
export interface GridBlock {
  date: string;
  from: number;
  to: number;
  tone: "confirmed" | "hint";
}

export interface GridPoint {
  date: string;
  minute: number;
}

const HATCH = "repeating-linear-gradient(135deg, transparent 0 4px, color-mix(in oklab, var(--border-strong) 55%, transparent) 4px 5px)";

export function TeamGrid({
  room,
  now,
  mode,
  value,
  onChange,
  heat,
  total,
  only,
  blocks = [],
  onPick,
  onPoint,
}: {
  room: Room;
  now: Clock;
  mode: "paint" | "heat";
  /** 내 되는 시간 */
  value: Slots;
  onChange?: (next: Slots) => void;
  /** 칸마다 되는 사람 수 */
  heat: Record<string, number[]>;
  /** 되는 시간을 낸 사람 수 — 가장 진한 색 */
  total: number;
  /** heat 에서 이 사람의 시간만 */
  only?: Member | null;
  blocks?: GridBlock[];
  onPick?: (point: GridPoint) => void;
  onPoint?: (point: GridPoint | null) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const n = cellCount(room);
  const [drag, setDrag] = useState<{ a: Cell; b: Cell; on: boolean } | null>(null);
  const [focus, setFocus] = useState<Cell>({ d: 0, i: 0 });
  const paint = mode === "paint";
  const shown = drag ? paintRect(room, value, drag.a, drag.b, drag.on, now) : value;
  const minuteOf = (i: number) => room.from + i * STEP;
  const past = (d: number, i: number) => isPast(now, room.dates[d], minuteOf(i));

  const cellAt = (x: number, y: number): Cell | null => {
    const el = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-cell]");
    if (!el || !root.current?.contains(el)) return null;
    return { d: Number(el.dataset.d), i: Number(el.dataset.i) };
  };

  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (!paint || e.button !== 0) return;
    const cell = cellAt(e.clientX, e.clientY);
    if (!cell || past(cell.d, cell.i)) return;
    e.preventDefault(); // 글자 고르기 · 끌어다 놓기를 막는다
    root.current?.setPointerCapture(e.pointerId);
    root.current?.querySelector<HTMLElement>(`[data-d="${cell.d}"][data-i="${cell.i}"]`)?.focus({ preventScroll: true });
    setFocus(cell);
    setDrag({ a: cell, b: cell, on: value[room.dates[cell.d]][cell.i] !== "1" });
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag) return;
    const cell = cellAt(e.clientX, e.clientY);
    if (cell && (cell.d !== drag.b.d || cell.i !== drag.b.i)) setDrag({ ...drag, b: cell });
  };
  const up = () => {
    if (!drag) return;
    onChange?.(paintRect(room, value, drag.a, drag.b, drag.on, now));
    setDrag(null);
  };

  const toggle = (cell: Cell) => {
    if (!paint || past(cell.d, cell.i)) return;
    onChange?.(paintRect(room, value, cell, cell, value[room.dates[cell.d]][cell.i] !== "1", now));
  };
  /** 그날 전체 — 칠할 수 있는 칸이 모두 칠해져 있으면 지우고, 아니면 다 칠한다 */
  const toggleDay = (d: number) => {
    const open = Array.from({ length: n }, (_, i) => i).filter((i) => !past(d, i));
    if (!open.length) return;
    const full = open.every((i) => value[room.dates[d]][i] === "1");
    onChange?.(paintRect(room, value, { d, i: 0 }, { d, i: n - 1 }, !full, now));
  };

  const key = (e: KeyboardEvent<HTMLButtonElement>, cell: Cell) => {
    const step: Record<string, [number, number]> = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] };
    const by = step[e.key];
    if (!by) return;
    e.preventDefault();
    const next = { d: Math.min(room.dates.length - 1, Math.max(0, cell.d + by[0])), i: Math.min(n - 1, Math.max(0, cell.i + by[1])) };
    setFocus(next);
    root.current?.querySelector<HTMLElement>(`[data-d="${next.d}"][data-i="${next.i}"]`)?.focus();
  };

  const hours = Array.from({ length: n + 1 }, (_, i) => minuteOf(i)).filter((m) => m % 60 === 0);
  const gaps = room.dates.filter((day, d) => d > 0 && addDays(room.dates[d - 1], 1) !== day).length;
  const fill = (d: number, i: number): CSSProperties => {
    const day = room.dates[d];
    if (paint) return shown[day][i] === "1" ? { background: "var(--primary)" } : {};
    if (only) return only.slots?.[day]?.[i] === "1" ? { background: "var(--primary)" } : {};
    const count = heat[day]?.[i] ?? 0;
    return count && total ? { background: `color-mix(in oklab, var(--primary) ${Math.round(16 + 84 * Math.min(1, count / total))}%, var(--surface))` } : {};
  };

  return (
    // 날짜가 많아 칸이 46px 아래로 줄어야 할 때만 옆으로 민다. 아래 여백은 마지막 시각 글자의 자리
    <div className="thin-scroll overflow-x-auto overflow-y-hidden pb-3">
      <div
        ref={root}
        className={`grid w-full justify-start gap-x-[3px] ${paint ? "touch-none select-none" : ""}`}
        style={{ gridTemplateColumns: `44px repeat(${room.dates.length}, minmax(46px, 160px))`, minWidth: 44 + room.dates.length * 49 + gaps * 8 }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={() => setDrag(null)}
        onPointerLeave={() => onPoint?.(null)}
      >
        {/* 시각 — 옆으로 밀어도 제자리에 남는다 */}
        <div className="sticky left-0 z-[2] bg-surface" aria-hidden>
          <div className="relative mt-[46px]" style={{ height: n * ROW }}>
            {hours.map((m) => (
              <span key={m} className="num absolute right-1.5 -translate-y-1/2 text-[11px] text-faint" style={{ top: ((m - room.from) / STEP) * ROW }}>
                {clock(m)}
              </span>
            ))}
          </div>
        </div>

        {room.dates.map((day, d) => {
          const apart = d > 0 && addDays(room.dates[d - 1], 1) !== day; // 이어지지 않는 날 사이는 띄운다
          const gone = day < now.date;
          const today = day === now.date;
          const head = (
            <>
              <span className={`block text-[13px] font-bold ${today ? "text-primary" : gone ? "text-faint" : "text-text"}`}>{today ? "오늘" : weekday(day)}</span>
              <span className={`num block text-[12px] ${gone ? "text-faint" : "text-muted"}`}>{dayShort(day)}</span>
            </>
          );
          return (
            <div key={day} className={apart ? "ml-2" : ""}>
              {paint && !gone ? (
                <button
                  type="button"
                  className="mb-1 block h-[42px] w-full rounded-md text-center leading-tight transition-colors hover:bg-surface-3"
                  onClick={() => toggleDay(d)}
                  aria-label={`${dayLabel(day)} 하루 전체 칠하기`}
                  title="하루 전체"
                >
                  {head}
                </button>
              ) : (
                <div className="mb-1 flex h-[42px] flex-col justify-center text-center leading-tight">{head}</div>
              )}
              <div className="relative overflow-hidden rounded-md border border-border-strong bg-surface">
                {Array.from({ length: n }, (_, i) => {
                  const dead = past(d, i);
                  const on = paint ? shown[day][i] === "1" : false;
                  const count = heat[day]?.[i] ?? 0;
                  const minute = minuteOf(i);
                  return (
                    <button
                      key={i}
                      type="button"
                      data-cell
                      data-d={d}
                      data-i={i}
                      tabIndex={focus.d === d && focus.i === i ? 0 : -1}
                      aria-pressed={paint ? on : undefined}
                      aria-disabled={paint && dead ? true : undefined}
                      aria-label={`${dayLabel(day)} ${clock(minute)} — ${paint ? (dead ? "지난 시간" : on ? "되는 시간" : "안 되는 시간") : `${count}명`}`}
                      className={`block w-full outline-none focus-visible:shadow-[inset_0_0_0_2px_var(--surface),inset_0_0_0_4px_var(--text)] ${
                        i ? (minute % 60 === 0 ? "border-t border-border-strong" : "border-t border-dashed border-border") : ""
                      } ${paint ? (dead ? "cursor-not-allowed" : "cursor-pointer") : onPick ? "cursor-pointer" : "cursor-default"}`}
                      style={{ height: ROW, ...fill(d, i), ...(dead ? { backgroundImage: HATCH } : {}) }}
                      onClick={(e) => {
                        if (paint) {
                          if (e.detail === 0) toggle({ d, i }); // 키보드로 누른 것만 — 마우스는 위에서 끌기로 다룬다
                        } else onPick?.({ date: day, minute });
                      }}
                      onKeyDown={(e) => key(e, { d, i })}
                      onFocus={() => {
                        setFocus({ d, i });
                        if (!paint) onPoint?.({ date: day, minute });
                      }}
                      onPointerEnter={paint ? undefined : () => onPoint?.({ date: day, minute })}
                    />
                  );
                })}
                {blocks
                  .filter((b) => b.date === day && b.to > room.from && b.from < room.to)
                  .map((b) => {
                    const top = (Math.max(b.from, room.from) - room.from) / STEP;
                    const bottom = (Math.min(b.to, room.to) - room.from) / STEP;
                    return (
                      <div
                        key={`${b.tone}-${b.from}`}
                        className={`pointer-events-none absolute inset-x-0 rounded-[5px] ${b.tone === "confirmed" ? "border-accent" : "border-text"} border-2 shadow-[inset_0_0_0_1px_var(--surface)]`}
                        style={{ top: top * ROW, height: (bottom - top) * ROW }}
                      >
                        {b.tone === "confirmed" && (
                          <span className="absolute top-0 left-0 rounded-br-[5px] bg-accent px-1 text-[10px] leading-[15px] font-bold text-on-accent">확정</span>
                        )}
                      </div>
                    );
                  })}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** 색 읽는 법 — 몇 명이 되는지 */
export function HeatLegend({ total }: { total: number }) {
  const steps = total <= 4 ? Array.from({ length: total + 1 }, (_, i) => i) : [0, Math.round(total / 4), Math.round(total / 2), Math.round((total * 3) / 4), total];
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-muted">
      <span className="num">0명</span>
      <span className="flex overflow-hidden rounded-[5px] border border-border-strong" aria-hidden>
        {steps.map((count) => (
          <span
            key={count}
            className="block h-3.5 w-5"
            style={{ background: count ? `color-mix(in oklab, var(--primary) ${Math.round(16 + 84 * (count / total))}%, var(--surface))` : "var(--surface)" }}
          />
        ))}
      </span>
      <span className="num">{total}명</span>
    </span>
  );
}
