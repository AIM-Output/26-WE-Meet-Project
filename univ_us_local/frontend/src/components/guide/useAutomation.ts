"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { EclassSource } from "@/lib/assignments";
import type { BriefingSettings } from "@/lib/briefing";
import type { AcademicSchedule } from "@/lib/types";

/** 저절로 도는 것들의 지금 설정. 못 읽은 것은 null — 화면은 처음 값으로 그린다 */
export interface Automation {
  eclass: EclassSource | null;
  academic: AcademicSchedule | null;
  briefing: BriefingSettings | null;
  /** 한 번 물어봤다(못 읽었어도) */
  read: boolean;
}

export function useAutomation(): Automation {
  const [data, setData] = useState<Automation>({ eclass: null, academic: null, briefing: null, read: false });
  useEffect(() => {
    let live = true;
    void Promise.allSettled([api.eclassSource(), api.sources(), api.briefingSettings()]).then(([e, s, b]) => {
      if (!live) return;
      setData({
        eclass: e.status === "fulfilled" ? e.value : null,
        academic: s.status === "fulfilled" ? (s.value.schedule ?? null) : null,
        briefing: b.status === "fulfilled" ? b.value : null,
        read: true,
      });
    });
    return () => {
      live = false;
    };
  }, []);
  return data;
}
