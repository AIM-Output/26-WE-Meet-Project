"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import FullCalendar, {
  type CalendarRef,
  type DateSelectInfo,
  type DatesSetInfo,
  type EventClickInfo,
  type EventDisplayInfo,
  type EventDropInfo,
  type EventInput,
  type EventResizeDoneInfo,
} from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/react/daygrid";
import timeGridPlugin from "@fullcalendar/react/timegrid";
import listPlugin from "@fullcalendar/react/list";
import multiMonthPlugin from "@fullcalendar/react/multimonth";
import interactionPlugin from "@fullcalendar/react/interaction";
import breezyTheme from "@fullcalendar/react/themes/breezy";
import koLocale from "@fullcalendar/react/locales/ko";
import { CaretLeftIcon, CaretRightIcon, CheckIcon, CheckSquareIcon, KeyboardIcon, SquareIcon, WarningIcon } from "@/components/ui/icons";
import { CategoryIcon, labelMark, markOf } from "@/components/ui/CategoryIcon";
import { Tabs } from "@/components/ui/Tabs";
import { Modal } from "@/components/ui/Modal";
import TopicLink from "@/components/guide/TopicLink";
import type { AcademicProps, CalEvent, ClassProps, DeadlineProps, ExamProps, StudyProps, UserProps } from "@/lib/types";
import { typeMeta } from "@/lib/academic";
import { ATT_LABEL } from "@/lib/attendance";
import { TASK_LABEL } from "@/lib/placement";
import { spanOf, type TermSpan } from "@/lib/term";
import { daysUntil, deadlineDay, parseLocal, toDateStr } from "@/lib/dates";

// C1 서비스 캘린더 — 월·주·목록·학기 뷰 (Frontend-Route 4절). FullCalendar 7 은 클래스명이 해시라
// 테마 변수(--fc-breezy-*)와 eventContent/className 훅으로만 스타일한다.

export type CalView = "month" | "week" | "list" | "semester";
const FC_VIEW: Record<CalView, string> = { month: "dayGridMonth", week: "timeGridWeek", list: "listWeek", semester: "semester" };
const VIEW_ITEMS: { key: CalView; label: string }[] = [
  { key: "month", label: "월" },
  { key: "week", label: "주" },
  { key: "list", label: "목록" },
  { key: "semester", label: "학기" },
];

/** 학기 보기 — 그날이 들어 있는 학기의 달들을 한 화면에. 달 수가 학기마다 다르다(2학기 넉 달 · 겨울 석 달). 학기를 못 받았으면 넉 달씩.
 *  달마다 여섯 줄을 깔아 나란한 달의 높이를 맞추고, 옆 달 날짜는 비워 같은 일정이 두 번 보이지 않게 한다. 칸 높이는 일정 두세 개가 들어가는 만큼 */
function semesterView(spans: TermSpan[]) {
  const base = { type: "multiMonth", multiMonthMaxColumns: 2, aspectRatio: 1.05, fixedWeekCount: true, showNonCurrentDates: false };
  if (!spans.length) return { ...base, duration: { months: 4 } };
  return {
    ...base,
    visibleRange: (day: Date) => {
      const s = spanOf(spans, toDateStr(day))!;
      const [year, month] = s.to.split("-").map(Number);
      return { start: `${s.from}-01`, end: toDateStr(new Date(year, month, 1)) }; // 끝은 마지막 달의 다음 달 1일(그날은 빠진다)
    },
  };
}

type Extended = DeadlineProps | UserProps | AcademicProps | ClassProps | ExamProps | StudyProps;

function deadlineInput(ev: CalEvent, now: Date): EventInput {
  const p = ev.extendedProps as DeadlineProps;
  const done = p.submitted || p.userDone;
  const overdue = !done && parseLocal(p.due) < now;
  return {
    id: ev.id,
    title: ev.title,
    start: ev.start,
    end: ev.end ?? undefined,
    allDay: ev.allDay,
    editable: false,
    color: overdue ? "var(--danger)" : p.courseColor,
    className: ["ev-deadline", done ? "ev-done" : ""].join(" "),
    extendedProps: p,
  };
}

