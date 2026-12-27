"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { CategoryIcon, type MarkPath } from "@/components/ui/CategoryIcon";
import { GUIDE_GROUPS, type TopicKey } from "@/lib/guide";
import TopicLink from "./TopicLink";

/** 차례 — '막힐 때'는 급할 때 찾는 것이라 묶음에서 빼서 맨 위에 둔다 */
export default function GuideNav({ current, onGo }: { current: TopicKey | null; onGo: () => void }) {
  const id = useId(); // 좁은 창에서 펼친 차례와 옆 차례가 한 화면에 같이 있어도 이름표가 겹치지 않게
  const item = (topic: TopicKey | null, mark: MarkPath, label: string) => (
    <TopicLink
      topic={topic}
      onGo={onGo}
      aria-current={topic === current ? "page" : undefined}
      className={`flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[14px] transition-colors pointer-coarse:h-11 ${
        topic === current ? "bg-primary-soft font-semibold text-primary" : "text-muted hover:bg-surface-3 hover:text-text"
      }`}
    >
      <CategoryIcon of={mark} className="size-5" />
      {label}
    </TopicLink>
  );
  return (
    <nav aria-label="설명서 차례">
      {item(null, "guide.home", "처음 화면")}
      {item("trouble", "guide.trouble", "막힐 때")}
      <div className="grid gap-x-6 sm:grid-cols-2 lg:grid-cols-1">
        {GUIDE_GROUPS.map((g, i) => (
          <div key={g.label} className="mt-3.5">
            <p id={`${id}-${i}`} className="px-2.5 pb-0.5 text-[12px] font-semibold text-faint">
              {g.label}
            </p>
            <ul aria-labelledby={`${id}-${i}`}>
              {g.topics
                .filter((t) => t.key !== "trouble")
                .map((t) => (
                  <li key={t.key}>{item(t.key, t.mark, t.label)}</li>
                ))}
            </ul>
          </div>
        ))}
      </div>
    </nav>
  );
}

/** 넓은 창의 차례 — 왼쪽에 붙어 따라온다. 스크롤 막대는 마우스를 올렸을 때만 보인다 */
export function NavRail({ current, children }: { current: TopicKey | null; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  // 지금 주제가 접힌 아래쪽에 있으면 보이게 — scrollIntoView 는 페이지까지 움직여서 쓰지 않는다
  useEffect(() => {
    const here = box.current?.querySelector('[aria-current="page"]');
    if (!box.current || !here) return;
    const view = box.current.getBoundingClientRect();
    const row = here.getBoundingClientRect();
    if (row.top < view.top || row.bottom > view.bottom - 24) box.current.scrollTop += row.top - view.top - view.height / 2;
  }, [current]);
  return (
    // 아래로 늘린 만큼(-mb-24 = Page 의 아래 여백) 페이지 끝에서도 헤더 밑으로 밀려 올라가지 않는다
    <aside className="-mb-24 hidden lg:block">
      <div
        ref={box}
        className="thin-scroll sticky top-[var(--header-h)] -mx-1 max-h-[calc(100dvh-var(--header-h))] overflow-y-auto [mask-image:linear-gradient(to_bottom,black_calc(100%-24px),transparent)] px-1 pt-1 pb-6 not-hover:[scrollbar-color:transparent_transparent]"
      >
        {children}
      </div>
    </aside>
  );
}
