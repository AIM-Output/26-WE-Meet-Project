"use client";

import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { CaretLeftIcon, CaretRightIcon } from "@/components/ui/icons";
import { Banner } from "@/components/ui/Feedback";
import { Modal } from "@/components/ui/Modal";
import { TeamConsent } from "@/components/team/TeamFacts";
import { api } from "@/lib/api";
import {
  CODE_LENGTH,
  LENGTHS,
  STEP,
  addDays,
  addMonths,
  cleanCode,
  clock,
  clockOptions,
  datesLabel,
  dayLabel,
  lengthLabel,
  monthGrid,
  monthLabel,
  nextWeekdays,
  roomProblem,
  spacedCode,
  type RoomView,
  type TeamCard,
  type TeamView,
} from "@/lib/team";

// 팀플에 들어가는 두 창 — 방 만들기(?new=1) · 초대 코드로 들어가기(?join=1). 창(Modal)을 여닫는 것은 TeamPage 가 한다.
// 처음이면 값을 다 적은 뒤에 '서버에 올라가는 것'을 읽고 동의하는 장을 한 번 거친다 — 동의 전에는 서버에 아무것도 보내지 않는다.

export const say = (e: unknown) => (e instanceof Error ? e.message : String(e));

const NAME_MAX = 20;
const DEPT_MAX = 30;
const SID_MAX = 12;
const ROOM_NAME_MAX = 40;

/** 이름표 세 칸 — 이름만 꼭 적는다 */
export function CardFields({ value, onChange }: { value: TeamCard; onChange: (card: TeamCard) => void }) {
  const id = useId();
  const set = (key: keyof TeamCard, text: string) => onChange({ ...value, [key]: text });
  return (
    <div>
      <div className="grid gap-3 sm:grid-cols-[1.1fr_1.2fr_0.8fr]">
        <div>
          <label className="label" htmlFor={`${id}-name`}>
            이름
          </label>
          <input id={`${id}-name`} className="field" value={value.name} maxLength={NAME_MAX} onChange={(e) => set("name", e.target.value)} placeholder="방에서 불릴 이름" autoComplete="off" required />
        </div>
        <div>
          <label className="label" htmlFor={`${id}-dept`}>
            학과 <span className="font-normal text-faint">선택</span>
          </label>
          <input id={`${id}-dept`} className="field" value={value.dept} maxLength={DEPT_MAX} onChange={(e) => set("dept", e.target.value)} autoComplete="off" />
        </div>
        <div>
          <label className="label" htmlFor={`${id}-sid`}>
            학번 <span className="font-normal text-faint">선택</span>
          </label>
          <input id={`${id}-sid`} className="field" value={value.sid} maxLength={SID_MAX} onChange={(e) => set("sid", e.target.value)} placeholder="22학번" autoComplete="off" />
        </div>
      </div>
      <p className="hint">방의 사람들에게 보이는 이름표입니다. 학과와 학번은 비워도 되고, 같은 이름이 있을 때 알아보는 데 씁니다.</p>
    </div>
  );
}

