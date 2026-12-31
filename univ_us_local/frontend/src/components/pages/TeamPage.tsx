"use client";

import { useCallback, useState } from "react";
import { CalendarCheckIcon, CloudArrowUpIcon, PlusIcon, SignInIcon } from "@/components/ui/icons";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { Chip, StatusBadge } from "@/components/ui/Chip";
import { Banner, ErrorPanel, SkeletonCards } from "@/components/ui/Feedback";
import { Page, PageHeader, Section } from "@/components/ui/Layout";
import { useToast } from "@/components/ui/Toast";
import { useAppData } from "@/components/app/AppData";
import { AskModal } from "@/components/team/RoomDialogs";
import { JoinRoomModal, NewRoomModal, say } from "@/components/team/RoomForms";
import { RoomScreen } from "@/components/team/RoomScreen";
import { TeamFacts, TeamWarning } from "@/components/team/TeamFacts";
import { usePolling } from "@/components/team/usePolling";
import { api } from "@/lib/api";
import { clock, datesLabel, lengthLabel, roomState, whenLabel, type Clock, type RoomBrief, type RoomView, type TeamView } from "@/lib/team";
import { closeQuery, navigateQuery, useQueryParam, useQueryValue } from "@/lib/useQueryState";

// /team — 팀플: 팀원들과 만날 시간 맞추기 (Frontend-Route 18절).
//   /team             들어 있는 방 목록 · 방 만들기(?new=1) · 초대 코드로 들어가기(?join=1)
//   /team?room=<id>   방 하나 — 시간 칸 · 추천 시간 · 팀원 (components/team/RoomScreen)
// 방과 되는 시간은 유니버스 서버에 있다. 방에 들어가기 전에는 서버에 아무것도 보내지 않는다.

const OPEN = ["", "1"] as const;

export default function TeamPage() {
  const toast = useToast();
  const roomId = useQueryValue("room");
  const [team, setTeam] = useState<TeamView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [seed, setSeed] = useState<RoomView | null>(null);

  const load = useCallback(async () => {
    try {
      setTeam(await api.team());
      setError(null);
    } catch (e) {
      setError(say(e));
    }
    return true;
  }, []);

  /** 방을 만들었거나 들어갔다 — 그 방으로. 창을 연 자리를 방 주소로 바꿔 뒤로 가면 목록이다 */
  const enter = (view: RoomView) => {
    setSeed(view);
    navigateQuery({ new: null, join: null, do: null, room: view.room.id }, "replace");
  };
  const exit = (message?: string, next?: TeamView) => {
    if (next) setTeam(next);
    if (message) toast(message, { tone: "success" });
    // 방 안의 창(?do=)을 연 채로 방이 없어졌으면(방 닫기) 뒤로 가도 그 방이다 — 주소에서 방을 뺀다
    if (new URLSearchParams(window.location.search).has("do")) navigateQuery({ room: null, do: null }, "replace");
    else closeQuery(["room"]);
  };

  if (roomId) return <RoomScreen key={roomId} id={roomId} seed={seed?.room.id === roomId ? seed : null} onExit={exit} />;
  return <TeamList team={team} error={error} load={load} setTeam={setTeam} onEnter={enter} />;
}

function TeamList({
  team,
  error,
  load,
  setTeam,
  onEnter,
}: {
  team: TeamView | null;
  error: string | null;
  load: () => Promise<boolean>;
  setTeam: (team: TeamView) => void;
  onEnter: (view: RoomView) => void;
}) {
  const toast = useToast();
  const { refresh: reloadCalendar } = useAppData();
  const [isNew, setNew] = useQueryParam("new", "", OPEN);
  const [isJoin, setJoin] = useQueryParam("join", "", OPEN);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  usePolling(load, 30_000);

  const entered = (view: RoomView) => {
    void reloadCalendar(); // 이미 만날 시간이 정해진 방에 들어가면 그 일정이 바로 캘린더에 들어간다
    onEnter(view);
  };
  const forget = async () => {
    setBusy(true);
    try {
      setTeam(await api.forgetTeam());
      toast("서버에서 내 것을 모두 지웠습니다", { tone: "success" });
    } catch (e) {
      toast(`지우지 못했습니다: ${say(e)}`, { tone: "error" });
    }
    setBusy(false);
    setAsking(false);
  };

  return (
    <Page>
      <PageHeader
        icon={<CategoryIcon of="feature.team" />}
        title="팀플"
        subtitle="팀원들과 만날 시간을 한 번에 맞춥니다"
        actions={
          // 방이 아직 없으면 같은 버튼이 아래 안내에 있다
          !!team?.rooms.length && (
            <>
              <button type="button" className="btn btn-sm" onClick={() => setJoin("1", "push")}>
                <SignInIcon aria-hidden />
                초대 코드로 들어가기
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setNew("1", "push")}>
                <PlusIcon aria-hidden />
                방 만들기
              </button>
            </>
          )
        }
      />

      {!team ? (
        error ? (
          <ErrorPanel message={`팀플을 불러오지 못했습니다 — ${error}`} onRetry={() => void load()} />
        ) : (
          <SkeletonCards count={2} className="md:grid-cols-2" />
        )
      ) : (
        <div className="space-y-5">
          {(team.error || error) && <Banner tone="warn">{team.error ?? error}. 마지막으로 확인한 내용을 보여 줍니다</Banner>}

          {team.rooms.length ? (
            <ul className="grid gap-3 md:grid-cols-2">
              {team.rooms.map((room) => (
                <li key={room.id}>
                  <RoomCard room={room} now={team.now} onOpen={() => navigateQuery({ room: room.id }, "push")} />
                </li>
              ))}
            </ul>
          ) : (
            <Intro onNew={() => setNew("1", "push")} onJoin={() => setJoin("1", "push")} />
          )}

          <Section title="서버에 올라가는 것" icon={<CloudArrowUpIcon aria-hidden />}>
            <div className="space-y-4">
              <TeamWarning />
              <TeamFacts />
              {team.consented && (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border pt-4">
                  <div className="min-w-[220px] flex-1">
                    <p className="text-[14px] font-semibold">서버에서 내 것 모두 지우기</p>
                    <p className="text-[13px] text-muted">들어 있는 모든 방에서 나가고, 서버에 올린 이름표와 되는 시간을 지웁니다. 캘린더에 넣은 일정은 그대로 남습니다.</p>
                  </div>
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => setAsking(true)}>
                    모두 지우기
                  </button>
                </div>
              )}
            </div>
          </Section>
        </div>
      )}

      {team && <NewRoomModal open={isNew === "1"} team={team} onClose={() => closeQuery(["new"])} onDone={entered} />}
      {team && <JoinRoomModal open={isJoin === "1"} team={team} onClose={() => closeQuery(["join"])} onDone={entered} />}
      <AskModal open={asking} title="서버에서 내 것을 모두 지울까요?" action="모두 지우기" busy={busy} onClose={() => setAsking(false)} onYes={() => void forget()}>
        {team?.rooms.length ? `방 ${team.rooms.length}개에서 나가고, ` : ""}서버에 올린 이름표와 되는 시간이 지워집니다. 내가 방장인 방은 가장 먼저 들어온 사람에게 넘어가고, 혼자 있는 방은 없어집니다. 되돌릴 수 없습니다.
      </AskModal>
    </Page>
  );
}

