import { encode } from "uqr";

// C5 휴대폰 (Frontend-Route 21절) — 서버: C5_Phone_agent/phone/api.py

/** 휴대폰에서 볼 것 — 고른 종류의 자료와 알림만 서버에 올라간다 (C5_Phone_agent/phone/picks.py PICKS) */
export type PhonePick = "schedule" | "assignments" | "exams" | "attendance" | "posts" | "scholarships" | "opportunities" | "graduation" | "briefing";

export interface LinkedPhone {
  id: string;
  name: string;
  linkedAt: string; // UTC
  lastSeenAt: string; // UTC — 휴대폰에서 유니버스를 마지막으로 연 때
  push: boolean; // 휴대폰에서 알림을 켰다
}

export interface PhoneView {
  consented: boolean;
  picks: PhonePick[];
  phones: LinkedPhone[];
  /** 만들어 둔 연결 코드. waiting 은 그 코드를 넣고 허용을 기다리는 휴대폰 */
  code: { waiting: { name: string; check: string } | null } | null;
  sentAt: string | null; // 서버와 마지막으로 맞춘 때 (이 PC 의 시각)
  error: string | null;
}

export interface PhoneCode {
  code: string;
  expiresIn: number; // 초
  url: string;
}

/** 넣기 쉽게 네 글자씩 — 휴대폰 화면의 칸과 같은 모양 */
export const spaced = (code: string) => `${code.slice(0, 4)} ${code.slice(4)}`;

/** QR 그림 — 칸 하나가 1 인 좌표에 검은 칸을 가로로 이어 path 하나로. 사방 네 칸은 읽는 데 필요한 여백이다 */
export function qrPath(text: string): { size: number; d: string } {
  const { data, size } = encode(text, { ecc: "M", border: 4 });
  let d = "";
  data.forEach((row, y) => {
    for (let x = 0; x < size; x++) {
      if (!row[x] || row[x - 1]) continue;
      let w = 1;
      while (row[x + w]) w++;
      d += `M${x} ${y}h${w}v1h-${w}z`;
    }
  });
  return { size, d };
}
