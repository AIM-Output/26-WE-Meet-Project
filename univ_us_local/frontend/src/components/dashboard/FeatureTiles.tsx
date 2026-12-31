"use client";

import Link from "next/link";
import { useMemo } from "react";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { FEATURE_GROUPS } from "@/lib/features";
import { useAssignments } from "@/lib/useAssignments";
import { useAcademic } from "@/lib/useAcademic";
import { useTerm } from "@/lib/useTerm";
import { isOpen } from "@/lib/priority";
import { useAppData } from "@/components/app/AppData";
import { hm } from "@/lib/exams";
import { kstToday, teamTile } from "@/lib/team";

// 기능 판 = 메뉴(GNB 대신). 단순 링크가 아니라 숫자가 살아 있는 칸이다(Frontend-Route 3절).
// 하루에도 몇 번씩 보는 판이라 나타나는 움직임은 두지 않는다.

type Tone = "default" | "warn" | "danger" | "ok";
interface TileData {
  value: string;
  sub: string;
  tone?: Tone;
}

const VALUE_TONE: Record<Tone, string> = { default: "text-text", warn: "text-warn-text", danger: "text-danger-text", ok: "text-ok-text" };

/** 새 버전으로 바꾼 뒤 처음 켠 몇 초 — 건수를 아직 모른다 */
const REREADING: TileData = { value: "정리 중", sub: "모아 둔 공지를 새로 읽는 중…" };

