"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CalendarCheckIcon, CheckIcon, CircleNotchIcon, CopyIcon, GearSixIcon, PencilSimpleIcon, StarIcon, XIcon } from "@/components/ui/icons";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { Chip, StatusBadge } from "@/components/ui/Chip";
import { Banner, EmptyState, ErrorPanel, SkeletonCards } from "@/components/ui/Feedback";
import { Page, PageHeader, Section } from "@/components/ui/Layout";
import { Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toast";
import { useAppData } from "@/components/app/AppData";
import { AskModal, CardModal, ConfirmTimeModal, RoomSettingsModal, type TimePick } from "@/components/team/RoomDialogs";
import { usePolling } from "@/components/team/usePolling";
import { say } from "@/components/team/RoomForms";
import { HeatLegend, TeamGrid, type GridBlock, type GridPoint } from "@/components/team/TeamGrid";
import { api, statusOf } from "@/lib/api";
import {
  STEP,
  answered,
  cardLine,
  clock,
  countOn,
  datesLabel,
  dayLabel,
  emptySlots,
  fitSlots,
  isEmptySlots,
  lengthLabel,
  names,
  spacedCode,
  whenLabel,
  whoCan,
  type BestTime,
  type Member,
  type Room,
  type RoomView,
  type Slots,
  type TeamView,
} from "@/lib/team";
import { closeQuery, useQueryParam } from "@/lib/useQueryState";

// /team?room=<id> — 방 하나. 왼쪽에 시간 칸(내 시간 칠하기 ↔ 모두의 시간), 오른쪽에 추천 시간과 팀원.
// 칠한 것은 잠깐 뒤에 저절로 올라간다(따로 저장 버튼이 없다). 방은 몇 초마다 다시 읽어 남이 낸 시간이 곧 보인다.
// 방 안의 창은 ?do=confirm · settings · card (push — 뒤로 가기로 닫힌다).

const ACTS = ["", "confirm", "settings", "card"] as const;
type Mode = "mine" | "all";
type Ask = { kind: "leave" } | { kind: "unconfirm" } | { kind: "kick"; member: Member };

/** 방을 되풀이해 읽는다(박자는 usePolling). 방이 없어졌으면 그만둔다. seed 는 방을 만들거나 들어오며 이미 받은 것 */
function useRoom(id: string, seed: RoomView | null) {
  const [view, setView] = useState<RoomView | null>(seed);
  const [trouble, setTrouble] = useState<{ gone: boolean; message: string } | null>(null);
  const turn = useRef(0);

  const apply = useCallback((next: RoomView) => {
    turn.current++;
    setView((v) => (v && next.room.rev < v.room.rev ? v : next)); // 늦게 온 옛 답으로 되돌리지 않는다
    setTrouble(null);
  }, []);

  const refresh = useCallback(async (): Promise<boolean> => {
    const mine = ++turn.current;
    try {
      const next = await api.teamRoom(id);
      if (mine !== turn.current) return true;
      setView((v) => (v && next.room.rev < v.room.rev ? v : next));
      setTrouble(null);
      return true;
    } catch (e) {
      if (mine !== turn.current) return true;
      const status = statusOf(e);
      const gone = status === 404 || status === 409; // 닫혔거나 내보내졌다 · 서버가 이 PC 를 모른다
      setTrouble({ gone, message: say(e) });
      return !gone;
    }
  }, [id]);

  usePolling(refresh, 10_000);

  return { view, trouble, refresh, apply };
}

/** 내 되는 시간 — 칠하면 바로 화면에 보이고, 0.7초 쉬면 서버에 올린다. 올리는 사이에 더 칠한 것은 이어서 올린다 */
function useMySlots(room: Room, apply: (view: RoomView) => void) {
  const id = room.id;
  const mine = room.members.find((m) => m.isMe)?.slots;
  const saved = useMemo(() => fitSlots(room, mine), [room, mine]);
  const [draft, setDraft] = useState<Slots | null>(null);
  const [state, setState] = useState<"idle" | "saving" | "failed">("idle");
  const [error, setError] = useState("");
  const latest = useRef<Slots | null>(null);
  const flying = useRef(false);
  const timer = useRef(0);

  const save = useCallback(
    async function run(): Promise<void> {
      if (flying.current) return; // 지금 올리는 것이 끝나면 이어서 한다
      const sending = latest.current;
      if (!sending) return;
      flying.current = true;
      setState("saving");
      try {
        const next = await api.putTeamSlots(id, isEmptySlots(sending) ? null : sending);
        flying.current = false;
        apply(next);
        if (latest.current !== sending) return void run();
        latest.current = null;
        setDraft(null);
        setState("idle");
      } catch (e) {
        flying.current = false;
        setError(say(e));
        setState("failed");
      }
    },
    [id, apply],
  );

  const change = useCallback(
    (next: Slots) => {
      latest.current = next;
      setDraft(next);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void save(), 700);
    },
    [save],
  );
  /** 올리려던 것을 버린다 — 방에서 나가거나 방을 닫기 직전 */
  const drop = useCallback(() => {
    window.clearTimeout(timer.current);
    latest.current = null;
  }, []);

  // 화면을 떠날 때 아직 올리지 못한 것이 있으면 한 번 올린다
  useEffect(
    () => () => {
      window.clearTimeout(timer.current);
      const left = latest.current;
      if (left && !flying.current) void api.putTeamSlots(id, isEmptySlots(left) ? null : left).catch(() => {});
    },
    [id],
  );

  return { slots: draft ?? saved, state, error, change, retry: save, drop };
}

