"use client";

import { useEffect, useRef } from "react";

/** 늘 마지막 값을 든 ref — 기다리던 응답이 왔을 때 화면이 아직 그것을 보고 있는지 가린다(늦게 온 앞 학기 목록 버리기). */
export function useLatest<T>(value: T) {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  }, [value]);
  return ref;
}
