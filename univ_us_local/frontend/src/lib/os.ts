// 운영체제에 따라 달라지는 말 — 앱은 Windows 와 맥에서 같은 화면을 쓴다.

/** 지금 맥에서 돌고 있는가 (앱 창 WKWebView 의 브라우저 이름표로 본다) */
export const isMac = () => typeof navigator !== "undefined" && /Mac/i.test(navigator.userAgent);

/** 창을 닫았을 때 유니버스 아이콘이 남아 있는 곳 — 완전히 끄는 메뉴가 여기 있다 */
export const trayPlace = () => (isMac() ? "화면 위 메뉴 막대" : "작업 표시줄 오른쪽 아래");
