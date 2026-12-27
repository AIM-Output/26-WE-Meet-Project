"use client";

import type { ReactNode } from "react";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { GUIDE_GROUPS, topicOf } from "@/lib/guide";
import { MOMENTS, OFTEN } from "@/lib/guide/home";
import DashboardMap from "./DashboardMap";
import DayLine from "./DayLine";
import GuideText from "./GuideText";
import SetupSteps from "./SetupSteps";
import TopicLink from "./TopicLink";
import { useAutomation } from "./useAutomation";

// 설명서 첫 화면 — 처음 온 사람이 위에서 아래로 읽는 차례다: 먼저 할 설정 → 화면 보는 법 → 무엇이 있는지 → 언제 쓰는지 → 저절로 되는 것.

/** 기능 묶음만 — '시작하기'와 '앱 전체'는 위아래 절과 왼쪽 차례에 있다 */
const FEATURES = GUIDE_GROUPS.slice(1, 5);

export default function GuideHome() {
  const automation = useAutomation();
  return (
    <div className="space-y-12 md:space-y-14">
      <Block title="처음이라면 이 순서로" note="앱의 지금 상태를 보고 끝난 것을 표시합니다.">
        <SetupSteps {...automation} />
      </Block>

      <Block title="대시보드 둘러보기" note="앱을 열면 나오는 첫 화면입니다. 그림이나 이름을 눌러 보세요.">
        <DashboardMap />
      </Block>

      <Block title="기능 안내" note="대시보드 맨 아래 기능 판과 같은 차례입니다.">
        <div className="grid gap-x-8 gap-y-7 md:grid-cols-3">
          {FEATURES.map((g) => (
            <div key={g.label} className="first:md:col-span-3">
              <h3 className="border-b border-border pb-2 text-[13px] font-semibold text-muted">{g.label}</h3>
              <ul className={`mt-1.5 ${g === FEATURES[0] ? "grid gap-x-8 md:grid-cols-2" : ""}`}>
                {g.topics.map((t) => (
                  <li key={t.key}>
                    <TopicLink topic={t.key} className="-mx-3 flex items-start gap-3 rounded-lg px-3 py-2.5 transition-colors hover:bg-surface-3">
                      <CategoryIcon of={t.mark} className="mt-0.5 size-7" />
                      <span className="min-w-0">
                        <span className="block text-[15px] font-bold">{t.label}</span>
                        <span className="block text-[13px] text-muted">{t.line}</span>
                      </span>
                    </TopicLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Block>

      <Block title="이럴 때 이렇게 쓰세요" note="여러 기능을 이어서 쓰는 방법입니다.">
        <dl className="border-b border-border">
          {MOMENTS.map((m) => (
            <div key={m.when} className="grid gap-x-8 gap-y-0.5 border-t border-border py-3 md:grid-cols-[196px_minmax(0,1fr)]">
              <dt className="text-[15px] font-bold">{m.when}</dt>
              <dd className="text-[15px] leading-[1.7] text-muted">
                <GuideText>{m.text}</GuideText>
              </dd>
            </div>
          ))}
        </dl>
      </Block>

      <Block title="앱이 알아서 하는 하루" note="점 하나가 그 시각에 한 번입니다.">
        <DayLine automation={automation} />
      </Block>

      <About />
    </div>
  );
}

/** 자주 찾는 것 — 찾기 칸 바로 아래 */
export function Often() {
  return (
    <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[13px]">
      <span className="text-faint">자주 찾는 것</span>
      {OFTEN.map(({ topic, at }) => (
        <TopicLink key={at} topic={topic} at={at} className="font-semibold text-primary hover:underline">
          {topicOf(topic)?.howto.find((h) => h.id === at)?.ask}
        </TopicLink>
      ))}
      <TopicLink topic="trouble" className="font-semibold text-primary hover:underline">
        막힐 때
      </TopicLink>
    </p>
  );
}

/** 지금 쓰는 버전 · 새 버전 · 함께 실은 공개 소프트웨어(desktop/sidecar/notices.py 가 설치 파일을 만들 때 모은다 — 개발 모드에는 없다) */
function About() {
  const link = "font-semibold text-primary hover:underline";
  return (
    <p className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-border pt-5 text-[13px] text-muted">
      <span>
        유니버스 <span className="num">{process.env.APP_VERSION}</span>
      </span>
      <TopicLink topic="data" at="update" className={link}>
        새 버전으로 바꾸기
      </TopicLink>
      {process.env.NODE_ENV === "production" && (
        <a href="/licenses.txt" target="_blank" className={link}>
          오픈소스 고지
        </a>
      )}
    </p>
  );
}

function Block({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="text-[19px] font-bold tracking-tight">{title}</h2>
      {note && <p className="mt-0.5 mb-4 text-[14px] text-muted">{note}</p>}
      {children}
    </section>
  );
}
