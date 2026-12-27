"use client";

import { useState } from "react";
import { useAppData } from "@/components/app/AppData";
import TopicLink from "@/components/guide/TopicLink";
import { Banner } from "@/components/ui/Feedback";
import { ArrowSquareOutIcon, DownloadSimpleIcon, XIcon } from "@/components/ui/icons";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api";

/** 대시보드 맨 위 — 새 버전이 나왔을 때만 한 줄 (전역 결정 G10). 내려받는 곳을 여는 데까지만 하고 설치는 사람이 한다. 닫은 버전은 서버가 적어 둔다 */
export default function UpdateNotice() {
  const { status, refresh } = useAppData();
  const toast = useToast();
  const [closed, setClosed] = useState<string | null>(null);
  const update = status?.update;
  if (!update || update.version === closed) return null;

  const close = async () => {
    setClosed(update.version);
    try {
      await api.dismissUpdate(update.version);
      await refresh(); // 다른 화면에 다녀와도 나오지 않게 — 들고 있던 상태는 최대 1분 전 것이다
    } catch (e) {
      setClosed(null);
      toast(`닫지 못했습니다: ${e instanceof Error ? e.message : String(e)}`, { tone: "error" });
    }
  };

  return (
    <Banner
      tone="neutral"
      icon={<DownloadSimpleIcon aria-hidden />}
      className="mb-5 max-sm:flex-col max-sm:items-start"
      action={
        <>
          <TopicLink topic="data" at="update" className="btn btn-ghost btn-sm">
            바꾸는 법
          </TopicLink>
          <a href={update.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm">
            내려받는 곳 열기
            <ArrowSquareOutIcon aria-hidden />
          </a>
          <button type="button" className="btn btn-ghost btn-icon btn-sm -mr-2" onClick={close} aria-label="새 버전 안내 닫기">
            <XIcon aria-hidden />
          </button>
        </>
      }
    >
      <b className="font-semibold text-text">새 버전이 나왔습니다</b> <span className="num">{update.version}</span>
    </Banner>
  );
}
