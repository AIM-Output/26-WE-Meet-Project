"use client";

import { useEffect, useMemo } from "react";
import { ArrowSquareOutIcon, PlusIcon } from "@/components/ui/icons";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { useAppData } from "@/components/app/AppData";
import { Page, PageHeader } from "@/components/ui/Layout";
import { Tabs } from "@/components/ui/Tabs";
import { Banner, ErrorPanel, SkeletonCards } from "@/components/ui/Feedback";
import { CourseStatusCard } from "@/components/attendance/CourseStatusCard";
import { WeekCheck } from "@/components/attendance/WeekCheck";
import { TimetableEditor } from "@/components/attendance/TimetableEditor";
import { DefaultPresentButton } from "@/components/attendance/DefaultPresentButton";
import { PastTermBanner, TermEmpty, TermSelect } from "@/components/term/TermParts";
import { useAttendance } from "@/lib/useAttendance";
import { useQueryParam, useQueryValue } from "@/lib/useQueryState";
import { useTermParam } from "@/lib/useTerm";
import { LEVEL_RANK, excusedApplyHint, num, type AttCourse } from "@/lib/attendance";
import { fmtMD, parseLocal } from "@/lib/dates";

// /attendance — 과목별 현황 / 이번 주 / 시간표 설정 (Frontend-Route 8절). 입력을 얼마나 쉽게 만드느냐가 화면의 전부다.
// 숫자(총 시수·허용·남은 여유·상태)는 전부 백엔드 계산(F3_Attendance_agent/attendance/calc.py)을 그대로 보여 준다.
// 기본은 지금 학기, 지난 학기는 ?semester= (F3-R19) — 기록은 지난 학기 것도 고칠 수 있다.

const TABS = ["status", "week", "timetable"] as const;

