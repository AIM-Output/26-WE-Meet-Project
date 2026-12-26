"use client";

import { useEffect, useMemo, useState } from "react";
import { useAppData } from "@/components/app/AppData";
import { api } from "./api";
import { readStore, writeStore } from "./storage";
import type { AssignmentView } from "./assignments";
import { buildAssignments, fromView, type Assignment } from "./priority";
import { inThisTerm } from "./term";
import { usePriority } from "./usePriority";
import { useTerm } from "./useTerm";

// 과제 목록(F6) + 우선순위(F7). '내가 체크함'·소요시간은 서버(F6 과제 원장)에 저장한다 — 재수집해도 유지된다(F6-R34).
// 순위·이유·오늘 남은 시간은 서버(F7, GET /api/priority)가 계산한다 — 저장하지 않고 1분마다·과제가 바뀔 때 다시 받는다(usePriority).
// /api/events 에는 지난 학기 마감도 있다(캘린더는 날짜로 본다) → 목록·건수는 current(지금 학기 + 이어지는 것)를 쓴다 (F6-R62·R64).

const LEGACY_DONE = "assignment-user-done";
const LEGACY_EST = "assignment-estimates";
let migrating = false;

/** 예전엔 브라우저에만 두었던 값을 서버로 한 번 옮긴다 (예전 id·새 id 둘 다 받는다). 서버에 값이 있으면 서버가 이긴다. */
function useLegacyMigration(ready: boolean, refresh: () => Promise<void>) {
  useEffect(() => {
    if (!ready || migrating) return;
    const done = readStore<Record<string, boolean>>(LEGACY_DONE, {});
    const est = readStore<Record<string, number>>(LEGACY_EST, {});
    if (!Object.keys(done).length && !Object.keys(est).length) return;
    migrating = true;
    api
      .migrateAssignments({ userDone: done, estimates: est })
      .then(async (r) => {
        writeStore(LEGACY_DONE, {});
        writeStore(LEGACY_EST, {});
        if (r.userDone || r.estimates) await refresh();
      })
      .catch(() => {
        /* 서버가 꺼져 있으면 다음에 다시 */
      })
      .finally(() => {
        migrating = false;
      });
  }, [ready, refresh]);
}

export function useAssignments() {
  const { events, loading, refresh, patchAssignment } = useAppData();
  const termId = useTerm()?.id;
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(id);
  }, []);
  useLegacyMigration(!loading && events.length > 0, refresh);

  const priority = usePriority();
  const list: Assignment[] = useMemo(() => buildAssignments(events, priority.data, now), [events, priority.data, now]);

  const current = useMemo(() => list.filter((a) => inThisTerm(a.p, termId)), [list, termId]);

  return {
    list, // 모아 온 과제 전부 (상세를 id 로 찾을 때)
    current, // 지금 학기 화면에 보이는 것
    now,
    priority: priority.data,
    priorityError: priority.error,
    priorityLoading: priority.loading,
    reloadPriority: priority.reload,
    setEstimate: (id: string, hours: number | null) =>
      void patchAssignment(id, { estimatedHours: hours === null ? null : Math.max(0.25, hours) }),
    setUserDone: (id: string, done: boolean) => patchAssignment(id, { userDone: done }),
  };
}

/** 고른 지난 학기의 과제 (`?semester=`) — 마감 없는 과제까지 그 학기 것 전부. 지금 학기(null)면 부르지 않는다.
 *  /api/events 에도 있는 과제는 그쪽 것(live)을 쓴다 — 방금 누른 '내가 체크함'이 바로 보여야 한다. */
export function useTermAssignments(semester: string | null, live: Assignment[]) {
  const { status } = useAppData();
  const stamp = status?.eclass?.updatedAt ?? null; // 과제 원장이 바뀌었다 (수집 · 내가 체크함)
  const [got, setGot] = useState<{ semester: string; items: AssignmentView[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!semester) return;
    let alive = true;
    api.assignments({ semester }).then(
      (r) => {
        if (!alive) return;
        setGot({ semester, items: r.items });
        setError(null);
      },
      (e) => alive && setError(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      alive = false;
    };
  }, [semester, stamp, tick]);

  const items = useMemo(() => {
    if (!semester || got?.semester !== semester) return null;
    const byId = new Map(live.map((a) => [a.id, a]));
    return got.items.map((v) => byId.get(v.id) ?? fromView(v));
  }, [semester, got, live]);

  return { items: items ?? [], loading: !!semester && !items && !error, error: semester && !items ? error : null, reload: () => setTick((n) => n + 1) };
}
