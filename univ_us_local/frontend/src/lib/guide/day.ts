// '앱이 알아서 하는 하루' — 무엇이 몇 시에 저절로 도는지. 설정한 값이 있으면 그 값으로, 못 읽었으면 처음 값으로.

import type { MarkPath } from "@/components/ui/CategoryIcon";

export interface DayRow {
  key: "eclass" | "academic" | "chances" | "briefing" | "deadline";
  label: string;
  mark: MarkPath;
  /** 0시부터 센 분 */
  times: number[];
  /** 시각을 글로 */
  text: string;
  /** 꺼져 있다 — 켜는 곳 */
  off?: string;
}

export interface DayGroup {
  /** 무엇이 켜져 있어야 하는지 */
  title: string;
  note: string;
  rows: DayRow[];
}

export interface DayInput {
  eclass?: { hours: number; slots: string[]; on: boolean } | null;
  academic?: { at: string; on: boolean } | null;
  briefing?: { time: string; on: boolean } | null;
}

const minutes = (t: string) => {
  const [h, m] = t.split(":").map(Number);
  return h * 60 + (m || 0);
};
/** '08:00' → '8시', '08:30' → '8시 30분' */
const say = (t: string) => {
  const m = minutes(t);
  return `${Math.floor(m / 60)}시${m % 60 ? ` ${m % 60}분` : ""}`;
};

export function dayPlan({ eclass, academic, briefing }: DayInput = {}): DayGroup[] {
  const slots = eclass?.slots.length ? eclass.slots : ["00:00", "04:00", "08:00", "12:00", "16:00", "20:00"];
  const academicAt = academic?.at ?? "08:00";
  const briefingAt = briefing?.time ?? "08:00";
  return [
    {
      title: "PC만 켜져 있으면",
      note: "앱을 꺼 두어도 모읍니다",
      rows: [
        {
          key: "eclass",
          label: "e클래스 모으기",
          mark: "feature.assignments",
          times: slots.map(minutes),
          text: `${eclass?.hours ?? 4}시간마다`,
          off: eclass && !eclass.on ? "/settings/sources" : undefined,
        },
        {
          key: "academic",
          label: "학사일정 모으기",
          mark: "feature.academic",
          times: [minutes(academicAt)],
          text: say(academicAt),
          off: academic && !academic.on ? "/settings/sources" : undefined,
        },
      ],
    },
    {
      title: "앱이 켜져 있으면",
      note: "창은 닫아도 됩니다",
      rows: [
        { key: "chances", label: "장학·대외활동 모으기", mark: "feature.scholarships", times: [360, 1080], text: "6시, 18시" },
        {
          key: "briefing",
          label: "브리핑 만들기",
          mark: "feature.briefing",
          times: [minutes(briefingAt)],
          text: say(briefingAt),
          off: briefing && !briefing.on ? "/settings/notifications" : undefined,
        },
        { key: "deadline", label: "마감 알림", mark: "setting.notifications", times: [540], text: "9시" },
      ],
    },
  ];
}
