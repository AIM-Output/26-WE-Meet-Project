"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { ArrowSquareOutIcon, CheckSquareIcon, SlidersHorizontalIcon } from "@/components/ui/icons";
import { CategoryIcon, labelMark } from "@/components/ui/CategoryIcon";
import { Page, PageHeader, Group } from "@/components/ui/Layout";
import { Tabs } from "@/components/ui/Tabs";
import { Banner, EmptyState, ErrorPanel, SkeletonList } from "@/components/ui/Feedback";
import { Chip, CourseChip, DdayChip, StatusBadge } from "@/components/ui/Chip";
import { ProgressBar } from "@/components/ui/Progress";
import { EventDetailHost } from "@/components/events/EventDetailHost";
import { EclassSyncBanner, SyncedAt } from "@/components/assignments/EclassSyncBanner";
import { EclassNav } from "@/components/assignments/EclassNav";
import { PrioritySettingsModal } from "@/components/assignments/PrioritySettingsModal";
import { CarryChip, CarryNote, PastTermBanner, TermEmpty, TermSelect } from "@/components/term/TermParts";
import { useAppData } from "@/components/app/AppData";
import { useAssignments, useTermAssignments } from "@/lib/useAssignments";
import { useTerm, useTermLine, useTermParam } from "@/lib/useTerm";
import { closeQuery, navigateQuery, useQueryParam, useQueryValue } from "@/lib/useQueryState";
import { ESTIMATE_OPTIONS, GROUP_META, GROUP_ORDER, isOpen, isOverdue, sortByPriority, type Assignment, type PriorityGroup, type TodayBudget } from "@/lib/priority";
import { daysUntil, deadlineDay, fmtDeadline, fmtHours, parseLocal } from "@/lib/dates";

// /assignments — 과제·동영상 (F6) + 우선순위 그룹 (F7). Frontend-Route 11-3 · 12-1.
// 그룹·순서·이유 한 줄·오늘 남은 시간은 서버(F7, GET /api/priority)가 계산한 값을 그대로 그린다.
// 기본은 지금 학기(+ 아직 안 낸 지난 학기 과제). 지난 학기(?semester=)는 기록이라 순위 없이 마감 순으로 보여 준다 (F6-R62·R64).

const TABS = ["open", "done", "past"] as const;
const SORTS = ["priority", "due", "course"] as const;
type Tab = (typeof TABS)[number];
type Sort = (typeof SORTS)[number];

const GROUP_DOT: Record<PriorityGroup, string> = {
  overdue: "var(--danger)",
  now: "var(--accent)",
  week: "var(--border-strong)",
  later: "var(--border-strong)",
  nodue: "var(--border)",
};

const byDue = (a: Assignment, b: Assignment) => (a.due?.getTime() ?? Infinity) - (b.due?.getTime() ?? Infinity);

function EstimatePicker({ a, onChange }: { a: Assignment; onChange: (h: number | null) => void }) {
  const [custom, setCustom] = useState(false);
  const preset = a.estimate !== null && (ESTIMATE_OPTIONS as readonly number[]).includes(a.estimate);
  const commit = (v: string) => {
    setCustom(false);
    const n = Number(v);
    if (v.trim() && !isNaN(n) && n > 0) onChange(n);
  };
  return (
    <span className="flex items-center gap-1.5">
      <label className="sr-only" htmlFor={`est-${a.id}`}>
        {a.title} 예상 소요시간
      </label>
      {custom ? (
        <input
          id={`est-${a.id}`}
          type="number"
          min={0.25}
          step={0.25}
          autoFocus
          defaultValue={a.estimate ?? undefined}
          className="field field-sm w-[92px]"
          onBlur={(e) => commit(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") commit((e.target as HTMLInputElement).value);
            if (e.key === "Escape") setCustom(false);
          }}
        />
      ) : (
        <select
          id={`est-${a.id}`}
          className="field field-sm w-[92px]"
          value={preset ? String(a.estimate) : "current"}
          onChange={(e) => {
            if (e.target.value === "custom") setCustom(true);
            else if (e.target.value === "default") onChange(null);
            else if (e.target.value !== "current") onChange(Number(e.target.value));
          }}
        >
          {!preset && <option value="current">{a.estimate === null ? "기본" : fmtHours(a.estimate)}</option>}
          {ESTIMATE_OPTIONS.map((h) => (
            <option key={h} value={h}>
              {fmtHours(h)}
            </option>
          ))}
          <option value="custom">직접 입력…</option>
          {a.estimateSource === "user" && <option value="default">기본값으로</option>}
        </select>
      )}
      {a.estimateSource === "user" && (
        <Chip tone="primary" square>
          직접 입력
        </Chip>
      )}
    </span>
  );
}

