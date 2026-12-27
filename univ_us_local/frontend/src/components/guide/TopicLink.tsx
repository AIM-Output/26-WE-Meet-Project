"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ComponentProps, MouseEvent } from "react";
import { guideHref, type TopicKey } from "@/lib/guide";
import { navigateQuery } from "@/lib/useQueryState";

/** 사용법 한 줄의 자리 이름 (주소의 at → 화면의 id) */
export const anchorId = (at: string) => `guide-${at}`;

/** 설명서 안에서 옮겨 간다 — 주소만 바꾸므로 뒤로 가기로 돌아온다. at 이 있으면 GuidePage 가 그 자리로 내린다 */
export function openTopic(topic: TopicKey | null, at: string | null = null) {
  const now = new URLSearchParams(window.location.search);
  const here = now.get("topic") === topic && now.get("at") === at && !now.has("q");
  if (!here) navigateQuery({ topic, at, q: null }, "push");
  if (!at) window.scrollTo(0, 0);
  else if (here) document.getElementById(anchorId(at))?.scrollIntoView({ block: "start" }); // 주소가 그대로면 GuidePage 가 모른다
}

/** 설명서의 한 곳으로 가는 링크. 다른 화면에서는 보통 링크이고, 설명서 안에서는 화면을 새로 받지 않고 옮겨 간다 */
export default function TopicLink({
  topic,
  at = null,
  onGo,
  children,
  ...rest
}: Omit<ComponentProps<typeof Link>, "href" | "onClick"> & {
  topic: TopicKey | null;
  at?: string | null;
  /** 옮겨 가기 직전에 */
  onGo?: () => void;
}) {
  const inGuide = usePathname().replace(/\/+$/, "") === "/guide";
  const go = (e: MouseEvent<HTMLAnchorElement>) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; // 새 창으로 여는 것은 그대로 둔다
    onGo?.();
    if (!inGuide) return;
    e.preventDefault();
    openTopic(topic, at);
  };
  return (
    <Link href={guideHref(topic, at)} prefetch={false} onClick={go} {...rest}>
      {children}
    </Link>
  );
}
