"use client";

// 머리줄이나 앱 공통 부분까지 멈췄을 때 — 이 화면은 앱의 모양(globals.css)을 못 쓰므로 색을 여기에 적는다(DESIGN.md 의 종이색 · 소나무색).
export default function AppError({ error }: { error: Error & { digest?: string } }) {
  return (
    <html lang="ko">
      <body
        data-error-screen
        style={{ margin: 0, minHeight: "100vh", display: "grid", placeItems: "center", background: "#f8f4f0", color: "#1f2b25", fontFamily: "'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif", textAlign: "center" }}
      >
        <title>유니버스 Univ-Us</title>
        <main style={{ maxWidth: 420, padding: 24, lineHeight: 1.7 }}>
          <h1 style={{ fontSize: 20, margin: 0 }}>화면을 그리다 멈췄습니다</h1>
          <p style={{ fontSize: 14 }}>모아 둔 자료는 그대로 있습니다. 다시 열어도 같으면 앱을 완전히 종료한 뒤 켜 보세요.</p>
          <button
            type="button"
            // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- 공통 부분이 멈춘 상태라 통째로 다시 읽어야 한다
            onClick={() => window.location.assign("/")}
            style={{ padding: "10px 18px", border: 0, borderRadius: 10, background: "#33644d", color: "#fff", font: "inherit", fontSize: 14, fontWeight: 600, cursor: "pointer" }}
          >
            다시 열기
          </button>
          <p style={{ fontSize: 12, color: "#4b524d", wordBreak: "break-all" }}>{error.message.slice(0, 200)}</p>
        </main>
      </body>
    </html>
  );
}