export function RoomScreen({ id, seed, onExit }: { id: string; seed: RoomView | null; onExit: (message?: string, team?: TeamView) => void }) {
  const { view, trouble, refresh, apply } = useRoom(id, seed);
  const back = { label: "팀플", onClick: () => onExit() };

  if (trouble?.gone || !view) {
    return (
      <Page>
        <PageHeader icon={<CategoryIcon of="feature.team" />} title="팀플 방" back={back} />
        {trouble?.gone ? (
          <EmptyState
            icon={<CategoryIcon of="feature.team" />}
            title="이 방에 더는 들어갈 수 없습니다"
            action={
              <button type="button" className="btn btn-primary" onClick={() => onExit()}>
                팀플로 돌아가기
              </button>
            }
          >
            {trouble.message}. 캘린더에 넣은 일정은 그대로 있습니다.
          </EmptyState>
        ) : trouble ? (
          <ErrorPanel message={`방을 불러오지 못했습니다 — ${trouble.message}`} onRetry={() => void refresh()} />
        ) : (
          <SkeletonCards count={2} className="lg:grid-cols-[minmax(0,1fr)_340px]" />
        )}
      </Page>
    );
  }
  return <RoomBody key={view.room.id} view={view} stale={trouble?.message ?? null} apply={apply} onExit={onExit} />;
}