export default function FeatureTiles() {
  const { current } = useAssignments();
  const why = useTerm()?.reason; // 이번 학기 과목이 없는 까닭 — 과목에 딸린 타일이 같은 말을 쓴다 (G8)
  const { reviewCount, status: academicStatus } = useAcademic();
  const { status } = useAppData();
  const grad = status?.graduation;
  const attd = status?.attendance;
  const mats = status?.materials;
  const exams = status?.exams;
  const sch = status?.scholarship;
  const act = status?.activity;
  const brf = status?.briefing; // C4 — 오늘 브리핑 (서버 스냅샷)
  const feedUnread = status?.eclass?.feed?.unread ?? 0; // E클래스 새 공지·자료 (안 읽음)
  const chatSt = status?.chat; // F9 — 대화(내장 모델) 상태
  const team = status?.team; // F16 — 팀플 방 · 다음에 만날 때

  const data = useMemo<Record<string, TileData>>(() => {
    const openList = current.filter(isOpen);
    const soon = openList.filter((a) => a.remainingHours !== null && a.remainingHours >= 0 && a.remainingHours <= 72).length;
    const urgent = openList.filter((a) => a.group === "now").length; // F7 '지금 해야 함' (서버 계산)
    const risky = attd?.risky ?? [];
    // 끝난 학기 성적이 아직 안 들어 있다 — 남은 학점이 옛 값이라는 것을 숨기지 않는다 (F2-R09)
    const gradesAt = grad?.refresh ? `${grad.refresh.label} 성적 ${grad.refresh.ready ? "다시 가져오기" : "나오기 전 기준"}` : null;
    return {
      academic: reviewCount
        ? { value: `확인 필요 ${reviewCount}건`, sub: "공지에서 찾은 일정", tone: "warn" }
        : academicStatus?.available
          ? { value: `${academicStatus.counts?.thisMonth ?? 0}건`, sub: "이번 달 내 학사일정" }
          : { value: "—", sub: "학사일정 수집 전" },
      assignments: {
        value: `과제 ${openList.length}건`,
        sub: [urgent ? `지금 해야 함 ${urgent}건` : soon ? `3일 안 마감 ${soon}건` : why && !openList.length ? why.short : "진행 중인 과제", feedUnread ? `새 공지·자료 ${feedUnread}건` : null]
          .filter(Boolean)
          .join(" · "),
        tone: urgent || soon ? "warn" : "default",
      },
      graduation: !grad?.available
        ? { value: "—", sub: "졸업요건 계산 전" }
        : grad.profileMissing?.length
          ? { value: "학과 입력", sub: "학과·입학년도가 있어야 계산합니다", tone: "warn" }
          : !grad.hasData
            ? { value: "가져오기", sub: "이수 내역을 아직 안 가져옴" }
            : grad.unmapped
              ? { value: `미분류 ${grad.unmapped}건`, sub: "과목 구분을 지정하세요", tone: "warn" }
              : grad.verdict === "충족"
                ? { value: "요건 충족", sub: gradesAt ?? "참고용 · 공식 졸업사정 아님", tone: "ok" }
                : { value: grad.remaining === null || grad.remaining === undefined ? "—" : `${grad.remaining}학점`, sub: gradesAt ?? `참고용 · ${grad.headline || "졸업까지 남은 학점"}` },
      // F3-S08 — 위험·초과가 있으면 빨강 요약, 없으면 '출결 이상 없음'
      attendance: !attd?.available
        ? { value: "—", sub: "출결 계산 전" }
        : !attd.courses
          ? { value: "—", sub: why?.short ?? "이번 학기 과목이 아직 없습니다" }
          : risky.length
            ? { value: `위험 ${risky.length}과목`, sub: risky.map((c) => `${c.name} ${c.levelLabel}`).join(", "), tone: "danger" }
            : !attd.withTimetable
              ? { value: "시간표 입력", sub: "요일·교시를 넣으면 수업 횟수를 셉니다", tone: "warn" }
              : attd.caution?.length
                ? { value: `주의 ${attd.caution.length}과목`, sub: attd.caution.join(", "), tone: "warn" }
                : { value: "이상 없음", sub: attd.unchecked ? `확인 안 한 수업 ${attd.unchecked}회` : "모든 과목 출결 이상 없음", tone: "ok" },
      // F4-S01 — e클래스 자료 모아 보기·열람·내려받기 (요약·예상 문제·질문은 2026-11-28 폐기)
      courses: !mats?.available
        ? { value: "—", sub: "강의자료를 아직 훑지 않았습니다" }
        : !mats.files
          ? {
              value: "없음",
              sub: [why?.short ?? (mats.eclassAvailable ? "아직 올라온 자료가 없습니다" : "e클래스 동기화가 먼저입니다"), mats.allFiles ? `지난 학기 ${mats.allFiles}개` : null].filter(Boolean).join(" · "),
            }
          : {
              value: `자료 ${mats.files}개`,
              sub: `${mats.pages ?? 0}쪽${mats.attention ? ` · 확인 필요 ${mats.attention}건` : " · 열기·내려받기"}`,
              tone: mats.attention ? "warn" : "default",
            },
      // F5-S09 — 확인 필요·밀림이 먼저, 그다음 오늘 분량, 그다음 가장 가까운 시험
      exams: !exams?.available
        ? { value: "—", sub: "시험을 아직 찾지 않았습니다" }
        : exams.review
          ? { value: `확인 필요 ${exams.review}건`, sub: "공지에서 찾은 시험", tone: "warn" }
          : exams.behind
            ? { value: `밀림 ${exams.behind}개`, sub: "학습 계획을 재조정하세요", tone: "warn" }
            : exams.todayMinutes
              ? {
                  value: exams.todayPages ? `오늘 ${exams.todayPages}쪽` : hm(exams.todayMinutes),
                  sub: exams.todayText || `오늘 공부 ${hm(exams.todayMinutes)}`,
                }
              : exams.nextExam
                ? {
                    // 임의로 잡은 날짜를 시험일로 읽지 않게 '예상'을 숫자 옆에 붙인다 — 아래 줄은 길면 잘린다 (2026-12-31)
                    value: [exams.nextExam.ddayLabel, exams.nextExam.unsure].filter(Boolean).join(" "),
                    sub: `${exams.nextExam.course} ${exams.nextExam.typeLabel}${(exams.soon ?? 0) > 1 ? ` 외 ${exams.soon! - 1}건` : ""}`,
                  }
                : { value: "없음", sub: why?.short ?? (exams.eclassAvailable ? "다가오는 시험이 없습니다" : "e클래스 동기화가 먼저입니다") },
      // F11-S02 — 해당이 먼저, 그다음 확인 필요. 마감 임박(D-3)이 있으면 주황
      scholarships: sch?.rereading ? REREADING : !sch?.available
        ? { value: "—", sub: "장학 기능을 불러오지 못했습니다" }
        : !sch.lastOkAt
          ? { value: "수집 전", sub: sch.sync?.running ? "장학 공지를 모으는 중…" : "학교·부서·사업단·내 학과 장학 공지" }
          : sch.eligible
            ? { value: `해당 ${sch.eligible}건`, sub: `${sch.review ? `확인 필요 ${sch.review}건` : "확인 필요 없음"}${sch.soon ? ` · 마감 임박 ${sch.soon}건` : ""}`, tone: sch.soon ? "warn" : "ok" }
            : sch.review
              ? { value: `확인 필요 ${sch.review}건`, sub: sch.next ? `가장 가까운 마감 D-${sch.next.daysLeft} · ${sch.next.title}` : "조건을 하나씩 확인하세요", tone: sch.soon ? "warn" : "default" }
              : { value: "없음", sub: sch.profileExists ? "지금 신청할 수 있는 장학이 없습니다" : "프로필을 넣으면 맞는 장학을 고릅니다" },
      // F12-S02 — 내 관심사가 먼저, 담은 것의 마감 임박(D-3)이 있으면 주황. 관심사를 안 골랐으면 모집 중 건수
      opportunities: act?.rereading ? REREADING : !act?.available
        ? { value: "—", sub: "대외활동 기능을 불러오지 못했습니다" }
        : !act.lastOkAt
          ? { value: "수집 전", sub: act.sync?.running ? "대외활동 공지를 모으는 중…" : "프로그램 · 공모전 · 취업 · 기자재 대여" }
          : !act.interestsSet
            ? { value: `모집 중 ${act.open ?? 0}건`, sub: "관심사를 고르면 맞는 것만 골라 드립니다", tone: "warn" }
            : act.match
              ? { value: `내 관심사 ${act.match}건`, sub: act.soon ? `담은 것 마감 임박 ${act.soon}건` : act.next ? `가장 가까운 마감 D-${act.next.daysLeft} · ${act.next.title}` : `관련 있음 ${act.related ?? 0}건`, tone: act.soon ? "warn" : "ok" }
              : { value: "없음", sub: `지금 관심사에 맞는 기회가 없습니다${act.related ? ` · 관련 있음 ${act.related}건` : ""}` },
      // C4-S08 — 오늘 것이 있으면 한 줄 요약(건수), 놓친 브리핑이면 주황. 꺼져 있어도 타일은 /briefing 으로
      briefing: !brf?.available
        ? { value: "—", sub: "브리핑 기능을 불러오지 못했습니다" }
        : !brf.enabled
          ? { value: "꺼짐", sub: "설정에서 켜면 매일 아침 만듭니다" }
          : brf.today
            ? { value: brf.today.missed ? "놓친 브리핑" : "오늘 도착", sub: brf.today.summary, tone: brf.today.missed ? "warn" : "ok" }
            : brf.state === "pending"
              ? { value: "만드는 중", sub: `${(brf.waitingFor ?? []).join(" · ")} 수집이 끝나면 만듭니다` }
              : { value: `${brf.time ?? "08:00"} 예정`, sub: "지난 브리핑 보기" },
      // F9 대화 — 이 PC 안의 내장 모델이 답한다. 모델을 아직 안 받았으면 그것부터 알린다.
      // 사용자가 외부 AI 를 골라 둔 동안에는(동의 + 내 API 키) 어디로 보내는지를 적는다 — 내장 모델이 없어도 물어볼 수 있다
      chat:
        chatSt?.engine === "external" && chatSt.external?.ready
          ? { value: "물어보기", sub: `외부 AI · ${chatSt.external.model || chatSt.external.provider || "내 API 키"}` }
          : chatSt?.llmConfigured || !chatSt?.local
            ? { value: "물어보기", sub: "내장 모델 · 일정 등록 · 조회" }
            : chatSt.local.state === "absent"
              ? { value: "모델 받기", sub: "처음 한 번 · 이 PC 안에서 답합니다", tone: "warn" }
              : chatSt.local.state === "downloading"
                ? { value: "받는 중", sub: "대화 모델을 내려받고 있습니다" }
                : chatSt.local.state === "unsupported"
                  ? { value: "—", sub: chatSt.local.message || "이 PC 에서는 쓸 수 없습니다" }
                  : { value: "물어보기", sub: "내장 모델 · 일정 등록 · 조회" },
      // F16 팀플 — 내가 시간을 낼 방이 먼저, 그다음 다가오는 만남
      team: teamTile(team, kstToday()),
    };
  }, [current, why, academicStatus, reviewCount, grad, attd, mats, exams, sch, act, brf, feedUnread, chatSt, team]);

  return (
    <section aria-labelledby="features-title">
      <h2 id="features-title" className="sr-only">
        기능
      </h2>
      {/* 종이 한 장을 네 묶음으로 나눈다 — 묶음 사이 선은 1px 틈으로 비치는 바탕색이다.
          칸이 둘보다 많은 묶음(수업 · 도우미)은 두 칸 폭. 좁을 때는 넓은 묶음이 한 줄, 좁은 두 묶음이 나란히 한 줄 */}
      <div className="card grid gap-px overflow-hidden bg-border md:grid-cols-2 xl:grid-cols-6">
        {FEATURE_GROUPS.map((g) => {
          const wide = g.items.length > 2;
          return (
            <div key={g.label} className={`bg-surface p-2 ${wide ? "md:col-span-2" : ""}`}>
              <h3 className="px-3 pt-2 pb-1 text-[13px] font-semibold text-muted">{g.label}</h3>
              <ul className={`grid grid-cols-2 ${wide ? "md:grid-cols-4 xl:grid-cols-2" : "xl:grid-cols-1"}`}>
                {g.items.map((f) => {
                  const d = data[f.key];
                  return (
                    <li key={f.key} className={f.wide ? "col-span-2" : undefined}>
                      <Link
                        href={f.href}
                        className="flex h-full items-start gap-3 rounded-lg px-3 py-2.5 transition-colors hover:bg-surface-2"
                        aria-label={`${f.label} — ${d.value}, ${d.sub}`}
                      >
                        <CategoryIcon of={`feature.${f.key}`} className="mt-0.5 size-8" />
                        <span className="min-w-0">
                          <span className="block text-[14px] font-bold">{f.label}</span>
                          <span className={`num block truncate text-[17px] leading-snug font-bold tracking-tight ${VALUE_TONE[d.tone ?? "default"]}`}>{d.value}</span>
                          <span className="block truncate text-[12px] text-muted">{d.sub}</span>
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </div>
    </section>
  );
}