function RoomCard({ room, now, onOpen }: { room: RoomBrief; now: Clock; onOpen: () => void }) {
  const state = roomState(room, now);
  const c = room.confirmed;
  return (
    <button type="button" className="card card-hover flex h-full w-full flex-col gap-1 p-4 text-left" onClick={onOpen}>
      <span className="flex items-start gap-2">
        <span className="min-w-0 flex-1 truncate text-[16px] font-bold tracking-tight">{room.name}</span>
        {state === "confirmed" ? (
          <StatusBadge tone="primary">확정</StatusBadge>
        ) : state === "mine" ? (
          <StatusBadge tone="warn">내 시간을 내 주세요</StatusBadge>
        ) : state === "all" ? (
          <StatusBadge tone="ok">모두 냈습니다</StatusBadge>
        ) : state === "waiting" ? (
          <Chip tone="neutral" square>
            {room.members}명 중 {room.answered}명 냄
          </Chip>
        ) : (
          <Chip tone="neutral" square>
            {state === "done" ? "만남이 끝남" : "후보 날짜가 지남"}
          </Chip>
        )}
      </span>
      <span className="num text-[13px] text-muted">
        {datesLabel(room.dates)} · {clock(room.from)}–{clock(room.to)} · {lengthLabel(room.length)} 만남
      </span>
      {c ? (
        <span className="mt-2 flex items-start gap-1.5 text-[14px] font-semibold text-primary">
          <CalendarCheckIcon className="mt-0.5 size-4 flex-none" aria-hidden />
          <span className="min-w-0">
            <span className="num">{whenLabel(c.date, c.start, c.length)}</span>
            {c.place ? ` · ${c.place}` : ""}
          </span>
        </span>
      ) : (
        <span className="mt-2 text-[14px] text-muted">{room.members === 1 ? "아직 혼자입니다 — 초대 코드를 보내 보세요" : `${room.members}명 중 ${room.answered}명이 되는 시간을 냈습니다`}</span>
      )}
      <span className="mt-auto pt-1 text-[12px] text-faint">
        팀원 {room.members}명{room.isHost ? " · 내가 방장" : ""}
      </span>
    </button>
  );
}

const STEPS = [
  ["방을 만들고 초대 코드를 보냅니다", "후보 날짜와 하루의 시간대를 정하면 초대 코드가 나옵니다. 단체방에 붙여 넣으면 됩니다."],
  ["저마다 되는 시간을 칠합니다", "내 수업과 일정이 없는 시간을 한 번에 채울 수도 있습니다. 일정의 내용은 서버에 올라가지 않습니다."],
  ["겹치는 시간을 골라 확정합니다", "여럿이 함께 되는 때를 꼽아 줍니다. 방장이 확정하면 저마다의 캘린더에 일정으로 들어갑니다."],
] as const;

/** 아직 방이 없을 때 — 어떻게 쓰는지 */
function Intro({ onNew, onJoin }: { onNew: () => void; onJoin: () => void }) {
  return (
    <section className="card p-5 md:p-6" aria-labelledby="team-intro">
      <h2 id="team-intro" className="text-[17px] font-bold tracking-tight">
        단체방에서 “언제 돼?”를 묻는 대신
      </h2>
      <ol className="mt-4 grid gap-x-6 gap-y-4 md:grid-cols-3">
        {STEPS.map(([title, text], i) => (
          <li key={title} className="border-t-2 border-primary-soft-2 pt-3">
            <p className="num text-[13px] font-bold text-primary">{i + 1}</p>
            <p className="mt-0.5 text-[15px] font-bold tracking-tight">{title}</p>
            <p className="mt-1 text-[13px] text-muted">{text}</p>
          </li>
        ))}
      </ol>
      <div className="mt-5 flex flex-wrap gap-2">
        <button type="button" className="btn btn-primary" onClick={onNew}>
          <PlusIcon aria-hidden />
          방 만들기
        </button>
        <button type="button" className="btn" onClick={onJoin}>
          <SignInIcon aria-hidden />
          초대 코드로 들어가기
        </button>
      </div>
    </section>
  );
}