function RoomBody({ view, stale, apply, onExit }: { view: RoomView; stale: string | null; apply: (view: RoomView) => void; onExit: (message?: string, team?: TeamView) => void }) {
  const toast = useToast();
  const { refresh: reloadCalendar } = useAppData();
  const { room, heat, best, now } = view;
  const me = room.members.find((m) => m.isMe);
  const given = answered(room);
  const my = useMySlots(room, apply);

  const [mode, setMode] = useState<Mode>(() => (me?.slots ? "all" : "mine")); // 아직 안 냈으면 칠하는 쪽부터
  const [onlyId, setOnlyId] = useState<string | null>(null);
  const [point, setPoint] = useState<GridPoint | null>(null);
  const [hint, setHint] = useState<BestTime | null>(null);
  const [pick, setPick] = useState<TimePick | null>(null);
  const [act, setAct] = useQueryParam("do", "", ACTS);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [busy, setBusy] = useState(false);
  const [filling, setFilling] = useState(false);

  const only = room.members.find((m) => m.id === onlyId && m.slots) ?? null;
  const closeAct = () => closeQuery(["do"]);
  const done = (next: RoomView, message?: string) => {
    apply(next);
    if (message) toast(message, { tone: "success" });
  };
  const openConfirm = (at: TimePick | null) => {
    setPick(at);
    setAct("confirm", "push");
  };

  const invite = async () => {
    const text = `‘${room.name}’ 팀플 시간을 정해요. 유니버스 앱의 팀플에서 ‘초대 코드로 들어가기’를 누르고 ${spacedCode(room.code)} 를 넣어 주세요.`;
    try {
      await navigator.clipboard.writeText(text);
      toast("초대 글을 복사했습니다 — 단체방에 붙여 넣으세요", { tone: "success" });
    } catch {
      toast(`복사하지 못했습니다. 초대 코드는 ${spacedCode(room.code)} 입니다`);
    }
  };

  const fill = async () => {
    setFilling(true);
    try {
      const before = my.slots;
      const { slots, seen } = await api.teamAutofill(room.id);
      my.change(fitSlots(room, slots));
      const skipped = [seen.classes ? `수업 ${seen.classes}개` : "", seen.exams ? `시험 ${seen.exams}개` : "", seen.events ? `일정 ${seen.events}개` : ""].filter(Boolean).join(" · ");
      const whole = seen.allDay ? ` 하루 종일인 일정 ${seen.allDay}개는 직접 빼 주세요.` : "";
      const said = isEmptySlots(slots) ? "비어 있는 시간이 없습니다." : skipped ? `${skipped}를 피해 칠했습니다.` : "겹치는 일정이 없어 모두 칠했습니다.";
      toast(said + whole, { action: { label: "되돌리기", onClick: () => my.change(before) }, duration: 8000 });
    } catch (e) {
      toast(`채우지 못했습니다: ${say(e)}`, { tone: "error" });
    }
    setFilling(false);
  };

  const answer = async (work: () => Promise<void>, failed: string) => {
    setBusy(true);
    try {
      await work();
    } catch (e) {
      toast(`${failed}: ${say(e)}`, { tone: "error" });
    }
    setBusy(false);
    setAsk(null);
  };
  const leave = () =>
    answer(async () => {
      my.drop();
      onExit("방에서 나갔습니다", await api.leaveTeamRoom(room.id));
    }, "나가지 못했습니다");
  const unconfirm = () =>
    answer(async () => {
      done(await api.unconfirmTeamTime(room.id), "확정을 취소했습니다");
      void reloadCalendar();
    }, "취소하지 못했습니다");
  const kick = (member: Member) =>
    answer(async () => {
      if (onlyId === member.id) setOnlyId(null);
      done(await api.kickTeamMember(room.id, member.id), `${member.name} 님을 내보냈습니다 · 초대 코드를 새로 만들었습니다`);
    }, "내보내지 못했습니다");

  const blocks: GridBlock[] = [
    ...(room.confirmed ? [{ date: room.confirmed.date, from: room.confirmed.start, to: room.confirmed.start + room.confirmed.length, tone: "confirmed" as const }] : []),
    ...(hint && mode === "all" ? [{ date: hint.date, from: hint.from, to: hint.to, tone: "hint" as const }] : []),
  ];
  const waiting = room.members.length - given.length;
  const everyone = given.length === room.members.length && room.members.length > 1;

  return (
    <Page wide>
      <PageHeader
        icon={<CategoryIcon of="feature.team" />}
        title={room.name}
        subtitle={`${datesLabel(room.dates)} · ${clock(room.from)}–${clock(room.to)} · ${lengthLabel(room.length)} 만남`}
        back={{ label: "팀플", onClick: () => onExit() }}
        actions={
          <>
            {room.isHost && (
              <button type="button" className="btn btn-sm" onClick={() => setAct("settings", "push")}>
                <GearSixIcon aria-hidden />
                방 설정
              </button>
            )}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAsk({ kind: "leave" })}>
              방에서 나가기
            </button>
          </>
        }
      />

      <div className="mb-5 space-y-3 empty:hidden">
        {(view.error || stale) && <Banner tone="warn">{view.error ?? stale}. 마지막으로 확인한 내용을 보여 줍니다</Banner>}
        {room.confirmed ? (
          <Banner
            tone="primary"
            icon={<CalendarCheckIcon aria-hidden />}
            action={
              room.isHost && (
                <>
                  <button type="button" className="btn btn-sm" onClick={() => openConfirm(null)}>
                    바꾸기
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAsk({ kind: "unconfirm" })}>
                    확정 취소
                  </button>
                </>
              )
            }
          >
            <b className="font-bold">만날 시간이 정해졌습니다</b> · <span className="num font-bold">{whenLabel(room.confirmed.date, room.confirmed.start, room.confirmed.length)}</span>
            {room.confirmed.place ? ` · ${room.confirmed.place}` : ""}
            <span className="block text-[13px] font-medium">{[room.confirmed.note, "내 캘린더에도 일정으로 들어갑니다"].filter(Boolean).join(" · ")}</span>
          </Banner>
        ) : room.members.length < 2 ? (
          <Banner
            tone="neutral"
            action={
              <button type="button" className="btn btn-sm" onClick={() => void invite()}>
                <CopyIcon aria-hidden />
                초대 글 복사
              </button>
            }
          >
            아직 혼자입니다. 초대 글을 단체방에 붙여 넣어 팀원을 불러 보세요.
          </Banner>
        ) : (
          room.isHost && everyone && best.length > 0 && <Banner tone="info">모두 되는 시간을 냈습니다. 추천 시간에서 골라 만날 시간을 확정해 보세요.</Banner>
        )}
      </div>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Section>
          <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2">
            <Tabs
              label="시간 칸 보기"
              variant="pill"
              size="sm"
              value={mode}
              onChange={(next) => {
                setMode(next);
                setPoint(null);
              }}
              items={[
                { key: "mine", label: "내 시간" },
                { key: "all", label: "모두의 시간" },
              ]}
            />
            <div className="ml-auto flex flex-wrap items-center gap-2">
              {mode === "mine" ? (
                <>
                  <SaveState state={my.state} error={my.error} painted={countOn(my.slots)} onRetry={() => void my.retry()} />
                  <button type="button" className="btn btn-sm" disabled={filling} onClick={() => void fill()}>
                    {filling ? <span className="spin spin-dark" aria-hidden /> : <CategoryIcon of="day.schedule" look="line" className="size-4" />}
                    내 일정으로 채우기
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" disabled={isEmptySlots(my.slots)} onClick={() => my.change(emptySlots(room))}>
                    칠한 것 지우기
                  </button>
                </>
              ) : (
                <HeatLegend total={Math.max(1, given.length)} />
              )}
            </div>
          </div>

          <p className="mb-3 min-h-[40px] text-[13px] text-muted" aria-live="polite">
            {mode === "mine" ? (
              "되는 시간을 누르고 끌어 칠합니다. 칠한 칸을 다시 끌면 지워지고, 날짜를 누르면 하루 전체가 칠해집니다. 칠한 것은 저절로 올라갑니다."
            ) : only ? (
              <>
                <b className="font-semibold text-text">{only.isMe ? "내가" : `${only.name} 님이`} 되는 시간만</b> 보는 중입니다.{" "}
                <button type="button" className="font-semibold text-primary hover:underline" onClick={() => setOnlyId(null)}>
                  모두 보기
                </button>
              </>
            ) : point ? (
              <Pointed room={room} point={point} />
            ) : given.length ? (
              `진할수록 되는 사람이 많습니다. 칸을 가리키면 그 시간에 되는 사람이 나옵니다.${room.isHost ? " 칸을 누르면 그 시간으로 확정할 수 있습니다." : ""}`
            ) : (
              "아직 아무도 되는 시간을 내지 않았습니다. ‘내 시간’에서 먼저 칠해 보세요."
            )}
          </p>

          <TeamGrid
            room={room}
            now={now}
            mode={mode === "mine" ? "paint" : "heat"}
            value={my.slots}
            onChange={my.change}
            heat={heat}
            total={given.length}
            only={mode === "all" ? only : null}
            blocks={blocks}
            onPick={room.isHost ? (at) => openConfirm(at) : undefined}
            onPoint={setPoint}
          />
        </Section>

        <div className="space-y-5">
          <Section title="추천 시간" icon={<StarIcon aria-hidden />}>
            {best.length ? (
              <>
                <ol className="-my-1 divide-y divide-border">
                  {best.map((b) => {
                    const all = b.count === b.of;
                    const missing = room.members.filter((m) => b.missing.includes(m.id));
                    return (
                      <li key={`${b.date}-${b.from}`} className="flex items-center gap-2 py-2.5" onMouseEnter={() => setHint(b)} onMouseLeave={() => setHint(null)}>
                        <div className="min-w-0 flex-1">
                          <p className="num text-[15px] font-bold tracking-tight">
                            {dayLabel(b.date)} {clock(b.from)}–{clock(b.to)}
                          </p>
                          <p className="text-[13px] text-muted">
                            {all ? (b.of === room.members.length ? "모두 됩니다" : `시간을 낸 ${b.of}명 모두 됩니다`) : `${b.of}명 중 ${b.count}명 · ${names(missing)} 안 됨`}
                            {b.to - b.from > room.length ? ` · 이 안에서 ${lengthLabel(room.length)}` : ""}
                          </p>
                        </div>
                        {room.isHost && (
                          <button
                            type="button"
                            className="btn btn-sm flex-none"
                            aria-label={`${dayLabel(b.date)} ${clock(b.from)} 로 확정`}
                            onClick={() => openConfirm({ date: b.date, minute: b.from })}
                            onFocus={() => setHint(b)}
                            onBlur={() => setHint(null)}
                          >
                            확정
                          </button>
                        )}
                      </li>
                    );
                  })}
                </ol>
                {waiting > 0 && <p className="hint">아직 {waiting}명이 시간을 내지 않았습니다. 낸 사람끼리 겹치는 때입니다.</p>}
              </>
            ) : (
              <p className="text-[14px] text-muted">
                {given.length === 0
                  ? "되는 시간이 모이면 겹치는 때를 여기서 꼽아 줍니다."
                  : given.length === 1
                    ? `아직 한 명만 시간을 냈고, ${lengthLabel(room.length)} 이어서 되는 때가 없습니다.`
                    : `둘 이상이 ${lengthLabel(room.length)} 이어서 되는 때가 아직 없습니다. 시간을 더 칠하거나${room.isHost ? " 방 설정에서" : " 방장이"} 만날 길이를 줄여 보세요.`}
              </p>
            )}
          </Section>

          <Section
            title={`팀원 ${room.members.length}명`}
            icon={<CategoryIcon of="feature.team" look="line" />}
            action={
              <button type="button" className="btn btn-sm" onClick={() => void invite()}>
                <CopyIcon aria-hidden />
                초대 글 복사
              </button>
            }
          >
            <div className="mb-1 rounded-lg bg-surface-3 px-3 py-2">
              <p className="text-[12px] text-muted">초대 코드</p>
              <p className="num text-[18px] font-bold tracking-[0.12em] select-all">{spacedCode(room.code)}</p>
            </div>
            <ul className="divide-y divide-border">
              {room.members.map((m) => (
                <li key={m.id} className="flex items-center gap-2 py-2.5">
                  <button
                    type="button"
                    className="min-w-0 flex-1 rounded-md text-left disabled:cursor-default enabled:hover:text-primary"
                    disabled={!m.slots}
                    aria-pressed={onlyId === m.id}
                    title={m.slots ? "이 사람이 되는 시간만 보기" : undefined}
                    onClick={() => {
                      setOnlyId(onlyId === m.id ? null : m.id);
                      setMode("all");
                    }}
                  >
                    <span className="flex items-center gap-1.5 text-[14px] font-semibold">
                      <span className="truncate">{m.name}</span>
                      {m.isMe && (
                        <Chip tone="primary" square>
                          나
                        </Chip>
                      )}
                      {m.isHost && (
                        <Chip tone="neutral" square>
                          방장
                        </Chip>
                      )}
                    </span>
                    {cardLine(m) && <span className="block truncate text-[12px] font-normal text-muted">{cardLine(m)}</span>}
                  </button>
                  {m.slots ? <StatusBadge tone="ok">시간 냄</StatusBadge> : <StatusBadge tone="neutral">아직</StatusBadge>}
                  {m.isMe ? (
                    <button type="button" className="btn btn-ghost btn-icon btn-sm flex-none" aria-label="내 이름표 고치기" title="내 이름표 고치기" onClick={() => setAct("card", "push")}>
                      <PencilSimpleIcon aria-hidden />
                    </button>
                  ) : room.isHost ? (
                    <button type="button" className="btn btn-ghost btn-icon btn-sm flex-none" aria-label={`${m.name} 내보내기`} title="내보내기" onClick={() => setAsk({ kind: "kick", member: m })}>
                      <XIcon aria-hidden />
                    </button>
                  ) : (
                    <span className="w-8 flex-none" aria-hidden />
                  )}
                </li>
              ))}
            </ul>
          </Section>
        </div>
      </div>

      <ConfirmTimeModal
        open={act === "confirm" && room.isHost}
        room={room}
        now={now}
        pick={pick}
        onClose={closeAct}
        onDone={(next) => {
          done(next, `만날 시간을 ${room.confirmed ? "바꿨습니다" : "확정했습니다"} — 방의 사람들에게 알림이 갑니다`);
          closeAct();
          void reloadCalendar();
        }}
      />
      <CardModal
        open={act === "card"}
        room={room}
        onClose={closeAct}
        onDone={(next) => {
          done(next, "이름표를 바꿨습니다");
          closeAct();
        }}
      />
      <RoomSettingsModal
        open={act === "settings" && room.isHost}
        room={room}
        onClose={closeAct}
        onDone={(next, message) => {
          done(next, message);
          closeAct();
          void reloadCalendar(); // 방 이름이 바뀌면 캘린더의 일정 제목도 따라 바뀐다
        }}
        onClosed={(team) => {
          my.drop();
          onExit("방을 닫았습니다", team);
        }}
      />

      <AskModal open={ask?.kind === "leave"} title="방에서 나갈까요?" action="나가기" busy={busy} onClose={() => setAsk(null)} onYes={() => void leave()}>
        서버에 올린 내 이름표와 되는 시간이 바로 지워집니다.
        {room.members.length === 1 ? " 혼자 있는 방이라 방도 함께 없어집니다." : room.isHost ? " 방장은 가장 먼저 들어온 사람에게 넘어갑니다." : ""} 캘린더에 넣은 일정은 그대로 남습니다.
      </AskModal>
      <AskModal open={ask?.kind === "unconfirm"} title="확정을 취소할까요?" action="확정 취소" keep="그대로 두기" busy={busy} onClose={() => setAsk(null)} onYes={() => void unconfirm()}>
        방의 사람들에게 알림이 가고, 저마다의 캘린더에서 이 일정이 지워집니다.
      </AskModal>
      <AskModal
        open={ask?.kind === "kick"}
        title={ask?.kind === "kick" ? `${ask.member.name} 님을 내보낼까요?` : ""}
        action="내보내기"
        busy={busy}
        onClose={() => setAsk(null)}
        onYes={() => ask?.kind === "kick" && void kick(ask.member)}
      >
        그 사람의 이름표와 되는 시간이 지워지고, 초대 코드가 새로 만들어져 지금 코드로는 다시 들어오지 못합니다.
      </AskModal>
    </Page>
  );
}

