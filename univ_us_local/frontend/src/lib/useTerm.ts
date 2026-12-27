"use client";

import { useCallback } from "react";
import { useAppData } from "@/components/app/AppData";
import { navigateQuery, useQueryValue } from "./useQueryState";
import type { TermInfo } from "./term";

// 화면의 학기 = `?semester=` (replace, Frontend-Route 19절). 비우면 지금 학기다.

const ID_RE = /^\d{4}-(1|S|2|W)$/;

/** 오늘의 학기 (서버 계산). 아직 못 받았거나 C1 을 못 불러왔으면 null */
export function useTerm(): TermInfo | null {
  const term = useAppData().status?.term;
  return term?.available ? term : null;
}

/** 제목 아래 한 줄 — 방학·계절학기처럼 왜 이 학기가 보이는지 말해야 할 때만. 정규 학기 중이거나 지난 학기를 보고 있으면 없다 */
export function useTermLine(semester: string | null): string | undefined {
  const term = useTerm();
  return !semester && term && (term.vacation || term.source === "estimate") ? term.text : undefined;
}

/** 보고 있는 학기 — null = 지금 학기. 바꿀 때 같이 지울 쿼리(과목·탭)를 also 로 준다.
 *  모르는 값과 지금 학기의 id 는 null 로 본다 — 북마크해 둔 주소가 새 학기에도 그 학기를 가리키게 id 는 그대로 둔다. */
export function useTermParam(): [string | null, (id: string | null, also?: Record<string, string | null>) => void] {
  const raw = useQueryValue("semester");
  const current = useTerm()?.id ?? null;
  const value = raw && ID_RE.test(raw) && raw !== current ? raw : null;
  const set = useCallback(
    (id: string | null, also: Record<string, string | null> = {}) => navigateQuery({ ...also, semester: id === current ? null : id }, "replace"),
    [current],
  );
  return [value, set];
}
