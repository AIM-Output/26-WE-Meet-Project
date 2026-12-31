import { CategoryIcon, type MarkPath } from "@/components/ui/CategoryIcon";
import { Toggle } from "@/components/ui/Layout";
import type { PhonePick } from "@/lib/phone";

// 휴대폰에서 볼 것 — 고른 종류의 자료와 그 알림만 서버에 올라간다. 연결할 때와 설정 화면에서 같은 목록을 쓴다.
// what 은 무엇이 올라가는지 알려 주는 글이다: C5_Phone_agent/phone/picks.py 가 올리는 칸을 늘리면 여기도 고치고 CONSENT_VERSION 을 올린다.

export const PICKS: { key: PhonePick; mark: MarkPath; label: string; what: string }[] = [
  { key: "schedule", mark: "day.schedule", label: "일정", what: "오늘부터 60일의 수업 시간과 강의실, 내가 넣은 일정과 할 일(메모까지), 캘린더에 넣은 학사일정. 팀플 방의 알림(방 이름, 정해진 시간과 장소)도 함께 갑니다" },
  { key: "assignments", mark: "eclass.assignment", label: "과제", what: "과제 · 퀴즈 · 동영상의 이름과 마감, 링크, 제출했는지" },
  { key: "exams", mark: "feature.exams", label: "시험·발표", what: "시험 날짜와 장소, 범위, 공부 진도, 앞으로 2주의 공부 계획" },
  { key: "attendance", mark: "feature.attendance", label: "출결", what: "과목마다 출석 · 결석 · 지각 · 공결 횟수와 더 빠질 수 있는 횟수. 어느 날 빠졌는지는 올리지 않습니다" },
  { key: "posts", mark: "eclass.notice", label: "E클래스 글", what: "공지와 자료 글의 제목과 첫머리, 링크. 최근 100건" },
  {
    key: "scholarships",
    mark: "feature.scholarships",
    label: "장학",
    what: "지금 신청할 수 있는 장학금의 이름과 마감, 링크, 내가 표시한 진행 상태. '해당 없음'인 것은 빠지고, 나머지가 '해당'인지 '확인 필요'인지는 올리지 않습니다",
  },
  { key: "opportunities", mark: "feature.opportunities", label: "대외활동", what: "모집 중인 활동 가운데 내 관심사에 맞거나 담아 둔 것의 이름과 마감, 링크, 진행 상태. 새 활동 알림에는 맞은 관심사도 적힙니다" },
  { key: "graduation", mark: "feature.graduation", label: "졸업요건", what: "영역마다 들은 학점과 필요한 학점, 인증 상태. 과목 이름과 성적은 올리지 않습니다" },
  { key: "briefing", mark: "feature.briefing", label: "브리핑 알림", what: "아침마다 그날의 수업 · 일정 · 마감이 몇 건인지. 내용은 올리지 않습니다" },
];

/** 켜고 끄는 목록 — 한 줄 어디를 눌러도 바뀐다 */
export function PhonePicks({ value, onChange }: { value: PhonePick[]; onChange: (next: PhonePick[]) => void }) {
  return (
    <ul className="divide-y divide-border">
      {PICKS.map(({ key, mark, label, what }) => {
        const on = value.includes(key);
        return (
          <li key={key}>
            <label className="flex cursor-pointer items-start gap-3 py-3">
              <CategoryIcon of={mark} className="mt-0.5 size-6" />
              <span className="min-w-0 flex-1">
                <span className="block text-[15px] font-semibold">{label}</span>
                <span className="block text-[13px] text-muted">{what}</span>
              </span>
              <Toggle checked={on} label={label} onChange={() => onChange(PICKS.map((p) => p.key).filter((k) => (k === key ? !on : value.includes(k))))} />
            </label>
          </li>
        );
      })}
    </ul>
  );
}

/** 고른 것만 한 줄로 */
export function PickedChips({ value }: { value: PhonePick[] }) {
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="서버에 올릴 것">
      {PICKS.filter((p) => value.includes(p.key)).map(({ key, mark, label }) => (
        <li key={key} className="flex items-center gap-1.5 rounded-full border border-border bg-surface-2 py-1 pr-3 pl-2 text-[13px] font-semibold">
          <CategoryIcon of={mark} className="size-[18px]" />
          {label}
        </li>
      ))}
    </ul>
  );
}
