import type { ReactNode } from "react";
import { Banner } from "@/components/ui/Feedback";

// 서버에 무엇이 올라가고 누가 보나 — 처음 방을 만들거나 들어갈 때와 팀플 첫 화면에서 같은 글을 보여 준다.
// 올리는 내용이 늘거나 바뀌면 이 글을 고치고 F16_Team_agent/team/config.py 의 CONSENT_VERSION 을 올린다 — 다시 동의할 때까지 새 방에 들어가지 못한다.

const FACTS: [string, ReactNode][] = [
  ["올라가는 것", "방 이름과 후보 날짜, 내 이름표(이름, 그리고 적었다면 학과 · 학번), 내가 칠한 되는 시간, 방장이 적은 만날 시간 · 장소 · 메모, 접속 기록(IP 주소)"],
  ["올라가지 않는 것", "내 일정의 제목과 과목 이름, 학교 아이디와 비밀번호, 성적, 프로필의 다른 정보. '내 일정으로 채우기'는 이 PC 안에서 계산해 비어 있는 칸만 칠합니다"],
  ["볼 수 있는 사람", "같은 방의 사람들 — 초대 코드를 아는 사람은 누구나 들어올 수 있습니다. 그리고 서버를 관리하는 유니버스 팀"],
  ["쓰는 곳", "겹치는 시간을 찾고, 정해진 시간을 방의 사람들에게 알리는 데만 씁니다"],
  ["두는 곳", "유니버스 서버. 서버를 빌린 회사(Cloudflare)의 아시아 · 태평양 저장소라 한국 밖일 수 있습니다"],
  [
    "두는 기간",
    "방은 마지막 후보 날짜에서 14일이 지나면 지워집니다. 방에서 나가면 내 이름표와 되는 시간이 바로 지워지고, 방장이 방을 닫으면 모두의 것이 지워집니다. 지운 것도 그 회사의 복구용 기록에는 7일까지 남고, 접속 기록도 7일까지 남습니다",
  ],
];

/** 들어가기 전에 알아야 할 것 — 이름표와 되는 시간이 올라가고, 서버가 그것을 지켜 준다고 약속하지 않는다 */
export function TeamWarning() {
  return (
    <Banner tone="warn">
      <b className="font-bold">이름표와 되는 시간은 유니버스 서버에 올라가 방의 사람들에게 보입니다. 유니버스 서버는 개인정보 보호를 보장하지 않습니다.</b> 서버를 관리하는 유니버스 팀이 내용을 볼 수 있고, 사고로 밖으로 새어 나갈 수도
      있습니다. 남에게 보이면 안 되는 것은 적지 마세요.
    </Banner>
  );
}

export function TeamFacts() {
  return (
    <dl className="divide-y divide-border text-[14px]">
      {FACTS.map(([label, text]) => (
        <div key={label} className="grid gap-x-4 gap-y-0.5 py-2.5 sm:grid-cols-[112px_1fr]">
          <dt className="font-semibold">{label}</dt>
          <dd className="text-muted">{text}</dd>
        </div>
      ))}
    </dl>
  );
}

/** 처음 방을 만들거나 들어갈 때 — 다 읽은 뒤에 동의한다. 버튼은 부르는 쪽이 놓는다 */
export function TeamConsent() {
  return (
    <div className="space-y-3">
      <TeamWarning />
      <TeamFacts />
      <p className="hint">동의하지 않아도 앱의 다른 기능은 그대로 쓸 수 있습니다. 들어간 뒤에도 언제든 방에서 나가거나 서버에서 내 것을 모두 지울 수 있습니다.</p>
    </div>
  );
}
