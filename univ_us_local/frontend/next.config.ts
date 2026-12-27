import { readFileSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// `next dev`  : /api 를 FastAPI 로 넘긴다 (rewrites). 기본은 데스크톱 개발 모드 사이드카(127.0.0.1:8020, desktop/README.md).
//               /desktop/launch 도 넘겨서 앱 창의 세션 쿠키가 next dev 주소(127.0.0.1:3000)에 붙게 한다.
// `next build`: 정적 export → frontend/out. FastAPI 가 같은 origin 에서 서빙하므로 rewrites 가 필요 없다.
//               trailingSlash 로 out/academic/index.html 처럼 폴더마다 index.html 을 만든다 —
//               StaticFiles(html=True) 가 /academic 을 주소창에 직접 쳐도 열 수 있게 (Frontend-Route 1절).
const isExport =
  process.env.NEXT_OUTPUT !== undefined ? process.env.NEXT_OUTPUT === "export" : process.env.NODE_ENV === "production";
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8020";

// 화면에 보이는 앱 버전(설명서 첫 화면 맨 아래)은 설치 파일의 버전 그대로다 — 적는 곳은 tauri.conf.json 하나
const app = JSON.parse(readFileSync(path.join(process.cwd(), "../../desktop/src-tauri/tauri.conf.json"), "utf8")) as { version: string };
const env = { APP_VERSION: app.version };

const nextConfig: NextConfig = isExport
  ? { env, output: "export", trailingSlash: true }
  : {
      env,
      async rewrites() {
        return [
          { source: "/api/:path*", destination: `${backend}/api/:path*` },
          { source: "/desktop/:path*", destination: `${backend}/desktop/:path*` },
          // 공부 캘린더는 F5_Test_agent/web 의 페이지를 백엔드가 준다 (2026-10-01). 그 화면이 쓰는 앱 글꼴도 (2026-12-27)
          { source: "/study-calendar", destination: `${backend}/study-calendar` },
          { source: "/fonts/pretendard.woff2", destination: `${backend}/fonts/pretendard.woff2` },
        ];
      },
    };

export default nextConfig;