function userInput(ev: CalEvent): EventInput {
  const p = ev.extendedProps as UserProps;
  return {
    id: ev.id,
    title: ev.title,
    start: ev.start,
    end: ev.end ?? undefined,
    allDay: ev.allDay,
    editable: ev.editable,
    color: p.isTodo ? "var(--accent-text)" : p.color,
    className: [p.isTodo ? "ev-todo" : "ev-user", p.isTodo && p.done ? "ev-done" : ""].join(" "),
    extendedProps: p,
  };
}

/** 학사 일정(F1) — 원천이 만든 일정이라 옮길 수 없다(D6). 종일 일정의 end 는 이미 exclusive 로 온다. */
function academicInput(ev: CalEvent): EventInput {
  const p = ev.extendedProps as AcademicProps;
  return {
    id: ev.id,
    title: ev.title,
    start: ev.start,
    end: ev.end ?? undefined,
    allDay: ev.allDay,
    editable: false,
    color: typeMeta(p.type).color,
    className: "ev-academic",
    extendedProps: p,
  };
}

/** 시험(F5, C1 kind=exam) — 학습 블록과 구분되는 빨강 + 시험지(발표·퀴즈는 각자의 그림). 옮길 수 없다(원천은 공지·수기). */
function examInput(ev: CalEvent, over = ""): EventInput {
  const p = ev.extendedProps as ExamProps;
  return {
    id: ev.id,
    title: ev.title,
    start: ev.start,
    end: ev.end ?? undefined,
    allDay: ev.allDay,
    editable: false,
    color: p.color,
    // 확인 필요·임의 일정은 점선 — 아직 확정이 아니다 (색만으로 구분하지 않게 태그도 붙인다)
    className: ["ev-exam", p.needsReview || p.isAuto ? "ev-review" : "", over].join(" "),
    extendedProps: p,
  };
}

/** 수업 회차(F3, C1 kind=class) — 과목 색을 연하게 깐 배경 블록. 교시 대응표로 계산된 시각에 그려진다(8-6).
 *  결석으로 찍힌 회차는 빨강 테두리, 휴강은 흐리게+취소선. 옮길 수 없다(시간표가 원본). */
function classInput(ev: CalEvent, under = ""): EventInput {
  const p = ev.extendedProps as ClassProps;
  return {
    id: ev.id,
    title: ev.title,
    start: ev.start,
    end: ev.end ?? undefined,
    allDay: false,
    editable: false,
    color: `${p.color}80`, // FullCalendar 7 은 color · contrastColor 만 받는다 — 8자리 hex 로 반만 (테마가 20% 로 한 번 더 옅게 깐다)
    contrastColor: "var(--text)",
    className: ["ev-class", p.state === "canceled" ? "ev-done" : "", p.attendance === "absent" ? "ev-absent" : "", under].join(" "),
    extendedProps: p,
  };
}

/** 같은 과목의 시험과 수업이 겹친 것 — 시험을 앞에(ev-over), 수업을 뒤에(ev-under) 그린다. 다른 과목과 겹치면 나란히 둔다 */
function examOverClass(events: CalEvent[]): Map<string, "ev-over" | "ev-under"> {
  const out = new Map<string, "ev-over" | "ev-under">();
  const exams = events.filter((e) => e.extendedProps.kind === "exam" && !e.allDay && e.end);
  for (const c of events) {
    if (c.extendedProps.kind !== "class" || !c.end) continue;
    const { courseId } = c.extendedProps;
    const [from, to] = [parseLocal(c.start), parseLocal(c.end)];
    for (const x of exams) {
      if ((x.extendedProps as ExamProps).courseId !== courseId || parseLocal(x.start) >= to || parseLocal(x.end!) <= from) continue;
      out.set(x.id, "ev-over").set(c.id, "ev-under");
    }
  }
  return out;
}

/** 학습 블록(F8, C1 kind=study) — 연두. 끌어 옮기면 고정된다(placedBy=user, `자동` 칩이 사라짐). 완료는 흐리게+취소선 */
function studyInput(ev: CalEvent): EventInput {
  const p = ev.extendedProps as StudyProps;
  return {
    id: ev.id,
    title: ev.title,
    start: ev.start,
    end: ev.end ?? undefined,
    allDay: false,
    editable: ev.editable,
    color: "var(--study)",
    className: ["ev-study", p.done ? "ev-done" : "", p.conflict ? "ev-conflict" : ""].join(" "),
    extendedProps: p,
  };
}

