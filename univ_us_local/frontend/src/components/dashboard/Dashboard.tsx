"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useEffect, useMemo } from "react";
import { SidebarSimpleIcon } from "@/components/ui/icons";
import { useAppData } from "@/components/app/AppData";
import { useToast } from "@/components/ui/Toast";
import { Tabs } from "@/components/ui/Tabs";
import { Banner, ErrorPanel } from "@/components/ui/Feedback";
import { EventDetailHost } from "@/components/events/EventDetailHost";
import { EventForm, DEFAULT_CATEGORIES, type EventDraft } from "@/components/events/EventForm";
import FirstSteps from "@/components/guide/FirstSteps";
import TopicLink from "@/components/guide/TopicLink";
import ActionPanel from "./ActionPanel";
import BriefingCard from "./BriefingCard";
import FeatureTiles from "./FeatureTiles";
import PlacementPreview from "./PlacementPreview";
import TodoPanel, { TopPriority } from "./TodoPanel";
import UpdateNotice from "./UpdateNotice";
import type { CalView } from "./CalendarView";
import { api } from "@/lib/api";
import { closeQuery, navigateQuery, useQueryParam, useQueryValue } from "@/lib/useQueryState";
import { readStore, writeStore } from "@/lib/storage";
import { useAcademic } from "@/lib/useAcademic";
import { useTerm } from "@/lib/useTerm";
import { todayGlance } from "@/lib/briefing";
import type { TermSpan } from "@/lib/term";
import type { UserEventInput } from "@/lib/types";
import { addDays, parseLocal, toDateStr, toLocalIso, WEEKDAY_KO } from "@/lib/dates";

// `/` 대시보드 = 허브 (Frontend-Route 3절). 브리핑 → 3단(액션 / 캘린더 / 할 일) → 기능 타일.

function CalendarSkeleton() {
  return (
    <div aria-busy="true" aria-label="캘린더 불러오는 중">
      <div className="mb-3 flex items-center gap-2">
        <div className="skeleton h-8 w-40" />
        <div className="skeleton ml-auto h-8 w-52" />
      </div>
      <div className="grid grid-cols-7 gap-px overflow-hidden rounded-lg border border-border bg-border">
        {Array.from({ length: 35 }, (_, i) => (
          <div key={i} className="h-24 bg-surface p-2">
            <div className="skeleton ml-auto h-3 w-4" />
            {i % 4 === 1 && <div className="skeleton mt-3 h-4 w-4/5" />}
          </div>
        ))}
      </div>
    </div>
  );
}

const CalendarView = dynamic(() => import("./CalendarView"), { ssr: false, loading: CalendarSkeleton });

const VIEWS = ["month", "week", "list", "semester"] as const;
const FILTERS = ["all", "eclass", "mine", "todo", "academic"] as const;
type Filter = (typeof FILTERS)[number];
const FILTER_ITEMS: { key: Filter; label: string }[] = [
  { key: "all", label: "전체" },
  { key: "eclass", label: "e클래스" },
  { key: "mine", label: "내 일정" },
  { key: "todo", label: "할 일" },
  { key: "academic", label: "학사" },
];

/** `?date=` 가 가리키는 날 — 달 '2026-12' · 날 '2026-12-26' · 학기 '2026-W'. 모르는 값이면 오늘 */
function dateOf(key: string | null, spans: TermSpan[]): string | undefined {
  if (!key) return undefined;
  if (/^\d{4}-\d{2}$/.test(key)) return `${key}-01`;
  if (/^\d{4}-\d{2}-\d{2}$/.test(key)) return key;
  return spans.find((s) => s.id === key)?.since;
}

