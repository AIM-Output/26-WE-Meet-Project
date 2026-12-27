"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import GuideHome, { Often } from "@/components/guide/GuideHome";
import GuideNav, { NavRail } from "@/components/guide/GuideNav";
import { SearchField, SearchResults } from "@/components/guide/GuideSearch";
import GuideTopic from "@/components/guide/GuideTopic";
import { anchorId } from "@/components/guide/TopicLink";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { CaretDownIcon } from "@/components/ui/icons";
import { Page, PageHeader } from "@/components/ui/Layout";
import { topicOf } from "@/lib/guide";
import { searchGuide } from "@/lib/guide/search";
import { useQueryValue } from "@/lib/useQueryState";

// 사용 설명서 — /guide (첫 화면) · ?topic=exams (주제) · &at=plan (그 주제의 사용법 한 줄) · ?q=결석 (찾던 말, 뒤로 갔을 때만)
// 글은 lib/guide, 그리는 부품은 components/guide.

export default function GuidePage() {
  const topic = topicOf(useQueryValue("topic"));
  const at = useQueryValue("at");
  const q = useQueryValue("q") ?? "";

  // 찾는 말은 화면이 들고 있다가 결과를 누를 때만 주소에 남긴다. 주소가 바뀌면(다른 주제 · 뒤로 가기) 주소의 것으로 맞춘다
  const place = `${topic?.key ?? ""}|${at ?? ""}|${q}`;
  const [view, setView] = useState({ place, text: q, nav: false });
  if (view.place !== place) setView({ place, text: q, nav: false });
  const search = (text: string) => setView({ place, text, nav: false });
  const clear = () => setView({ place, text: "", nav: false });

  const text = view.text;
  const searching = text.trim() !== "";
  const hits = useMemo(() => searchGuide(text), [text]);

  // 자리(at)로 내려가고, 주제를 옮기면 본문부터 읽게 한다. 처음 열 때는 자리만 본다
  const body = useRef<HTMLDivElement>(null);
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (at) document.getElementById(anchorId(at))?.scrollIntoView({ block: "start" });
    if (seen.current !== null && seen.current !== place) body.current?.focus({ preventScroll: true });
    seen.current = place;
  }, [at, place]);

  const field = <SearchField value={text} onChange={search} first={hits[0]} />;
  // 좁은 창의 차례 — 찾기 칸 옆 단추로 펼친다
  const navToggle = (
    <button
      type="button"
      className={`btn flex-none lg:hidden ${topic ? "h-9" : "h-[52px] rounded-xl"}`}
      aria-expanded={view.nav}
      aria-controls="guide-nav-small"
      onClick={() => setView({ ...view, nav: !view.nav })}
    >
      차례
      <CaretDownIcon className={`transition-transform ${view.nav ? "rotate-180" : ""}`} aria-hidden />
    </button>
  );
  const navSheet = view.nav && (
    <div id="guide-nav-small" className="card mt-2 p-2 pb-4 lg:hidden">
      <GuideNav current={topic?.key ?? null} onGo={clear} />
    </div>
  );
  return (
    <Page>
      <div className="lg:grid lg:grid-cols-[200px_minmax(0,1fr)] lg:gap-x-10">
        <NavRail current={topic?.key ?? null}>
          {topic && <div className="mb-3">{field}</div>}
          <GuideNav current={topic?.key ?? null} onGo={clear} />
        </NavRail>

        <div className="min-w-0">
          {topic && (
            <div className="mb-5 lg:hidden">
              <div className="flex gap-2">
                <div className="min-w-0 flex-1">{field}</div>
                {navToggle}
              </div>
              {navSheet}
            </div>
          )}

          {/* 옮겨 온 뒤 여기서부터 읽게 하는 자리일 뿐이라 테두리는 두지 않는다(전역 :focus-visible 은 레이어 밖이라 클래스로는 못 이긴다) */}
          <div ref={body} tabIndex={-1} style={{ outline: "none" }}>
            {topic ? (
              searching ? (
                <SearchResults text={text} hits={hits} />
              ) : (
                <GuideTopic topic={topic} at={at} />
              )
            ) : (
              <>
                <PageHeader icon={<CategoryIcon of="guide.home" />} title="사용 설명서" subtitle="하고 싶은 일을 찾으면, 누를 버튼 이름까지 알려 드립니다" />
                <div className="mb-12">
                  <div className="flex gap-2">
                    <div className="min-w-0 flex-1">
                      <SearchField big value={text} onChange={search} first={hits[0]} />
                    </div>
                    {navToggle}
                  </div>
                  {navSheet}
                  {!searching && <Often />}
                </div>
                {searching ? <SearchResults text={text} hits={hits} /> : <GuideHome />}
              </>
            )}
          </div>
        </div>
      </div>
    </Page>
  );
}