function AssignmentRow({
  a,
  now,
  color,
  setUserDone,
  setEstimate,
  record,
}: {
  a: Assignment;
  now: Date;
  color?: string;
  record?: boolean; // 지난 학기 기록 — 순위를 안 매기므로 소요시간을 묻지 않는다
  setUserDone: (id: string, v: boolean) => void;
  setEstimate: (id: string, h: number | null) => void;
}) {
  const dueText = a.due ? fmtDeadline(a.due, now) : "마감 없음";
  const why = isOpen(a) ? a.reason : ""; // 이유를 적는 줄에서만 마감을 오른쪽에 따로 둔다 — 아니면 같은 날짜가 두 번 나온다
  const title = (
    <>
      <span className="flex min-w-0 items-center gap-2">
        <span className="truncate text-[15px] font-semibold">{a.title}</span>
        <Chip square className="flex-none">
          {a.kindLabel}
        </Chip>
        <CarryChip p={a.p} />
        {a.p.changed && isOpen(a) && (
          <Chip tone="accent" square className="flex-none" title={a.p.changed.before ? `이전 마감 ${fmtDeadline(parseLocal(a.p.changed.before), now)}` : undefined}>
            변경됨
          </Chip>
        )}
        {a.p.isNew && isOpen(a) && (
          <Chip tone="primary" square className="flex-none">
            새 과제
          </Chip>
        )}
      </span>
      <span className="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-2 text-[13px]">
        <CourseChip name={a.p.courseShort} color={color ?? a.p.courseColor} />
        <span className="text-faint">·</span>
        {/* 이유 한 줄 — 왜 이 자리에 있는지를 항상 적는다 (F7-S03) */}
        {why ? <span className="text-muted">{why}</span> : <span className="num text-muted">{dueText}</span>}
      </span>
    </>
  );
  return (
    <motion.li layout="position" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="border-b border-border last:border-b-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-3 transition-colors hover:bg-surface-2 md:flex-nowrap md:px-4">
        {/* 끝낸 과제에는 D-day 가 없다 — 끝낸 표시는 오른쪽 '제출 완료'·'내가 체크함' 하나로 */}
        {isOpen(a) && (
          <span className="w-12 flex-none">
            {a.due ? (
              <DdayChip date={deadlineDay(a.due)} now={now} />
            ) : (
              <Chip square title="마감이 없는 과제 — 순위 계산에서 빠집니다">
                없음
              </Chip>
            )}
          </span>
        )}
        <CategoryIcon of={labelMark(a.kindLabel, "eclass.assignment")} quiet={!isOpen(a)} className="size-7" />
        {a.due ? (
          <button type="button" className="min-w-0 flex-1 basis-[50%] text-left" onClick={() => navigateQuery({ event: a.id }, "push")}>
            {title}
          </button>
        ) : (
          // 마감 없는 과제는 캘린더에 없어 상세 모달이 없다 — e클래스로 바로 간다
          <a href={a.p.url || undefined} target="_blank" rel="noreferrer" className="min-w-0 flex-1 basis-[50%] text-left">
            {title}
          </a>
        )}
        <span className="flex flex-none items-center gap-2 max-md:w-full max-md:justify-end">
          {why && <span className="num hidden text-[13px] text-muted lg:inline">{dueText}</span>}
          {!a.due && a.p.url && <ArrowSquareOutIcon className="size-3.5 text-faint" aria-hidden />}
          {a.submitted ? (
            <StatusBadge tone="ok">{a.p.status || (a.kindLabel === "동영상" ? "시청 완료" : "제출 완료")}</StatusBadge>
          ) : a.userDone ? (
            <button type="button" onClick={() => setUserDone(a.id, false)} title="누르면 체크를 풉니다" className="rounded-full">
              <Chip tone="ok" dashed icon={<CheckSquareIcon aria-hidden />}>
                내가 체크함
              </Chip>
            </button>
          ) : record ? (
            <StatusBadge tone="neutral">{a.kindLabel === "동영상" ? "미시청" : "미제출"}</StatusBadge>
          ) : (
            <EstimatePicker a={a} onChange={(h) => setEstimate(a.id, h)} />
          )}
        </span>
      </div>
    </motion.li>
  );
}

