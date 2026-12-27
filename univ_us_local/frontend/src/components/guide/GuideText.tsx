"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import type { TopicKey } from "@/lib/guide";
import { pieces } from "@/lib/guide/text";
import TopicLink from "./TopicLink";

/** 앱 안의 어디로든 — 설명서 안이면 TopicLink, 공부 캘린더는 백엔드가 주는 따로 만든 화면이라 보통 <a>. 바깥 주소는 기본 브라우저가 연다 */
export function GoLink({ href, className, children }: { href: string; className?: string; children: ReactNode }) {
  if (href.startsWith("https://"))
    return (
      <a href={href} target="_blank" rel="noreferrer" className={className}>
        {children}
      </a>
    );
  const [path, query] = href.split("?");
  if (path === "/guide") {
    const q = new URLSearchParams(query);
    return (
      <TopicLink topic={q.get("topic") as TopicKey | null} at={q.get("at")} className={className}>
        {children}
      </TopicLink>
    );
  }
  if (path === "/study-calendar")
    return (
      <a href={href} className={className}>
        {children}
      </a>
    );
  return (
    <Link href={href} prefetch={false} className={className}>
      {children}
    </Link>
  );
}

/** 표기를 푼 글 한 토막 (표기: lib/guide/types.ts) */
export default function GuideText({ children }: { children: string }) {
  return pieces(children).map((p, i) => {
    switch (p.kind) {
      case "ui": // 화면에 있는 단추의 모양으로 — 글에서 본 것을 화면에서 바로 알아보게
        return (
          <b key={i} className="rounded-md border border-border-strong bg-surface box-decoration-clone px-1.5 py-px text-[0.93em] font-semibold">
            {p.text}
          </b>
        );
      case "strong":
        return (
          <strong key={i} className="font-bold text-text">
            {p.text}
          </strong>
        );
      case "code":
        return (
          <kbd key={i} className="rounded border border-border bg-surface box-decoration-clone px-1 py-px break-all">
            {p.text}
          </kbd>
        );
      case "link":
        return (
          <GoLink key={i} href={p.href} className="font-semibold text-primary underline decoration-primary-line underline-offset-4 transition-colors hover:decoration-primary">
            {p.text}
          </GoLink>
        );
      default:
        return p.text;
    }
  });
}
