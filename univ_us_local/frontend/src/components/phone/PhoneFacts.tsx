import type { ReactNode } from "react";
import { Banner } from "@/components/ui/Feedback";

// 서버에 무엇이 올라가고 무엇이 안 올라가나 — 동의를 받을 때와 설정 화면에서 같은 글을 보여 준다.
// 올리는 내용이 늘거나 바뀌면 이 글을 고치고 C5_Phone_agent/phone/config.py 의 CONSENT_VERSION 을 올린다 — 다시 동의할 때까지 보내지 않는다.

const FACTS: [string, ReactNode][] = [
  ["올라가는 것", "내가 고른 것과 그 알림의 제목 · 내용 · 시각, 휴대폰 이름, 알림 받을 주소, 접속 기록(IP 주소)"],
  ["올라가지 않는 것", "고르지 않은 것, 학교 아이디와 비밀번호, 성적, 강의자료 파일, 장학용 정보(지원구간 · 장애 · 보훈 등), 대화"],
  ["쓰는 곳", "연결한 휴대폰에서 보여 주고 알림을 보내는 데만 씁니다"],
  ["두는 곳", "유니버스 서버. 서버를 빌린 회사(Cloudflare)의 아시아 · 태평양 저장소라 한국 밖일 수 있습니다"],
  [
    "두는 기간",
    "자료는 지금 것만, 알림은 30일까지 둡니다. 끈 것은 바로 지우고, 휴대폰을 모두 끊으면 전부 지웁니다. 지운 것도 그 회사의 복구용 기록에는 7일까지 남고, 접속 기록도 7일까지 남습니다",
  ],
  ["볼 수 있는 사람", "나, 그리고 서버를 관리하는 유니버스 팀. 알림을 전해 주는 구글 · 애플에는 잠가서 보내므로 읽지 못합니다"],
];

/** 고르기 전에 알아야 할 것 — 개인정보가 올라가고, 서버가 그것을 지켜 준다고 약속하지 않는다 */
export function PhoneWarning() {
  return (
    <Banner tone="warn">
      <b className="font-bold">고른 것은 개인정보까지 유니버스 서버에 올라갑니다. 유니버스 서버는 개인정보 보호를 보장하지 않습니다.</b> 서버를 관리하는 유니버스 팀이 내용을 볼 수 있고, 사고로 밖으로 새어 나갈 수도 있습니다. 남에게 보이면
      안 되는 것은 고르지 마세요.
    </Banner>
  );
}

export function PhoneFacts() {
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
