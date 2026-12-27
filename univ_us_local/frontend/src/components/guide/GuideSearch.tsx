"use client";

import { useRef } from "react";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { MagnifyingGlassIcon, XIcon } from "@/components/ui/icons";
import type { Hit } from "@/lib/guide/search";
import { navigateQuery } from "@/lib/useQueryState";
import TopicLink, { openTopic } from "./TopicLink";

/** 찾기 칸 — 첫 화면에서는 크게, 주제 화면에서는 차례 위에 작게 */
export function SearchField({
  value,
  onChange,
  first,
  big = false,
}: {
  value: string;
  onChange: (text: string) => void;
  /** 맨 위에 나온 것 — Enter 를 누르면 여기로 */
  first?: Hit;
  big?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div role="search" className="relative">
      <MagnifyingGlassIcon className={`pointer-events-none absolute top-1/2 -translate-y-1/2 text-faint ${big ? "left-4 size-5" : "left-3 size-4"}`} aria-hidden />
      <input
        ref={input}
        type="text"
        enterKeyHint="search"
        autoComplete="off"
        spellCheck={false}
        aria-label="설명서에서 찾기"
        placeholder={big ? "무엇을 하고 싶으세요?" : "설명서에서 찾기"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return; // 한글을 조합하는 중의 Enter 는 글자를 끝내는 것이다
          if (e.key === "Escape" && value) onChange("");
          if (e.key === "Enter" && first) {
            keepQuery(value);
            openTopic(first.topic.key, first.at);
          }
        }}
        className={big ? "field h-[52px] rounded-xl pr-12 pl-12 text-[16px]" : "field h-9 pr-9 pl-9 text-[14px] pointer-coarse:h-11"}
      />
      {value && (
        <button
          type="button"
          className={`btn btn-ghost btn-icon btn-sm absolute top-1/2 -translate-y-1/2 ${big ? "right-2.5" : "right-0.5"}`}
          aria-label="찾는 말 지우기"
          onClick={() => {
            onChange("");
            input.current?.focus();
          }}
        >
          <XIcon aria-hidden />
        </button>
      )}
    </div>
  );
}

/** 찾던 말을 지금 주소에 남긴다 — 결과를 보고 뒤로 가면 찾던 자리로 돌아온다 */
const keepQuery = (text: string) => navigateQuery({ q: text.trim() }, "replace");

export function SearchResults({ text, hits }: { text: string; hits: Hit[] }) {
  return (
    <section aria-label="찾은 것">
      <p className="sr-only" aria-live="polite">
        {hits.length ? `${hits.length}개를 찾았습니다` : "찾지 못했습니다"}
      </p>
      {hits.length ? (
        <ul className="card divide-y divide-border overflow-hidden">
          {hits.map((h) => (
            <li key={`${h.topic.key}/${h.at}/${h.title}`}>
              <TopicLink topic={h.topic.key} at={h.at} onGo={() => keepQuery(text)} className="flex items-start gap-3 px-4 py-3 transition-colors hover:bg-surface-2">
                <CategoryIcon of={h.topic.mark} className="mt-0.5 size-6" />
                <span className="min-w-0 flex-1">
                  <span className="block text-[15px] font-semibold">{h.title}</span>
                  <span className="block truncate text-[13px] text-muted">{h.body}</span>
                </span>
                {h.at && <span className="mt-0.5 flex-none text-[12px] text-faint">{h.topic.label}</span>}
              </TopicLink>
            </li>
          ))}
        </ul>
      ) : (
        <div className="card px-5 py-8 text-center">
          <p className="text-[15px] font-semibold">&lsquo;{text.trim()}&rsquo; 에 맞는 설명을 찾지 못했습니다</p>
          <p className="mt-1 text-[14px] text-muted">
            다른 말로 찾거나 차례에서 골라 보세요. 겪고 있는 일이 있다면{" "}
            <TopicLink topic="trouble" className="font-semibold text-primary underline decoration-primary-line underline-offset-4 hover:decoration-primary">
              막힐 때
            </TopicLink>
            에 있을 수 있습니다.
          </p>
        </div>
      )}
    </section>
  );
}