export default function AttendancePage() {
  const [tab, setTab] = useQueryParam("tab", "status", TABS);
  const [semester, setSemester] = useTermParam();
  const open = useQueryValue("course");
  const att = useAttendance(semester ?? undefined);
  const d = att.data;
  const pickTerm = (id: string | null) => setSemester(id, { course: null });

  // 알림·캘린더 링크에는 학기가 없다 — 지난 학기 과목이면 그 학기를 연다
  const { allCourses } = useAppData();
  const home = allCourses.find((c) => c.id === open)?.semester;
  const shown = d?.semester.id;
  useEffect(() => {
    if (!semester && home && shown && home !== shown) setSemester(home);
  }, [semester, home, shown, setSemester]);

  // ?course= 로 들어오면(알림·캘린더에서) 그 과목 카드로 스크롤
  useEffect(() => {
    if (!open || !d || tab !== "status") return;
    const id = window.setTimeout(() => document.getElementById(`course-${open}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
    return () => window.clearTimeout(id);
  }, [open, d, tab]);

  const sorted = useMemo(() => {
    if (!d) return [];
    const rank = (c: AttCourse) => (c.excluded ? -3 : !c.timetable.meetings.length ? -2 : c.summary.level ? LEVEL_RANK[c.summary.level] : -1);
    return [...d.courses].sort((a, b) => rank(b) - rank(a));
  }, [d]);

  const stale = !!d && shown !== (semester ?? d.current); // 학기를 바꾸는 중 — 앞 학기 기록을 이 학기 것처럼 보이지 않는다
  if (att.loading || (stale && !att.error))
    return (
      <Page>
        <PageHeader icon={<CategoryIcon of="feature.attendance" />} title="출결" />
        <SkeletonCards count={4} />
      </Page>
    );
  if (!d || stale)
    return (
      <Page>
        <PageHeader icon={<CategoryIcon of="feature.attendance" />} title="출결" />
        <ErrorPanel message={`불러오지 못했습니다 — ${att.error ?? ""}`} onRetry={() => void att.reload()} />
      </Page>
    );

  const sem = d.semester;
  const t = d.totals;
  const over = d.courses.filter((c) => !c.excluded && c.summary.level === "over");
  const isCurrent = sem.id === d.current;
  const live = d.active ?? isCurrent; // 막 끝난 학기도 14일 동안은 기본값 출석을 채운다 (서버와 같은 범위)
  const w = d.academicWarning;

  return (
    <Page>
      <PageHeader
        icon={<CategoryIcon of="feature.attendance" />}
        title="출결"
        subtitle={
          sem.start && sem.end
            ? `${sem.label} · 개강 ${fmtMD(parseLocal(sem.start))} ~ 종강 ${fmtMD(parseLocal(sem.end))}${sem.startSource === "user" ? " (직접 입력)" : " (학사일정)"}`
            : `${sem.label} · 개강·종강 미입력`
        }
        actions={
          <>
            <TermSelect options={d.semesters} value={semester} onChange={pickTerm} />
            {live && <DefaultPresentButton data={d} att={att} />}
            <button type="button" className="btn btn-sm" onClick={() => setTab("timetable")}>
              시간표 설정
            </button>
            {/* 공결 신청 바로가기 (F3-R28) — 여기 적는 '공결'은 내 기록일 뿐이고, 인정은 학교에 신청해야 받는다. 앱은 링크만 연다 */}
            <a href={d.excusedApply.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm" title={excusedApplyHint(d.excusedApply)}>
              공결 신청
              <ArrowSquareOutIcon aria-hidden />
            </a>
          </>
        }
      />

      {att.busy && <div className="fixed inset-x-0 top-16 z-30 h-0.5 animate-pulse bg-primary" aria-hidden />}

      <div className="mb-5 space-y-3">
        {over.length > 0 && (
          <Banner tone="danger">
            출석 미달 — {over.map((c) => `${c.short}(결석 ${c.summary.effectiveAbsent}회 / 허용 ${num(c.summary.allowed)}회)`).join(", ")}. 결석이 1/4 을 넘었습니다 — 학과·교수님께 확인하세요.
          </Banner>
        )}
        <Banner tone="neutral">학교 공식 출결 기록이 아닙니다 — 내가 입력한 값 기준입니다.</Banner>
        {w.below && (
          <Banner tone="warn" action={<a href={w.sourceUrl} target="_blank" rel="noopener noreferrer" className="btn btn-sm">학사경고 기준</a>}>
            {w.message}
          </Banner>
        )}
        {semester && (
          <PastTermBanner semester={semester} onBack={() => pickTerm(null)}>
            <span className="font-normal"> — 지금도 고칠 수 있고, 경고 알림은 이번 학기만 만듭니다</span>
          </PastTermBanner>
        )}
        {d.courses.length > 0 && (!sem.start || !sem.end) && (
          <Banner tone="warn" action={<button type="button" className="btn btn-sm" onClick={() => setTab("timetable")}>직접 입력</button>}>
            학사일정에서 개강·종강을 찾지 못했습니다 — 개강·종강이 있어야 수업 횟수를 셉니다.
          </Banner>
        )}
        {t.unchecked > 0 && tab !== "week" && (
          <Banner tone="warn" action={<button type="button" className="btn btn-sm" onClick={() => setTab("week")}>지금 입력</button>}>
            확인하지 않은 수업 {t.unchecked}회
            {d.defaultPresent.enabled && live && <span className="font-normal"> — 기본값 출석이 켜져 있어 날이 바뀌거나 앱을 다시 켤 때 출석으로 채웁니다</span>}
          </Banner>
        )}
      </div>

      <Tabs
        className="mb-5"
        label="출결 보기"
        value={tab}
        onChange={(k) => setTab(k)}
        items={[
          { key: "status", label: "과목별 현황" },
          { key: "week", label: "이번 주", count: t.unchecked || undefined },
          { key: "timetable", label: "시간표 설정", count: t.needsTimetable.length || undefined },
        ]}
      />

      {tab !== "timetable" && d.courses.length === 0 && (
        <TermEmpty
          icon={<CategoryIcon of="feature.attendance" />}
          noun="출결 기록"
          options={d.semesters}
          semester={semester}
          onTerm={pickTerm}
          extra={
            <button type="button" className="btn btn-sm" onClick={() => setTab("timetable")}>
              <PlusIcon aria-hidden />
              과목 직접 넣기
            </button>
          }
        />
      )}
      {tab === "status" && d.courses.length > 0 && (
        <ul className="space-y-3">
          {sorted.map((c) => (
            <CourseStatusCard key={c.id} course={c} att={att} periods={d.periods} sem={sem} expanded={open === c.id} />
          ))}
        </ul>
      )}
      {tab === "week" && d.courses.length > 0 && <WeekCheck courses={d.courses} att={att} />}
      {tab === "timetable" && <TimetableEditor data={d} att={att} />}
    </Page>
  );
}