/** 칸 하나 — 그림 · 제목 · 시각 · 꼬리표. 월·학기는 한 칸, 주는 세로로 선 칸, 목록은 한 줄이다.
 *  좁아지면 시각과 꼬리표가 먼저 빠지고 그림과 제목은 늘 남는다(globals.css .fc-ev). 빠진 것은 마우스를 올리면 나온다 */
function Ev({
  info,
  icon,
  hint,
  time = info.timeText,
  tag,
  style,
}: {
  info: EventDisplayInfo;
  icon: React.ReactNode;
  hint: string;
  time?: string;
  tag?: React.ReactNode;
  style?: React.CSSProperties;
}) {
  const type = info.view.type;
  const shape = type.startsWith("list")
    ? "fc-ev-line"
    : type === "semester"
      ? "fc-ev-mini"
      : type.startsWith("timeGrid") && !info.event.allDay
        ? `fc-ev-col ${info.isShort ? "fc-ev-short" : ""}`
        : "";
  const [from, until] = time.split(/\s*~\s*/);
  return (
    <div className="fc-ev-box" title={hint}>
      <div className={`fc-ev ${shape}`} style={style}>
        <span className="fc-ev-main">
          {icon}
          <span className="fc-ev-title">{info.event.title}</span>
        </span>
        {from && (
          <span className="fc-ev-time">
            {from}
            {until && <span className="fc-ev-until"> ~ {until}</span>}
          </span>
        )}
        {tag && <span className="fc-ev-tag">{tag}</span>}
      </div>
    </div>
  );
}

const DONE = <CheckIcon aria-label="완료" />;

function EventContent({ info }: { info: EventDisplayInfo }) {
  const p = info.event.extendedProps as Extended;
  if (p.kind === "class") {
    const tag =
      p.state === "canceled"
        ? p.autoCancel?.kind === "end"
          ? "종강"
          : p.cancelSource && p.cancelSource !== "user"
            ? "휴강·자동"
            : "휴강"
        : p.attendance
          ? ATT_LABEL[p.attendance]
          : p.sessionKind === "makeup"
            ? "보강"
            : "";
    return (
      <Ev
        info={info}
        icon={<CategoryIcon of={p.state === "canceled" ? "day.canceled" : "day.class"} look="solid" />}
        tag={tag}
        style={{ "--ev-course": p.color } as React.CSSProperties}
        hint={`수업 · ${info.event.title} ${p.periodsText}${p.room ? ` · ${p.room}` : ""}${p.sessionKind === "makeup" ? " · 보강" : ""}${
          p.state === "canceled" ? ` · 휴강${p.autoCancel ? ` (${p.autoCancel.reason ?? ""})` : ""}` : p.attendance ? ` · ${ATT_LABEL[p.attendance]}` : ""
        }`}
      />
    );
  }
  if (p.kind === "study") {
    return (
      <Ev
        info={info}
        icon={p.conflict ? <WarningIcon weight="fill" aria-label="충돌" /> : <CategoryIcon of="day.study" look="solid" />}
        tag={p.conflict ? "겹침" : p.done ? DONE : p.auto ? "자동" : null}
        hint={`공강 ${TASK_LABEL[p.taskType] ?? "학습"} · ${info.event.title} · ${p.reason}${p.auto ? " · 자동 배치" : " · 고정"}${p.conflict ? ` · 겹침: ${p.conflict}` : ""}`}
      />
    );
  }
  if (p.kind === "deadline") {
    const d = daysUntil(deadlineDay(parseLocal(p.due)));
    const tag = p.submitted || p.userDone ? DONE : d < 0 ? "지남" : d === 0 ? "오늘" : `D-${d}`;
    // 기간이 없는 마감은 '마감 시각에서 끝나는 30분 칸'으로 온다(F6 to_event) — 칸의 시작이 아니라 마감 시각을 적는다.
    // 자정 마감은 전날 23:30~24:00 칸이라 '24:00' 으로
    const midnight = !info.event.allDay && /T00:00(:00)?$/.test(p.due) && info.event.startStr.slice(0, 10) !== p.due.slice(0, 10);
    const { start, end } = info.event;
    const point = !!start && !!end && end.getTime() - start.getTime() <= 30 * 60_000;
    const timeText = !info.timeText ? info.timeText : midnight ? "24:00" : point ? p.due.slice(11, 16) : info.timeText;
    return (
      <Ev
        info={info}
        icon={<CategoryIcon of={labelMark(p.type, "eclass.assignment")} look="solid" />}
        time={timeText}
        tag={tag}
        hint={`${p.type} 마감 · ${p.courseShort} · ${info.event.title}${timeText ? ` · ${timeText}` : ""}${p.status ? ` · ${p.status}` : ""}`}
      />
    );
  }
  if (p.kind === "exam") {
    return (
      <Ev
        info={info}
        icon={<CategoryIcon of={markOf("exam", p.type, "exam.etc")} look="solid" />}
        tag={p.needsReview ? "확인" : p.isAuto ? "임의" : p.dday >= 0 ? `D-${p.dday}` : "지남"}
        hint={`시험 · ${p.typeLabel} · ${info.event.title}${info.timeText ? ` · ${info.timeText}` : ""}${p.place ? ` · ${p.place}` : ""}${p.timeUnknown ? " · 시각 미정" : ""}${
          p.needsReview ? " · 확인 필요" : ""
        }${p.isAuto ? " · 임의 일정(공지가 나오면 바뀜)" : ""}`}
      />
    );
  }
  if (p.kind === "academic") {
    return (
      <Ev
        info={info}
        icon={<CategoryIcon of={markOf("academic", p.type, "academic.etc")} look="solid" />}
        tag={p.changed ? "변경" : null}
        hint={`학사 · ${p.typeLabel} · ${info.event.title}${p.endTime ? ` (${p.endTime} 마감)` : ""}${p.changed ? " · 날짜 변경됨" : ""}`}
      />
    );
  }
  return (
    <Ev
      info={info}
      icon={
        p.isTodo ? (
          p.done ? <CheckSquareIcon weight="fill" aria-label="완료" /> : <SquareIcon aria-label="할 일" />
        ) : (
          <CategoryIcon of={markOf("event", p.category, "event.etc")} look="solid" />
        )
      }
      hint={`${p.isTodo ? "할 일" : p.categoryLabel} · ${info.event.title}${info.timeText ? ` · ${info.timeText}` : ""}`}
    />
  );
}

