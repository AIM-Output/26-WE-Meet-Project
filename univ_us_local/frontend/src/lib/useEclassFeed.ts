"use client";

import { useCallback, useEffect, useState } from "react";
import { useAppData } from "@/components/app/AppData";
import { useToast } from "@/components/ui/Toast";
import { api } from "./api";
import type { FeedItem, FeedList } from "./assignments";
import { useLatest } from "./useLatest";

// E클래스 새 글·자료 — 한 학기 목록을 한 번에 받고(수십~백여 건) 종류·과목은 화면에서 거른다.
// semester: null = 지금 학기(+ 이어지는 지난 학기 최근 글), 학기 id = 그 학기 (F6-R62·R64).
// 수집이 끝나 /api/status 의 eclass.feed 가 바뀌면 다시 받는다. 읽음은 화면을 먼저 바꾼다(낙관적).

export function useEclassFeed(semester: string | null = null) {
  const toast = useToast();
  const { status } = useAppData();
  const [got, setGot] = useState<{ semester: string | null; list: FeedList } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const want = useLatest(semester);
  const data = got && got.semester === semester ? got.list : null; // 학기를 바꾼 직후에는 앞 학기 목록을 보이지 않는다
  const stamp = `${status?.eclass?.feed?.updatedAt ?? ""}|${status?.eclass?.feed?.total ?? ""}`;

  const load = useCallback(async () => {
    try {
      const list = await api.eclassFeed(semester);
      if (want.current !== semester) return; // 기다리는 사이 다른 학기를 골랐다
      setGot({ semester, list });
      setError(null);
    } catch (e) {
      if (want.current === semester) setError(e instanceof Error ? e.message : String(e));
    }
  }, [semester, want]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load, stamp]);

  const setRead = useCallback(
    async (ids: string[] | "all", read = true) => {
      const before = got;
      setGot((g) => {
        if (!g) return g;
        const items = g.list.items.map((it) => (ids === "all" || ids.includes(it.id) ? { ...it, read, isNew: read ? false : it.isNew } : it));
        return { ...g, list: { ...g.list, items, counts: { ...g.list.counts, unread: items.filter((i) => !i.read).length } } };
      });
      try {
        await api.readFeed(ids === "all" ? { all: true, semester } : { ids, read });
      } catch (e) {
        setGot(before);
        toast(`저장하지 못했습니다: ${e instanceof Error ? e.message : String(e)}`, { tone: "error" });
      }
    },
    [got, semester, toast],
  );

  const detail = useCallback(async (id: string): Promise<FeedItem | null> => {
    try {
      return await api.eclassFeedItem(id);
    } catch {
      return null;
    }
  }, []);

  return { data, error, loading: !data && !error, reload: load, setRead, detail };
}
