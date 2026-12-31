"use client";

import { useEffect } from "react";

// 팀플 화면이 서버의 방을 되풀이해 읽는 박자. 방과 되는 시간은 유니버스 서버에 있어 남이 바꾼 것은 다시 물어야 보인다.
// 창을 켜 둔 채 자리를 비운 PC 가 하루 종일 묻지 않도록, 손을 댄 지 오래될수록 드물게 묻는다.
//   손댄 지 3분 안   fast(방 10초 · 목록 30초)
//   15분 안          30초
//   그 뒤            2분
// 창이 가려져 있으면 쉬고, 30초 넘게 쉬다가 돌아와 손을 대면 기다리지 않고 바로 한 번 묻는다.

const BUSY = 3 * 60_000;
const NEAR = 15 * 60_000;
const AWAY = 30_000;

/** work 가 false 를 주면 그만둔다(방이 없어졌다) */
export function usePolling(work: () => Promise<boolean>, fast: number) {
  useEffect(() => {
    let timer = 0;
    let on = true;
    let asking = false;
    let touched = performance.now();

    const loop = async () => {
      asking = true;
      const alive = document.visibilityState === "hidden" || (await work());
      asking = false;
      if (!alive) on = false;
      if (!on) return;
      const idle = performance.now() - touched;
      timer = window.setTimeout(loop, idle < BUSY ? fast : idle < NEAR ? 30_000 : 120_000);
    };
    const wake = () => {
      const idle = performance.now() - touched;
      touched = performance.now();
      if (idle < AWAY || asking || !on) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(loop, 0);
    };
    const shown = () => document.visibilityState === "visible" && wake();

    timer = window.setTimeout(loop, 0);
    window.addEventListener("pointerdown", wake);
    window.addEventListener("keydown", wake);
    window.addEventListener("focus", wake);
    document.addEventListener("visibilitychange", shown);
    return () => {
      on = false;
      window.clearTimeout(timer);
      window.removeEventListener("pointerdown", wake);
      window.removeEventListener("keydown", wake);
      window.removeEventListener("focus", wake);
      document.removeEventListener("visibilitychange", shown);
    };
  }, [work, fast]);
}