/** 칠한 것이 서버에 올라갔는지 */
function SaveState({ state, error, painted, onRetry }: { state: "idle" | "saving" | "failed"; error: string; painted: number; onRetry: () => void }) {
  if (state === "failed") {
    return (
      <span className="flex items-center gap-1.5 text-[13px] font-semibold text-danger-text" role="alert" title={error}>
        올리지 못했습니다
        <button type="button" className="btn btn-sm" onClick={onRetry}>
          다시 시도
        </button>
      </span>
    );
  }
  return (
    <span className="flex items-center gap-1 text-[13px] text-muted" aria-live="polite">
      {state === "saving" ? <CircleNotchIcon className="size-3.5 animate-spin" aria-hidden /> : painted ? <CheckIcon className="size-3.5 text-ok-text" aria-hidden /> : null}
      {state === "saving" ? "올리는 중" : painted ? `${lengthLabel(painted * STEP)} 칠함` : "아직 칠하지 않음"}
    </span>
  );
}

/** 가리킨 칸에 되는 사람 */
function Pointed({ room, point }: { room: Room; point: GridPoint }) {
  const who = whoCan(room, point.date, point.minute);
  return (
    <>
      <b className="num font-semibold text-text">
        {dayLabel(point.date)} {clock(point.minute)}–{clock(point.minute + STEP)}
      </b>{" "}
      · 되는 사람 {who.can.length}명{who.can.length ? ` — ${names(who.can)}` : ""}
      {who.cannot.length > 0 && <span className="text-danger-text"> · 안 되는 사람 — {names(who.cannot)}</span>}
      {who.unknown.length > 0 && ` · 아직 안 낸 사람 — ${names(who.unknown)}`}
    </>
  );
}
