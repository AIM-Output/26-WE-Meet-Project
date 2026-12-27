"use client";

import { useEffect } from "react";
import { useToast } from "@/components/ui/Toast";

// 맥 앱의 내려받기 알림 — 맥의 앱 창은 브라우저처럼 내려받기 표시를 띄우지 않는다. 앱 껍데기가 파일을 '다운로드' 폴더에 저장하고
// 이 이벤트를 보내면(desktop/src-tauri/src/main.rs on_download) 어디에 저장했는지 알려 준다.
// Windows 는 앱 창이 스스로 저장하고 진행도 보여 주므로 이벤트가 오지 않는다.
const DOWNLOADED = "univus:download";

export default function DownloadNotice() {
  const toast = useToast();
  useEffect(() => {
    const show = (e: Event) => {
      const { name, ok } = (e as CustomEvent<{ name?: string; ok?: boolean }>).detail ?? {};
      if (ok) toast(name ? `'다운로드' 폴더에 저장했습니다 — ${name}` : "'다운로드' 폴더에 저장했습니다", { tone: "success" });
      else toast("내려받지 못했습니다 — 다시 눌러 주세요", { tone: "error" });
    };
    window.addEventListener(DOWNLOADED, show);
    return () => window.removeEventListener(DOWNLOADED, show);
  }, [toast]);
  return null;
}