export interface CalendarViewProps {
  events: CalEvent[];
  view: CalView;
  initialDate?: string;
  spans: TermSpan[]; // 학기 보기의 칸 (서버가 정한다)
  onViewChange: (v: CalView) => void;
  onDateChange: (key: string | null) => void; // 달·날·학기 열쇠. 오늘이 든 기간이면 null
  onSelectRange: (start: Date, end: Date, allDay: boolean) => void;
  onEventClick: (id: string) => void;
  onEventMove: (id: string, start: Date, end: Date | null, allDay: boolean, revert: () => void) => void;
  onLockedMove: (id: string) => void;
  onNew: () => void;
}

export default function CalendarView(props: CalendarViewProps) {
  const { events, view, initialDate, onViewChange, onDateChange, onSelectRange, onEventClick, onEventMove, onLockedMove, onNew } = props;
  const ref = useRef<CalendarRef>(null);
  const [title, setTitle] = useState("");
  const [shown, setShown] = useState<string | null>(null); // 학기 보기에서 보고 있는 학기
  const [help, setHelp] = useState(false);

  const inputs = useMemo(() => {
    const now = new Date();
    const layer = examOverClass(events);
    return events.map((e) =>
      e.extendedProps.kind === "deadline"
        ? deadlineInput(e, now)
        : e.extendedProps.kind === "academic"
          ? academicInput(e)
          : e.extendedProps.kind === "class"
            ? classInput(e, layer.get(e.id))
            : e.extendedProps.kind === "exam"
              ? examInput(e, layer.get(e.id))
              : e.extendedProps.kind === "study"
                ? studyInput(e)
                : userInput(e),
    );
  }, [events]);

  const api = () => ref.current?.getApi();

  // 상태를 새로 받을 때마다 목록이 새 배열로 온다 — 내용이 같으면 그대로 둬야 캘린더가 다시 그려지지 않는다
  const spanKey = JSON.stringify(props.spans);
  const spans = useMemo<TermSpan[]>(() => JSON.parse(spanKey), [spanKey]);
  const views = useMemo(() => ({ semester: semesterView(spans) }), [spans]);
  const at = view === "semester" ? spans.findIndex((s) => s.id === shown) : -1;

  /** 이전·다음 — 학기 보기는 달 수가 제각각이라 옆 학기로 바로 간다 */
  const move = useCallback(
    (step: -1 | 1) => {
      const a = ref.current?.getApi();
      if (!a) return;
      if (at >= 0) {
        if (spans[at + step]) a.gotoDate(spans[at + step].since);
      } else if (step < 0) a.prev();
      else a.next();
    },
    [at, spans],
  );

  // URL 의 view 가 바뀌면 캘린더도 바꾼다
  useEffect(() => {
    const a = api();
    if (a && a.view.type !== FC_VIEW[view]) a.changeView(FC_VIEW[view]);
  }, [view]);

  /** 보기 고르기 — 날짜 숫자를 누르면 탭에 없는 하루 보기로 들어가 view 는 그대로다. 같은 탭을 다시 눌러도 돌아오게 직접 바꾼다 */
  const open = useCallback(
    (v: CalView) => {
      if (v === view) ref.current?.getApi().changeView(FC_VIEW[v]);
      else onViewChange(v);
    },
    [view, onViewChange],
  );

  // 키보드 (4-7): T 오늘 · ←→ 이동 · M W L S 뷰 · N 새 일정 · ? 도움말. 입력창·모달에서는 잡지 않는다.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (t.closest("input, textarea, select, [contenteditable=true], [role=tablist]")) return;
      if (document.querySelector("[data-modal-panel]")) return;
      const k = e.key.toLowerCase();
      const map: Record<string, () => void> = {
        t: () => api()?.today(),
        arrowleft: () => move(-1),
        arrowright: () => move(1),
        m: () => open("month"),
        w: () => open("week"),
        l: () => open("list"),
        s: () => open("semester"),
        n: onNew,
        "?": () => setHelp(true),
      };
      const fn = map[k];
      if (fn) {
        e.preventDefault();
        fn();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [move, open, onNew]);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="flex items-center gap-1">
          <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => move(-1)} disabled={at === 0} aria-label={at >= 0 ? "이전 학기" : "이전 기간"}>
            <CaretLeftIcon aria-hidden />
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-icon btn-sm"
            onClick={() => move(1)}
            disabled={at >= 0 && at === spans.length - 1}
            aria-label={at >= 0 ? "다음 학기" : "다음 기간"}
          >
            <CaretRightIcon aria-hidden />
          </button>
          <h3 className="num min-w-[112px] px-1 text-[17px] font-bold tracking-tight" aria-live="polite">
            {title}
          </h3>
          <button type="button" className="btn btn-sm ml-1" onClick={() => api()?.today()}>
            오늘
          </button>
        </div>
        <div className="ml-auto flex items-center gap-1">
          <Tabs items={VIEW_ITEMS} value={view} onChange={open} label="캘린더 보기" variant="pill" size="sm" />
          <button type="button" className="btn btn-ghost btn-icon btn-sm hidden md:inline-flex" onClick={() => setHelp(true)} aria-label="단축키 도움말">
            <KeyboardIcon aria-hidden />
          </button>
        </div>
      </div>

      <FullCalendar
        ref={ref}
        plugins={[dayGridPlugin, timeGridPlugin, listPlugin, multiMonthPlugin, interactionPlugin, breezyTheme]}
        locale={koLocale}
        initialView={FC_VIEW[view]}
        initialDate={initialDate}
        views={views}
        headerToolbar={false}
        datesSet={(info: DatesSetInfo) => {
          const { type, currentStart, currentEnd } = info.view;
          const first = toDateStr(currentStart);
          const today = toDateStr(new Date());
          const span = type === "semester" ? spans.find((s) => s.from === first.slice(0, 7)) : undefined;
          setTitle(span?.label ?? info.view.title);
          setShown(span?.id ?? null);
          const now = span ? span === spanOf(spans, today) : first <= today && today < toDateStr(currentEnd); // 12월은 두 학기 칸에 다 있다
          onDateChange(now ? null : (span?.id ?? (type === "dayGridMonth" || type === "semester" ? first.slice(0, 7) : first)));
          // 학기 보기에서 달 이름을 누르면 캘린더가 스스로 월 보기로 간다 — 위쪽 탭도 따라가게 한다
          const opened = VIEW_ITEMS.find((v) => FC_VIEW[v.key] === type)?.key;
          if (opened && opened !== view) onViewChange(opened);
        }}
        height="auto"
        aspectRatio={1.35}
        events={inputs}
        eventDisplay="block"
        eventTimeFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
        eventContent={(info) => <EventContent info={info} />}
        viewClass="fc-view"
        blockEventInnerClass="fc-flush"
        listDaysClass="fc-list-days"
        listItemEventBeforeClass="fc-list-dot"
        rowMoreLinkClass="fc-more"
        popoverClass="fc-pop"
        dayCellTopClass="fc-top-right"
        dayCellTopInnerClass={(info) => (info.isToday ? "fc-today" : "")}
        dayCellTopContent={(info) => (
          <span className={`fc-daynum ${info.isOther ? "fc-daynum-other" : ""}`}>
            {/* 학기 보기는 달마다 이름이 따로 있어 '12월 1일'까지 쓰지 않는다 — 좁은 칸에서 옆 날짜와 겹친다 */}
            {info.date.getDate() === 1 && !info.isToday && view !== "semester" ? `${info.date.getMonth() + 1}월 1일` : info.date.getDate()}
          </span>
        )}
        dayCellClass={(info) => (info.dow === 0 || info.dow === 6 ? "fc-weekend" : "")}
        dayHeaderContent={(info) => <span className={`fc-dayhead ${info.isToday && !info.inPopover ? "fc-dayhead-today" : ""}`}>{info.text}</span>}
        dayMaxEvents={3}
        moreLinkText={(n) => `+${n}개 더`}
        noEventsText="일정이 없습니다"
        nowIndicator
        navLinks
        selectable
        selectMirror
        unselectAuto
        editable
        slotMinTime="07:00:00"
        slotMaxTime="24:00:00"
        scrollTime="08:00:00"
        slotDuration="00:30:00"
        select={(info: DateSelectInfo) => {
          onSelectRange(info.start, info.end, info.allDay);
          api()?.unselect();
        }}
        eventClick={(info: EventClickInfo) => {
          info.jsEvent.preventDefault();
          const p = info.event.extendedProps as Extended;
          onEventClick(p.kind === "academic" ? p.refId : info.event.id);
        }}
        eventDrop={(info: EventDropInfo) => {
          if (!info.event.startEditable) {
            info.revert();
            onLockedMove(info.event.id);
            return;
          }
          onEventMove(info.event.id, info.event.start as Date, info.event.end, info.event.allDay, info.revert);
        }}
        eventResize={(info: EventResizeDoneInfo) =>
          onEventMove(info.event.id, info.event.start as Date, info.event.end, info.event.allDay, info.revert)
        }
      />

      <Modal open={help} onClose={() => setHelp(false)} title="캘린더 단축키" size="sm">
        <dl className="grid grid-cols-[88px_1fr] gap-y-2 pt-2 text-[14px]">
          {[
            ["T", "오늘로"],
            ["← →", "이전·다음 기간"],
            ["M W L S", "월·주·목록·학기 보기"],
            ["N", "새 일정"],
            ["Esc", "창 닫기"],
            ["?", "이 도움말"],
          ].map(([k, v]) => (
            <div key={k} className="contents">
              <dt>
                <kbd className="num rounded-md border border-border bg-surface-2 px-1.5 py-0.5 text-[12px] font-bold">{k}</kbd>
              </dt>
              <dd className="text-muted">{v}</dd>
            </div>
          ))}
        </dl>
        <p className="hint mt-4">입력창에 글자를 쓰는 중에는 단축키가 동작하지 않습니다.</p>
        <TopicLink topic="calendar" className="mt-2 inline-block text-[13px] font-semibold text-primary hover:underline">
          캘린더 사용법
        </TopicLink>
      </Modal>
    </div>
  );
}