/** 오늘 남은 시간 막대 (F7-S05) — 필요 시간이 넘치면 빨강 */
function TodayBar({ today, need }: { today: TodayBudget; need: number }) {
  const left = today.leftHours;
  const over = need > left;
  const detail = [
    `취침 ${today.bedTime}까지 ${fmtHours(today.untilBedHours)}`,
    today.busyHours ? `수업·일정 ${fmtHours(today.busyHours)}` : null,
    today.studyHours ? `공부 ${fmtHours(today.studyHours)}` : null,
  ]
    .filter(Boolean)
    .join(" − ");
  return (
    <div className="mb-3 rounded-xl border border-border bg-surface px-4 py-3">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-[13px]">
        <span className={over ? "font-semibold text-danger-text" : "text-muted"}>
          오늘 남은 <b className="num">{fmtHours(left)}</b> 중 <b className="num">{fmtHours(need)}</b> 필요
          {over && " — 오늘 다 하기는 빠듯합니다"}
        </span>
        <Link href="/?place=preview" className="btn btn-ghost btn-sm ml-auto text-study">
          <CategoryIcon of="day.fill" look="line" />
          공강에 넣기
        </Link>
      </div>
      <ProgressBar value={need} max={Math.max(left, need, 0.01)} tone={over ? "danger" : "accent"} label="오늘 남은 시간 대비 필요 시간" />
      <p className="num mt-1.5 text-[12px] text-faint">{detail}</p>
    </div>
  );
}

