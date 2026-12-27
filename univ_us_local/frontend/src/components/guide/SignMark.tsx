import { LevelBadge } from "@/components/attendance/AttendanceChips";
import { Chip, StatusBadge } from "@/components/ui/Chip";
import type { Sign } from "@/lib/guide";

// 헤더의 수집 점과 같은 모양 (Header.tsx SYNC_DOT)
const DOT = { ok: "bg-ok", warn: "bg-warn", danger: "bg-danger", none: "border-[1.5px] border-faint" };

/** '표시 읽는 법'의 표시 — 그림을 새로 그리지 않고 화면에서 쓰는 부품 그대로 */
export default function SignMark({ sign: { look, text } }: { sign: Sign }) {
  switch (look.as) {
    case "level":
      return <LevelBadge level={look.level} />;
    case "badge":
      return (
        <StatusBadge tone={look.tone} unknown={look.unknown}>
          {text}
        </StatusBadge>
      );
    case "chip":
      return (
        <Chip tone={look.tone} square={look.square} dashed={look.dashed} strike={look.strike}>
          {text}
        </Chip>
      );
    case "dot":
      return (
        <span className="inline-flex h-6 items-center gap-2 text-[13px] font-semibold whitespace-nowrap">
          <span className={`size-2 flex-none rounded-full ${DOT[look.dot]}`} aria-hidden />
          {text}
        </span>
      );
  }
}