/** 후보 날짜 고르기 — 두 달을 나란히 놓고 하나씩 누른다 */
function DatePicker({ today, last, max, value, onChange }: { today: string; last: string; max: number; value: string[]; onChange: (dates: string[]) => void }) {
  const [month, setMonth] = useState(today.slice(0, 7));
  const full = value.length >= max;
  const toggle = (day: string) => onChange(value.includes(day) ? value.filter((d) => d !== day) : [...value, day].sort());
  const week = Array.from({ length: 7 }, (_, i) => addDays(today, i));
  return (
    <div>
      <div className="rounded-xl border border-border p-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" className="btn btn-ghost btn-icon btn-sm" disabled={month <= today.slice(0, 7)} onClick={() => setMonth(addMonths(month, -1))} aria-label="이전 달">
            <CaretLeftIcon aria-hidden />
          </button>
          <button type="button" className="btn btn-ghost btn-icon btn-sm" disabled={addMonths(month, 1) >= last.slice(0, 7)} onClick={() => setMonth(addMonths(month, 1))} aria-label="다음 달">
            <CaretRightIcon aria-hidden />
          </button>
          <span className="ml-auto flex flex-wrap items-center gap-1.5">
            {value.length > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange([])}>
                고른 날 지우기
              </button>
            )}
            <button type="button" className="btn btn-sm" onClick={() => onChange(nextWeekdays(today, 5))}>
              평일 5일
            </button>
            <button type="button" className="btn btn-sm" onClick={() => onChange(week)}>
              앞으로 7일
            </button>
          </span>
        </div>
        <div className="mt-1 grid gap-x-6 gap-y-4 sm:grid-cols-2">
          {[month, addMonths(month, 1)].map((m) => (
            <div key={m} role="group" aria-label={`${monthLabel(m)} 후보 날짜`}>
              <p className="num text-center text-[14px] font-bold">{monthLabel(m)}</p>
              <div className="mt-1 grid grid-cols-7 gap-x-1 gap-y-0.5 text-center">
                {"일월화수목금토".split("").map((w) => (
                  <span key={w} className="py-0.5 text-[12px] font-semibold text-faint" aria-hidden>
                    {w}
                  </span>
                ))}
                {monthGrid(m).map((day, i) => {
                  if (!day) return <span key={`blank-${i}`} />;
                  const on = value.includes(day);
                  const off = day < today || day > last || (full && !on);
                  return (
                    <button
                      key={day}
                      type="button"
                      disabled={off}
                      aria-pressed={on}
                      aria-label={dayLabel(day)}
                      onClick={() => toggle(day)}
                      className={`num h-8 rounded-md border text-[14px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-35 ${
                        on ? "border-primary bg-primary text-on-primary" : `${day === today ? "border-border-strong" : "border-transparent"} enabled:hover:bg-surface-3`
                      }`}
                    >
                      {Number(day.slice(8))}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>
      <p className="hint" aria-live="polite">
        {value.length ? `고른 날 ${value.length}일 · ${datesLabel(value)}` : `만날 수 있는 날을 ${max}일까지 고릅니다`}
        {full ? ` · ${max}일을 다 골랐습니다` : ""} · 후보 날짜와 아래 시간대는 만든 뒤에 고칠 수 없습니다
      </p>
    </div>
  );
}

/** 값 적기 → (처음이면) 읽고 동의하기. 두 창이 같은 차례로 간다 */
function EnterForm({
  consented,
  problem,
  action,
  agreeAction,
  send,
  onClose,
  children,
}: {
  consented: boolean;
  /** 지금 값으로는 보낼 수 없는 까닭 */
  problem: string | null;
  action: string;
  agreeAction: string;
  send: (agree: boolean) => Promise<void>;
  onClose: () => void;
  children: ReactNode;
}) {
  const [step, setStep] = useState<"form" | "consent">("form");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);
  const form = useRef<HTMLFormElement>(null);

  /** 장을 바꾼다. 새 장은 맨 위부터 읽게 한다 — 낮은 창에서는 앞 장을 내려 읽던 자리가 남아 안내의 첫머리가 가려진다 */
  const turn = (next: "form" | "consent") => {
    setStep(next);
    requestAnimationFrame(() => form.current?.scrollIntoView({ block: "start" }));
  };
  const go = async (agree: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await send(agree);
    } catch (e) {
      setError(say(e));
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (problem || busy) return;
    if (step === "form" && !consented) turn("consent");
    else void go(step === "consent");
  };

  return (
    <form ref={form} onSubmit={submit} className="space-y-4" noValidate>
      {step === "form" ? children : <TeamConsent />}
      {step === "form" && touched && problem && (
        <p className="text-[13px] font-semibold text-danger-text" role="alert">
          {problem}
        </p>
      )}
      {error && <Banner tone="danger">{error}</Banner>}
      {/* 방 만들기는 길다 — 창이 낮아 아래가 가려져도 버튼은 늘 보이게 붙여 둔다.
          창 본문의 아래 여백(pb-5)까지 덮어야 그 틈으로 내용이 비치지 않는다: -bottom-5 · -mb-5 · pb-5 는 그 여백과 같은 값이다 */}
      <div className="sticky -bottom-5 z-10 -mb-5 flex flex-wrap items-center justify-end gap-2 border-t border-border bg-surface pt-3 pb-5">
        {step === "consent" ? (
          <button type="button" className="btn mr-auto" onClick={() => turn("form")} disabled={busy}>
            뒤로
          </button>
        ) : (
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            취소
          </button>
        )}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy && <span className="spin" aria-hidden />}
          {step === "consent" ? agreeAction : consented ? action : "다음"}
        </button>
      </div>
    </form>
  );
}

export function NewRoomModal({ open, team, onClose, onDone }: { open: boolean; team: TeamView; onClose: () => void; onDone: (view: RoomView) => void }) {
  return (
    <Modal open={open} onClose={onClose} title="방 만들기" size="lg">
      {open && <NewRoom team={team} onClose={onClose} onDone={onDone} />}
    </Modal>
  );
}

function NewRoom({ team, onClose, onDone }: { team: TeamView; onClose: () => void; onDone: (view: RoomView) => void }) {
  const id = useId();
  const today = team.now.date;
  const [name, setName] = useState("");
  const [dates, setDates] = useState<string[]>([]);
  const [from, setFrom] = useState(9 * 60);
  const [to, setTo] = useState(22 * 60);
  const [length, setLength] = useState(60);
  const [card, setCard] = useState<TeamCard>(team.card);
  const room = { name, dates, from, to, length };
  const problem = roomProblem(room, team.limits) ?? (card.name.trim() ? null : "내 이름을 적어 주세요");
  const full = team.rooms.length >= team.limits.rooms;

  if (full) {
    return (
      <div className="space-y-4">
        <Banner tone="warn">방은 {team.limits.rooms}개까지 들어갈 수 있습니다. 끝난 방에서 먼저 나가 주세요.</Banner>
        <div className="flex justify-end">
          <button type="button" className="btn" onClick={onClose}>
            닫기
          </button>
        </div>
      </div>
    );
  }
  return (
    <EnterForm
      consented={team.consented}
      problem={problem}
      action="방 만들기"
      agreeAction="동의하고 방 만들기"
      onClose={onClose}
      send={async (agree) => onDone(await api.createTeamRoom({ ...room, name: name.trim(), me: card, agree }))}
    >
      <div>
        <label className="label" htmlFor={`${id}-name`}>
          방 이름
        </label>
        <input id={`${id}-name`} data-autofocus className="field" value={name} maxLength={ROOM_NAME_MAX} onChange={(e) => setName(e.target.value)} placeholder="캡스톤 3조 중간 발표 준비" autoComplete="off" />
      </div>
      <div>
        <p className="label">후보 날짜</p>
        <DatePicker today={today} last={addDays(today, team.limits.aheadDays)} max={team.limits.dates} value={dates} onChange={setDates} />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label className="label" htmlFor={`${id}-from`}>
            하루 중 이때부터
          </label>
          <select id={`${id}-from`} className="field num" value={from} onChange={(e) => setFrom(Number(e.target.value))}>
            {clockOptions(0, 24 * 60 - STEP).map((m) => (
              <option key={m} value={m}>
                {clock(m)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor={`${id}-to`}>
            이때까지
          </label>
          <select id={`${id}-to`} className="field num" value={to} onChange={(e) => setTo(Number(e.target.value))}>
            {clockOptions(STEP, 24 * 60).map((m) => (
              <option key={m} value={m}>
                {clock(m)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor={`${id}-length`}>
            만날 길이
          </label>
          <select id={`${id}-length`} className="field" value={length} onChange={(e) => setLength(Number(e.target.value))}>
            {LENGTHS.map((m) => (
              <option key={m} value={m}>
                {lengthLabel(m)}
              </option>
            ))}
          </select>
        </div>
      </div>
      <CardFields value={card} onChange={setCard} />
    </EnterForm>
  );
}

export function JoinRoomModal({ open, team, onClose, onDone }: { open: boolean; team: TeamView; onClose: () => void; onDone: (view: RoomView) => void }) {
  return (
    <Modal open={open} onClose={onClose} title="초대 코드로 들어가기">
      {open && <JoinRoom team={team} onClose={onClose} onDone={onDone} />}
    </Modal>
  );
}

function JoinRoom({ team, onClose, onDone }: { team: TeamView; onClose: () => void; onDone: (view: RoomView) => void }) {
  const id = useId();
  const [code, setCode] = useState("");
  const [card, setCard] = useState<TeamCard>(team.card);
  const problem = code.length !== CODE_LENGTH ? `초대 코드 ${CODE_LENGTH}자리를 넣어 주세요` : card.name.trim() ? null : "내 이름을 적어 주세요";
  return (
    <EnterForm
      consented={team.consented}
      problem={problem}
      action="들어가기"
      agreeAction="동의하고 들어가기"
      onClose={onClose}
      send={async (agree) => onDone(await api.joinTeamRoom({ code, me: card, agree }))}
    >
      <div>
        <label className="label" htmlFor={`${id}-code`}>
          초대 코드
        </label>
        <input
          id={`${id}-code`}
          data-autofocus
          className="field num h-12 text-center text-[22px] font-bold tracking-[0.18em] uppercase"
          value={spacedCode(code)}
          onChange={(e) => setCode(cleanCode(e.target.value))}
          placeholder="ABCD-2345"
          inputMode="text"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          aria-describedby={`${id}-code-hint`}
        />
        <p id={`${id}-code-hint`} className="hint">
          방장에게 받은 {CODE_LENGTH}자리입니다. 줄표나 빈칸이 있어도, 소문자로 넣어도 됩니다.
        </p>
      </div>
      <CardFields value={card} onChange={setCard} />
    </EnterForm>
  );
}