export default function AssignmentsPage() {
  const { status, loading, courses, courseColor } = useAppData();
  const { list, current, setEstimate, setUserDone, now, priority, priorityError, reloadPriority } = useAssignments();
  const [semester, setSemester] = useTermParam(); // null = 지금 학기
  const thisTerm = useTerm()?.id;
  const termLine = useTermLine(semester);
  const past = useTermAssignments(semester, list);
  const [tab, setTab] = useQueryParam<Tab>("tab", "open", TABS);
  const [sortParam, setSort] = useQueryParam<Sort>("sort", "priority", SORTS);
  const sort: Sort = semester && sortParam === "priority" ? "due" : sortParam; // 급한 순은 지금 학기에만 있다
  const course = useQueryValue("course");
  const setup = useQueryValue("setup");

  const items = semester ? past.items : current;
  // 끝난 학기는 거의 다 낸 과제다 — 완료 탭부터 보여 준다
  const pickTerm = (id: string | null) => setSemester(id, { course: null, tab: !id || id === thisTerm ? null : "done" });

  const filtered = useMemo(() => (course ? items.filter((a) => a.p.courseShort === course) : items), [items, course]);
  const openList = filtered.filter((a) => isOpen(a) && !isOverdue(a, now));
  const doneList = filtered.filter((a) => !isOpen(a)).sort((a, b) => byDue(b, a));
  const pastList = filtered.filter((a) => isOverdue(a, now)).sort((a, b) => byDue(b, a));

  const renderList = (items: Assignment[]) => (
    <ul className="overflow-hidden rounded-xl border border-border bg-surface">
      <AnimatePresence initial={false}>
        {items.map((a) => (
          <AssignmentRow key={a.id} a={a} now={now} color={courseColor(a.p.courseShort)} setUserDone={setUserDone} setEstimate={setEstimate} record={!!semester} />
        ))}
      </AnimatePresence>
    </ul>
  );

  const flat = (items: Assignment[]) => {
    const s = [...items];
    if (sort === "course") s.sort((a, b) => a.p.courseShort.localeCompare(b.p.courseShort, "ko") || byDue(a, b));
    else s.sort(byDue);
    return renderList(s);
  };

  const grouped = () => {
    // 서버 순위를 아직 못 받았거나(F7 이 꺼짐) 실패했으면 마감 순으로라도 보여 준다 — 순위를 화면에서 따로 계산하지 않는다
    if (!priority)
      return (
        <>
          {priorityError && (
            <Banner tone="warn" className="mb-3">
              우선순위를 계산하지 못해 마감 순으로 보여 줍니다 ({priorityError})
            </Banner>
          )}
          {flat(filtered.filter(isOpen))}
        </>
      );
    const sorted = sortByPriority(filtered.filter((a) => isOpen(a) && a.group));
    const unranked = filtered.filter((a) => isOpen(a) && !a.group); // 방금 생긴 과제 — 다음 계산 때 들어간다
    return (
      <>
        {GROUP_ORDER.map((g) => {
          let items = sorted.filter((a) => a.group === g);
          const stale = g === "overdue" ? items.filter((a) => a.stale) : [];
          if (g === "overdue") items = items.filter((a) => !a.stale);
          if (g === "now" && items.length === 0)
            return (
              <p key={g} className="mb-5 rounded-xl border border-dashed border-border-strong px-4 py-3 text-[14px] text-muted">
                지금 해야 할 과제가 없습니다
              </p>
            );
          if (items.length === 0) return null;
          const need = items.reduce((s, a) => s + (a.estimate ?? 0), 0);
          const extra = [
            g !== "overdue" && g !== "nodue" ? `합계 ${fmtHours(need)}` : null,
            stale.length ? `2주 넘게 지난 ${stale.length}건 접음` : null,
            g === "nodue" ? "순위 계산에서 빠집니다" : null,
          ]
            .filter(Boolean)
            .join(" · ");
          return (
            <Group
              key={g}
              title={GROUP_META[g].label}
              count={items.length}
              dot={GROUP_DOT[g]}
              collapsible={g === "later"}
              defaultOpen={g !== "later"}
              extra={extra || undefined}
            >
              {g === "now" && <TodayBar today={priority.today} need={need} />}
              {renderList(items)}
            </Group>
          );
        })}
        {unranked.length > 0 && (
          <Group title="계산 중" count={unranked.length} dot="var(--border)">
            {renderList(unranked)}
          </Group>
        )}
      </>
    );
  };

  const courseNames = [...new Set(items.map((a) => a.p.courseShort))].sort((a, b) => a.localeCompare(b, "ko"));
  const oldest = pastList[pastList.length - 1]?.due;

  return (
    <Page>
      <PageHeader
        icon={<CategoryIcon of="feature.assignments" />}
        title="E클래스"
        subtitle={termLine}
        meta={<SyncedAt />}
        actions={
          <>
            <TermSelect options={status?.eclass?.semesters} value={semester} onChange={pickTerm} />
            <label className="sr-only" htmlFor="sort">
              정렬
            </label>
            <select id="sort" className="field field-sm w-auto" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
              {!semester && <option value="priority">급한 순</option>}
              <option value="due">마감 순</option>
              <option value="course">과목 순</option>
            </select>
            <label className="sr-only" htmlFor="course">
              과목
            </label>
            <select
              id="course"
              className="field field-sm w-auto max-w-[180px]"
              value={course ?? ""}
              onChange={(e) => navigateQuery({ course: e.target.value || null }, "replace")}
            >
              <option value="">전체 과목</option>
              {(courseNames.length || semester ? courseNames : courses.map((c) => c.short)).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </>
        }
      />
      <EclassNav />

      <div className="mb-5 space-y-3 empty:hidden">
        <EclassSyncBanner />
        {semester && <PastTermBanner semester={semester} onBack={() => pickTerm(null)} />}
        <CarryNote count={items.length} />
      </div>

      {/* 급한 순을 정하는 설정은 그 목록 바로 위에 — 제목 줄에 두면 1280px 창에서 두 줄로 접힌다 */}
      <div className="-mt-6 mb-5 flex min-h-16 items-center gap-2 border-b border-border">
        <Tabs
          className="min-w-0 flex-1 self-end border-b-0!"
          label="과제 상태"
          value={tab}
          onChange={(t) => setTab(t)}
          items={[
            { key: "open", label: "진행 중", count: openList.length },
            { key: "done", label: "완료", count: doneList.length },
            { key: "past", label: "지난 마감", count: pastList.length || undefined },
          ]}
        />
        {!semester && (
          <button type="button" className="btn btn-ghost btn-sm flex-none" onClick={() => navigateQuery({ setup: "priority" }, "push")} title="안전계수 · 유형별 기본 시간 · 취침 시각">
            <SlidersHorizontalIcon aria-hidden />
            <span className="max-sm:sr-only">우선순위 설정</span>
          </button>
        )}
      </div>

      {past.error ? (
        <ErrorPanel message={`지난 학기 과제를 불러오지 못했습니다: ${past.error}`} onRetry={past.reload} />
      ) : loading || past.loading ? (
        <SkeletonList />
      ) : items.length === 0 ? (
        <TermEmpty icon={<CategoryIcon of="eclass.assignment" />} noun="과제" options={status?.eclass?.semesters} semester={semester} onTerm={pickTerm} />
      ) : tab === "open" ? (
        openList.length === 0 && (semester || pastList.length === 0) ? (
          <EmptyState
            icon={<CategoryIcon of="eclass.assignment" />}
            title="마감이 남은 과제가 없습니다"
            action={
              doneList.length > 0 && (
                <button type="button" className="btn btn-sm" onClick={() => setTab("done")}>
                  완료한 과제 {doneList.length}건 보기
                </button>
              )
            }
          />
        ) : semester ? (
          flat(openList)
        ) : sort === "priority" ? (
          grouped()
        ) : (
          flat(filtered.filter(isOpen))
        )
      ) : tab === "done" ? (
        doneList.length === 0 ? (
          <EmptyState compact title={semester ? "이 학기에 완료한 과제가 없습니다" : "완료한 과제가 여기에 쌓입니다"} />
        ) : (
          renderList(doneList)
        )
      ) : pastList.length === 0 ? (
        <EmptyState compact icon={<CategoryIcon of="day.deadline" />} title="놓친 마감이 없습니다" />
      ) : (
        <>
          <p className="mb-3 text-[13px] text-muted">
            마감이 지났지만 제출이 확인되지 않은 과제입니다. e클래스 밖에서 냈다면 &lsquo;내가 체크함&rsquo;으로 옮기세요.
          </p>
          {renderList(pastList)}
          {oldest && <p className="mt-2 text-right text-[12px] text-faint">가장 오래된 것: {daysUntil(now, oldest)}일 전</p>}
        </>
      )}

      <PrioritySettingsModal open={setup === "priority"} onClose={() => closeQuery(["setup"])} onSaved={() => void reloadPriority()} />
      <EventDetailHost />
    </Page>
  );
}
