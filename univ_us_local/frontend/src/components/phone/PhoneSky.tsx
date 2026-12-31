import { CategoryIcon } from "@/components/ui/CategoryIcon";

// 휴대폰과 PC 사이의 별 — 기다리는 동안 하나씩 켜지고, 허용하면 이어진다. 휴대폰 화면(server/public/m)과 같은 그림이라 두 화면이 함께 움직인다.

const STARS = [
  [10, 40, 5],
  [42, 16, 6.5],
  [74, 36, 5],
  [108, 8, 7.5],
  [140, 28, 5],
  [172, 18, 6],
] as const;

export function PhoneSky({ state }: { state: "idle" | "waiting" | "linked" }) {
  return (
    <div className="flex items-center justify-center gap-3 py-2" aria-hidden>
      <CategoryIcon of="device.phone" className="size-12" />
      <svg viewBox="0 0 182 48" className="phone-sky w-[182px] max-w-[45%] overflow-visible" data-sky={state}>
        <polyline points={STARS.map(([x, y]) => `${x},${y}`).join(" ")} pathLength={1} />
        {STARS.map(([x, y, r]) => (
          <circle key={x} cx={x} cy={y} r={r} />
        ))}
      </svg>
      <CategoryIcon of="device.pc" className="size-[52px]" />
    </div>
  );
}
