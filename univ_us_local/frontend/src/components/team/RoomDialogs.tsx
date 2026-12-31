"use client";

import { useId, useState, type FormEvent, type ReactNode } from "react";
import { Banner } from "@/components/ui/Feedback";
import { Modal } from "@/components/ui/Modal";
import { CardFields, say } from "@/components/team/RoomForms";
import { api } from "@/lib/api";
import {
  LENGTHS,
  answered,
  clock,
  clockOptions,
  dayLabel,
  isPast,
  lengthLabel,
  names,
  spacedCode,
  whenLabel,
  whoCan,
  type Clock,
  type Room,
  type RoomView,
  type TeamCard,
  type TeamView,
} from "@/lib/team";

// 방 안에서 여는 창들 — 만날 시간 확정 · 내 이름표 · 방 설정, 그리고 되묻는 작은 창.

const PLACE_MAX = 60;
const NOTE_MAX = 200;
const ROOM_NAME_MAX = 40;

/** 되돌릴 수 없는 일을 한 번 되묻는다 */
export function AskModal({
  open,
  title,
  action,
  keep = "취소",
  busy,
  onClose,
  onYes,
  children,
}: {
  open: boolean;
  title: string;
  action: string;
  /** 그만두는 쪽 버튼의 글 — 하려는 일이 '취소'일 때는 헷갈리지 않게 바꾼다 */
  keep?: string;
  busy?: boolean;
  onClose: () => void;
  onYes: () => void;
  children: ReactNode;
}) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      size="sm"
      title={title}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {keep}
          </button>
          <button type="button" className="btn btn-danger" disabled={busy} onClick={onYes}>
            {action}
          </button>
        </>
      }
    >
      <p className="text-[14px] text-muted">{children}</p>
    </Modal>
  );
}

/** 만날 길이로 고를 수 있는 값 — 하루의 시간대보다 길 수 없다. 이미 정해 둔 값은 목록에 없어도 넣는다 */
const lengthsFor = (room: Room, ...keep: number[]) => [...new Set([...LENGTHS, ...keep])].filter((m) => m <= room.to - room.from).sort((a, b) => a - b);

export interface TimePick {
  date: string;
  minute: number;
}

export function ConfirmTimeModal({
  open,
  room,
  now,
  pick,
  onClose,
  onDone,
}: {
  open: boolean;
  room: Room;
  now: Clock;
  /** 칸이나 추천 시간에서 고른 때 — 없으면 이미 확정한 때, 그것도 없으면 첫 칸 */
  pick: TimePick | null;
  onClose: () => void;
  onDone: (view: RoomView) => void;
}) {
  return (
    <Modal open={open} onClose={onClose} title={room.confirmed ? "만날 시간 바꾸기" : "만날 시간 확정"}>
      {open && <ConfirmTime room={room} now={now} pick={pick} onClose={onClose} onDone={onDone} />}
    </Modal>
  );
}

