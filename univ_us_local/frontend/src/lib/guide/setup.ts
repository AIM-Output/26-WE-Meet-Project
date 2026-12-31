// '처음이라면 이 순서로' — 지금 앱 상태를 보고 어디까지 했는지 센다. 사용자가 체크하는 칸이 아니다.

import type { TaskInfo } from "../assignments";
import type { ProfileDoc } from "../profile";
import type { AcademicSchedule, Status } from "../types";
import type { OpenLink } from "./types";

export interface SetupStep {
  key: "profile" | "login" | "schedule" | "timetable" | "interests" | "model" | "phone";
  label: string;
  why: string;
  /** null = 아직 모른다(읽는 중이거나 읽지 못함) */
  done: boolean | null;
  optional?: boolean;
  open: OpenLink;
  /** 하는 법이 적힌 곳 — '처음 설정' 주제의 사용법 id */
  at: string;
  /** 앞 단계가 먼저라 지금은 못 하는 까닭 */
  wait?: string;
}

export interface SetupInput {
  profile: Pick<ProfileDoc, "exists" | "complete"> | null;
  status: Pick<Status, "eclass" | "attendance" | "activity" | "chat" | "phone"> | null;
  eclassTask: Pick<TaskInfo, "available" | "registered"> | null;
  academicTask: Pick<AcademicSchedule, "available" | "registered"> | null;
}

export function setupSteps({ profile, status, eclassTask, academicTask }: SetupInput): SetupStep[] {
  const ec = status?.eclass;
  const att = status?.attendance;
  const chat = status?.chat;
  const tasks = [eclassTask, academicTask].filter((t) => t?.available);
  const read = !!eclassTask && !!academicTask;

  const steps: SetupStep[] = [
    {
      key: "profile",
      label: "학과와 입학년도 넣기",
      why: "졸업요건과 학과 일정, 장학 조건을 내 것으로 맞춥니다.",
      done: profile ? profile.exists && profile.complete : null,
      open: { label: "넣기", href: profile?.exists ? "/settings/profile" : "/onboarding" },
      at: "profile",
    },
    {
      key: "login",
      label: "학교에 로그인하기",
      why: "과제, 공지, 강의자료를 모으기 시작합니다.",
      done: status ? !!ec?.lastOkAt && !ec.needLogin : null,
      open: { label: "로그인하기", href: "/settings/sources" },
      at: "login",
    },
  ];
  // 예약 실행을 쓰지 않는 환경(개발 모드)에서는 할 수 없는 일이라 보여 주지 않는다
  if (!read || tasks.length)
    steps.push({
      key: "schedule",
      label: "자동 수집 켜기",
      why: "PC만 켜져 있으면 알아서 새로 모읍니다.",
      done: read ? tasks.every((t) => t?.registered) : null,
      open: { label: "켜기", href: "/settings/sources" },
      at: "schedule",
    });
  steps.push(
    {
      key: "timetable",
      label: "출결 시간표 넣기",
      why: "결석이 몇 번 남았는지, 수업 사이에 언제 비는지 셉니다.",
      done: status ? (att?.withTimetable ?? 0) > 0 : null,
      open: { label: "가져오기", href: "/attendance?tab=timetable" },
      at: "timetable",
      wait: status && !att?.courses ? "이번 학기 과목이 들어온 뒤에 할 수 있습니다." : undefined,
    },
    {
      key: "interests",
      label: "관심사 고르기",
      why: "공모전과 프로그램을 내 관심사로 골라 알려 줍니다.",
      done: status ? !!status.activity?.interestsSet : null,
      open: { label: "고르기", href: "/opportunities?interests=1" },
      at: "interests",
    },
    {
      key: "model",
      label: "대화 모델 받기",
      why: "말로 일정을 넣거나 물어볼 때만 필요합니다.",
      done: status ? !!chat?.llmConfigured || !!chat?.external?.ready : null,
      optional: true,
      open: { label: "받기", href: "/chat" },
      at: "model",
    },
    {
      key: "phone",
      label: "휴대폰 연결하기",
      why: "고른 일정과 과제를 휴대폰에서 보고, 마감 알림을 PC가 꺼져 있어도 받습니다.",
      done: status ? !!status.phone?.phones : null,
      optional: true,
      open: { label: "연결하기", href: "/settings/phone" },
      at: "phone",
    },
  );
  return steps;
}

/** 꼭 해야 하는 것 가운데 지금 할 수 있는데 남은 수. 아직 모르는 것이 있으면 null */
export function setupLeft(steps: SetupStep[]): number | null {
  const must = steps.filter((s) => !s.optional);
  if (must.some((s) => s.done === null)) return null;
  return must.filter((s) => !s.done && !s.wait).length;
}