export default function Dashboard() {
  const { events, status, loading, error, refresh, profile } = useAppData();
  const router = useRouter();

  // 첫 실행 — 프로필이 하나도 없고 '나중에 하기'도 안 눌렀으면 첫 설정으로 (Frontend-Route 5-1)
  useEffect(() => {
    if (profile && !profile.exists && !profile.onboardingSkipped) router.replace("/onboarding?step=1");
  }, [profile, router]);
  const toast = useToast();
  const { reviewCount } = useAcademic();
  const term = useTerm(); // 오늘의 학기 — 방학·계절학기에 화면이 왜 비었는지 여기서 먼저 알 수 있다 (G8)
  const spans = term?.spans ?? [];
  const [view, setView] = useQueryParam<CalView>("view", "month", VIEWS);
  const [filter, setFilter] = useQueryParam<Filter>("filter", "all", FILTERS);
  const dateParam = useQueryValue("date");
  const newKind = useQueryValue("new");

  // URL 에 없으면 마지막으로 보던 뷰·필터로 (URL 이 이긴다, 4-2)
  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    const saved = readStore<{ view?: CalView; filter?: Filter }>("calendar", {});
    const upd: Record<string, string> = {};
    if (!sp.get("view") && saved.view && saved.view !== "month") upd.view = saved.view;
    // 폰에서는 한 달 격자가 좁다 — 고른 적이 없으면 목록으로 시작(Frontend-Figma 4-13)
    else if (!sp.get("view") && !saved.view && window.innerWidth < 768) upd.view = "list";
    if (!sp.get("filter") && saved.filter && saved.filter !== "all") upd.filter = saved.filter;
    if (Object.keys(upd).length) navigateQuery(upd, "replace");
  }, []);
  useEffect(() => writeStore("calendar", { view, filter }), [view, filter]);

  // 오늘 한눈에 — 지금 캘린더 기준(브리핑 스냅샷과 따로). 브리핑 카드는 서버(C4)가 만든 것을 그대로 그린다.
  const glance = useMemo(() => todayGlance(events), [events]);

  const calEvents = useMemo(() => {
    // 수업 회차(F3 class)는 한 주에 10개 넘게 반복된다 — 월·학기 격자에서는 마감이 '+N개'로 밀리므로 주·목록 보기에서만 그린다
    const showClasses = view === "week" || view === "list";
    // 학사 일정은 '학사' 뷰에서만 그린다 — 전체 뷰에 섞으면 학교 일정이 내 일정을 덮는다.
    // 필요한 것은 상세에서 '내 일정에 넣기'로 내 일정(kind=user)을 만들면 전체 뷰에 보인다.
    const pool = events.filter((e) => e.extendedProps.kind !== "academic" && (showClasses || e.extendedProps.kind !== "class"));
    switch (filter) {
      case "eclass":
        return pool.filter((e) => e.extendedProps.kind === "deadline" || e.extendedProps.kind === "class");
      case "mine":
        return events.filter((e) => e.extendedProps.kind === "user" && !e.extendedProps.isTodo);
      case "todo":
        return events.filter((e) => e.extendedProps.kind === "user" && e.extendedProps.isTodo);
      case "academic":
        // 학사 일정은 /api/events 에 '내 해당·승인·담기'만 온다 (F1-S01). 눌러서 상세 → '내 일정에 넣기'
        return events.filter((e) => e.extendedProps.kind === "academic");
      default:
        return pool;
    }
  }, [events, filter, view]);

  const openNew = (kind: "event" | "todo", start?: string, end?: string, allDay?: boolean) =>
    navigateQuery({ new: kind, start, end, allDay: allDay ? "1" : null }, "push");

  // 새 일정 초안 — `?new=event&start=&end=&allDay=1`
  const draft = useMemo<EventDraft | null>(() => {
    if (newKind !== "event" && newKind !== "todo") return null;
    const sp = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search);
    const s = sp.get("start");
    const e = sp.get("end");
    const allDay = sp.get("allDay") === "1" || newKind === "todo";
    let start: Date;
    if (s) start = parseLocal(s);
    else {
      start = new Date();
      start.setMinutes(0, 0, 0);
      start.setHours(start.getHours() + 1);
    }
    const end = e ? parseLocal(e) : allDay ? null : new Date(start.getTime() + 3_600_000);
    return { title: "", start, end, allDay, category: newKind === "todo" ? "study" : "personal", memo: "", isTodo: newKind === "todo", done: false };
  }, [newKind]);

  // F8 충돌 — 수업·일정이 바뀌어 겹치거나 끝낸 작업의 블록 (서버가 extendedProps.conflict 를 단다, F8-S08)
  const conflicts = useMemo(
    () => events.filter((e) => e.extendedProps.kind === "study" && e.extendedProps.conflict && !e.extendedProps.done).length,
    [events],
  );

  const today = new Date();
  const semester = view === "semester";

  return (
    <main id="main" className="mx-auto w-full max-w-[1600px] px-4 pt-6 pb-28 md:px-6 md:pt-8">
      {/* 오늘 — 큰 날짜(잉크) + 모래빛 쟁반 위 숫자 세 개 */}
      <div className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
        <div>
          <h1 className="text-[30px] leading-[1.1] font-extrabold tracking-[-0.03em] md:text-[40px]">
            {today.getMonth() + 1}월 {today.getDate()}일 {WEEKDAY_KO[today.getDay()]}요일
          </h1>
          {term && <p className="mt-2 text-[14px] text-muted">{term.text}</p>}
        </div>
        <dl className="bezel flex items-stretch divide-x divide-border p-0" aria-label="오늘 한눈에">
          {[
            { label: "오늘 일정", value: glance.today },
            { label: "3일 안 마감", value: glance.soon },
            ...(status ? [{ label: "과목", value: status.counts.courses }] : []),
          ].map((s) => (
            <div key={s.label} className="flex min-w-[88px] flex-col justify-center px-4 py-2.5 md:min-w-[104px] md:px-5">
              <dt className="text-[12px] font-semibold text-muted">{s.label}</dt>
              <dd className="num text-[24px] leading-tight font-bold text-text md:text-[26px]">{s.value}</dd>
            </div>
          ))}
        </dl>
      </div>

      <UpdateNotice />
      <FirstSteps />

      <div className="mb-5">
        <BriefingCard />
      </div>

      <div
        className={`grid grid-cols-1 gap-4 md:grid-cols-2 ${semester ? "" : "xl:grid-cols-[300px_minmax(0,1fr)_300px]"} xl:gap-5`}
      >
        {!semester && (
          <aside className="order-2 xl:order-1" aria-label="빠른 실행">
            <ActionPanel reviewCount={reviewCount} onNew={(k) => openNew(k)} />
          </aside>
        )}

        {/* 캘린더 = 대시보드의 본판 — 겹테(바깥 모래빛 쟁반 + 안쪽 종이)는 이 판 하나에만 쓴다. 학기 보기는 좌우 패널 없이 전체 폭 (C1-S02) */}
        <section className={`bezel order-1 min-w-0 md:col-span-2 ${semester ? "" : "xl:order-2 xl:col-span-1"}`} aria-label="캘린더">
          <div className="bezel-core min-w-0 p-3 md:p-4">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <Tabs items={FILTER_ITEMS} value={filter} onChange={(f) => setFilter(f)} label="캘린더 필터" variant="line" size="sm" className="flex-1" />
              {semester && (
                <button type="button" className="btn btn-sm" onClick={() => setView("month")}>
                  <SidebarSimpleIcon aria-hidden />
                  패널 펼치기
                </button>
              )}
            </div>
            {conflicts > 0 && (
              <Banner
                tone="warn"
                className="mb-3"
                action={
                  <button type="button" className="btn btn-sm" onClick={() => navigateQuery({ place: "preview" }, "push")}>
                    재배치 제안 보기
                  </button>
                }
              >
                학습 블록 <b className="num">{conflicts}</b>개가 수업·일정과 겹치거나 더 필요 없습니다
              </Banner>
            )}
            {error && events.length === 0 ? (
              <ErrorPanel message="캘린더를 불러오지 못했습니다" onRetry={refresh} />
            ) : loading ? (
              <CalendarSkeleton />
            ) : (
              <CalendarView
                events={calEvents}
                view={view}
                initialDate={dateOf(dateParam, spans)}
                spans={spans}
                onViewChange={(v) => setView(v)}
                onDateChange={(key) => navigateQuery({ date: key }, "replace")}
                onNew={() => openNew(filter === "todo" ? "todo" : "event")}
                onSelectRange={(s, e, allDay) => {
                  if (allDay) {
                    const last = addDays(e, -1);
                    openNew(filter === "todo" ? "todo" : "event", toDateStr(s), last > s ? toDateStr(last) : undefined, true);
                  } else openNew(filter === "todo" ? "todo" : "event", toLocalIso(s), toLocalIso(e));
                }}
                onEventClick={(id) => navigateQuery({ event: id }, "push")}
                onLockedMove={(id) =>
                  toast(id.startsWith("pb:") ? "완료한 학습 블록은 옮길 수 없습니다 — 상세에서 완료를 풀면 옮길 수 있습니다" : "e클래스·학사·수업 시간표에서 온 일정은 옮길 수 없습니다")
                }
                onEventMove={async (id, s, e, allDay, revert) => {
                  if (id.startsWith("pb:")) {
                    // 학습 블록(F8) — 옮기면 고정되어 다시 배치해도 그 자리에 있다 (F8-R30)
                    if (allDay || !e) {
                      revert();
                      toast("학습 블록은 시간 칸에만 놓을 수 있습니다");
                      return;
                    }
                    try {
                      const cur = events.find((x) => x.id === id)?.extendedProps;
                      const wasAuto = cur?.kind === "study" && cur.auto;
                      await api.patchStudyBlock(id, { start: toLocalIso(s), end: toLocalIso(e) });
                      await refresh();
                      toast(wasAuto ? "이 블록은 이제 고정됩니다 — 다시 배치해도 이 자리에 있습니다" : "옮겼습니다", { tone: "success" });
                    } catch (err) {
                      revert();
                      toast(`옮기지 못했습니다: ${err instanceof Error ? err.message : String(err)}`, { tone: "error" });
                    }
                    return;
                  }
                  try {
                    await api.updateEvent(id, {
                      start: allDay ? toDateStr(s) : toLocalIso(s),
                      end: e ? (allDay ? toDateStr(e) : toLocalIso(e)) : null,
                      all_day: allDay,
                    });
                    await refresh();
                  } catch (err) {
                    revert();
                    toast(`옮기지 못했습니다: ${err instanceof Error ? err.message : String(err)}`, { tone: "error" });
                  }
                }}
              />
            )}
          </div>
        </section>

        {!semester && (
          // 캘린더보다 짧은 단이라, 캘린더를 내려 보는 동안 할 일이 따라온다
          <aside className="order-3 flex flex-col gap-4 xl:sticky xl:top-[var(--header-h)] xl:self-start" aria-label="할 일">
            <TopPriority />
            <TodoPanel onNewTodo={() => openNew("todo")} />
          </aside>
        )}
      </div>

      <div className="mt-8">
        <FeatureTiles />
      </div>

      <footer className="mt-10 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-border pt-5 text-[12px] text-faint">
        <TopicLink topic={null} className="font-semibold text-primary hover:underline">
          사용 설명서
        </TopicLink>
        <span>
          단축키 <kbd className="rounded border border-border px-1">?</kbd>
        </span>
        <span>로그인 정보와 강의자료는 이 PC 밖으로 나가지 않습니다.</span>
      </footer>

      <EventDetailHost />
      <PlacementPreview />
      <EventForm
        open={!!draft}
        mode="create"
        draft={draft ?? { title: "", start: new Date(0), end: null, allDay: false, category: "personal", memo: "", isTodo: false, done: false }}
        categories={status?.categories ?? DEFAULT_CATEGORIES}
        onClose={() => closeQuery(["new", "start", "end", "allDay"])}
        onSave={async (input: UserEventInput) => {
          await api.createEvent(input);
          closeQuery(["new", "start", "end", "allDay"]);
          await refresh();
          toast(input.is_todo ? "할 일을 추가했습니다" : "일정을 추가했습니다", { tone: "success" });
        }}
      />
    </main>
  );
}