function ConfirmTime({ room, now, pick, onClose, onDone }: { room: Room; now: Clock; pick: TimePick | null; onClose: () => void; onDone: (view: RoomView) => void }) {
  const id = useId();
  const was = room.confirmed;
  const firstDay = room.dates.find((day) => day >= now.date) ?? room.dates[0];
  const [date, setDate] = useState(pick?.date ?? was?.date ?? firstDay);
  const [length, setLength] = useState(was && !pick ? was.length : room.length);
  const [start, setStart] = useState(pick?.minute ?? was?.start ?? room.from);
  const [place, setPlace] = useState(was?.place ?? "");
  const [note, setNote] = useState(was?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const lengths = lengthsFor(room, room.length, length);
  const starts = clockOptions(room.from, Math.max(room.from, room.to - length));
  const at = Math.min(Math.max(start, room.from), starts[starts.length - 1]); // 길이를 늘리면 마지막 시작 시각이 당겨진다
  const who = whoCan(room, date, at, length);
  const given = answered(room).length;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDone(await api.confirmTeamTime(room.id, { date, start: at, length, place: place.trim(), note: note.trim() }));
    } catch (err) {
      setError(say(err));
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label className="label" htmlFor={`${id}-date`}>
            날짜
          </label>
          <select id={`${id}-date`} className="field" value={date} onChange={(e) => setDate(e.target.value)}>
            {room.dates.map((day) => (
              <option key={day} value={day}>
                {dayLabel(day)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor={`${id}-start`}>
            시작
          </label>
          <select id={`${id}-start`} className="field num" value={at} onChange={(e) => setStart(Number(e.target.value))}>
            {starts.map((m) => (
              <option key={m} value={m}>
                {clock(m)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor={`${id}-length`}>
            길이
          </label>
          <select id={`${id}-length`} className="field" value={length} onChange={(e) => setLength(Number(e.target.value))}>
            {lengths.map((m) => (
              <option key={m} value={m}>
                {lengthLabel(m)}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="rounded-xl border border-border bg-surface-2 px-4 py-3 text-[14px]" aria-live="polite">
        <p className="num font-bold">{whenLabel(date, at, length)}</p>
        {given === 0 ? (
          <p className="mt-1 text-muted">아직 아무도 되는 시간을 내지 않았습니다.</p>
        ) : (
          <dl className="mt-1.5 space-y-1">
            <Row label={`되는 사람 ${who.can.length}명`} text={names(who.can)} tone={who.can.length === given ? "ok" : "text"} />
            {who.cannot.length > 0 && <Row label={`안 되는 사람 ${who.cannot.length}명`} text={names(who.cannot)} tone="danger" />}
            {who.unknown.length > 0 && <Row label={`아직 안 낸 사람 ${who.unknown.length}명`} text={names(who.unknown)} tone="muted" />}
          </dl>
        )}
      </div>
      {isPast(now, date, at) && <Banner tone="warn">이미 지난 시각입니다.</Banner>}

      <div>
        <label className="label" htmlFor={`${id}-place`}>
          장소 <span className="font-normal text-faint">선택</span>
        </label>
        <input id={`${id}-place`} className="field" value={place} maxLength={PLACE_MAX} onChange={(e) => setPlace(e.target.value)} placeholder="공대 7호관 302호 · 온라인이면 회의 주소" autoComplete="off" />
      </div>
      <div>
        <label className="label" htmlFor={`${id}-note`}>
          메모 <span className="font-normal text-faint">선택</span>
        </label>
        <input id={`${id}-note`} className="field" value={note} maxLength={NOTE_MAX} onChange={(e) => setNote(e.target.value)} placeholder="노트북 지참" autoComplete="off" />
      </div>
      <p className="hint">방의 사람들에게 알림이 가고, 저마다의 캘린더에 일정으로 들어갑니다. 장소와 메모도 방의 사람들에게 보입니다.</p>
      {error && <Banner tone="danger">{error}</Banner>}
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-3">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>
          취소
        </button>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy && <span className="spin" aria-hidden />}
          {was ? "바꾸기" : "이 시간으로 확정"}
        </button>
      </div>
    </form>
  );
}

function Row({ label, text, tone }: { label: string; text: string; tone: "ok" | "text" | "danger" | "muted" }) {
  const color = { ok: "text-ok-text", text: "text-text", danger: "text-danger-text", muted: "text-muted" }[tone];
  return (
    <div className="grid grid-cols-[112px_1fr] gap-x-2">
      <dt className={`font-semibold ${color}`}>{label}</dt>
      <dd className="min-w-0 text-muted">{text}</dd>
    </div>
  );
}

export function CardModal({ open, room, onClose, onDone }: { open: boolean; room: Room; onClose: () => void; onDone: (view: RoomView) => void }) {
  return (
    <Modal open={open} onClose={onClose} title="내 이름표">
      {open && <CardForm room={room} onClose={onClose} onDone={onDone} />}
    </Modal>
  );
}

function CardForm({ room, onClose, onDone }: { room: Room; onClose: () => void; onDone: (view: RoomView) => void }) {
  const me = room.members.find((m) => m.isMe);
  const [card, setCard] = useState<TeamCard>({ name: me?.name ?? "", dept: me?.dept ?? "", sid: me?.sid ?? "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!card.name.trim()) return setError("이름을 적어 주세요");
    setBusy(true);
    setError(null);
    try {
      onDone(await api.putTeamCard(room.id, card));
    } catch (err) {
      setError(say(err));
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <CardFields value={card} onChange={setCard} />
      {error && <Banner tone="danger">{error}</Banner>}
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-3">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>
          취소
        </button>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy && <span className="spin" aria-hidden />}
          저장
        </button>
      </div>
    </form>
  );
}

/** 방장의 방 설정 — 이름 · 만날 길이 · 초대 코드 새로 만들기 · 방 닫기 */
export function RoomSettingsModal({
  open,
  room,
  onClose,
  onDone,
  onClosed,
}: {
  open: boolean;
  room: Room;
  onClose: () => void;
  onDone: (view: RoomView, message: string) => void;
  /** 방을 닫았다 */
  onClosed: (team: TeamView) => void;
}) {
  return (
    <Modal open={open} onClose={onClose} title="방 설정">
      {open && <RoomSettings room={room} onClose={onClose} onDone={onDone} onClosed={onClosed} />}
    </Modal>
  );
}

function RoomSettings({ room, onClose, onDone, onClosed }: { room: Room; onClose: () => void; onDone: (view: RoomView, message: string) => void; onClosed: (team: TeamView) => void }) {
  const id = useId();
  const [name, setName] = useState(room.name);
  const [length, setLength] = useState(room.length);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ask, setAsk] = useState<"code" | "close" | null>(null);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(say(err));
      setAsk(null);
    }
    setBusy(false);
  };
  const save = (e: FormEvent) => {
    e.preventDefault();
    const changes = { ...(name.trim() !== room.name ? { name: name.trim() } : {}), ...(length !== room.length ? { length } : {}) };
    if (!name.trim()) return setError("방 이름을 적어 주세요");
    if (!Object.keys(changes).length) return onClose();
    void run(async () => onDone(await api.patchTeamRoom(room.id, changes), "방 설정을 바꿨습니다"));
  };

  return (
    <div className="space-y-5">
      <form onSubmit={save} className="space-y-3" noValidate>
        <div className="grid gap-3 sm:grid-cols-[1fr_160px]">
          <div>
            <label className="label" htmlFor={`${id}-name`}>
              방 이름
            </label>
            <input id={`${id}-name`} className="field" value={name} maxLength={ROOM_NAME_MAX} onChange={(e) => setName(e.target.value)} autoComplete="off" />
          </div>
          <div>
            <label className="label" htmlFor={`${id}-length`}>
              만날 길이
            </label>
            <select id={`${id}-length`} className="field" value={length} onChange={(e) => setLength(Number(e.target.value))}>
              {lengthsFor(room, room.length).map((m) => (
                <option key={m} value={m}>
                  {lengthLabel(m)}
                </option>
              ))}
            </select>
          </div>
        </div>
        <p className="hint">후보 날짜와 하루의 시간대는 고칠 수 없습니다 — 이미 칠한 사람의 칸이 어긋납니다. 바꾸려면 방을 새로 만들어 주세요.</p>
        <div className="flex justify-end">
          <button type="submit" className="btn btn-primary" disabled={busy}>
            저장
          </button>
        </div>
      </form>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border pt-4">
        <div className="min-w-[200px] flex-1">
          <p className="text-[14px] font-semibold">
            초대 코드 <span className="num ml-1 tracking-[0.08em]">{spacedCode(room.code)}</span>
          </p>
          <p className="text-[13px] text-muted">코드가 엉뚱한 곳에 퍼졌으면 새로 만듭니다. 이미 들어온 사람은 그대로 있습니다.</p>
        </div>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setAsk("code")}>
          새 코드 만들기
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border pt-4">
        <div className="min-w-[200px] flex-1">
          <p className="text-[14px] font-semibold">방 닫기</p>
          <p className="text-[13px] text-muted">서버에 있는 방과 모든 사람의 이름표, 되는 시간이 지워집니다.</p>
        </div>
        <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => setAsk("close")}>
          방 닫기
        </button>
      </div>
      {error && <Banner tone="danger">{error}</Banner>}

      <AskModal
        open={ask === "code"}
        title="초대 코드를 새로 만들까요?"
        action="새로 만들기"
        busy={busy}
        onClose={() => setAsk(null)}
        onYes={() => void run(async () => onDone(await api.newTeamCode(room.id), "초대 코드를 새로 만들었습니다"))}
      >
        지금 코드로는 더 들어오지 못합니다. 아직 안 들어온 사람에게는 새 코드를 다시 보내야 합니다.
      </AskModal>
      <AskModal
        open={ask === "close"}
        title={`‘${room.name}’ 방을 닫을까요?`}
        action="방 닫기"
        busy={busy}
        onClose={() => setAsk(null)}
        onYes={() => void run(async () => onClosed(await api.closeTeamRoom(room.id)))}
      >
        서버에 있는 방과 모든 사람의 이름표, 되는 시간이 지워지고 되돌릴 수 없습니다. 방의 사람들에게 방이 닫혔다는 알림이 갑니다. 저마다 캘린더에 넣은 일정은 그대로 남습니다.
      </AskModal>
    </div>
  );
}
