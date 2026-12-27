/**
 * 실행 기록을 화면에 보일 때 — 코드에서만 쓰는 기능 번호와 폴더 이름을 뺀다 (2026-12-27).
 * 새로 남는 기록에는 없지만, 사용자 PC 에 이미 쌓인 기록과 오류 추적에는 들어 있다.
 *   재인증 시도 (C3_Login_agent)...            → 재인증 시도...
 *   대외활동(F12) 수집이 끝나기를 …            → 대외활동 수집이 끝나기를 …
 *   …\data\F6_Eclass_agent\state\sync.log      → …\data\…\state\sync.log
 */
export function plainLog(line: string): string {
  return line.replace(/\s*\([CF]\d{1,2}(?:_[A-Za-z]+_agent)?\)/g, "").replace(/\b[CF]\d{1,2}_[A-Za-z]+_agent\b/g, "…");
}
