import { CategoryIcon, markOf } from "@/components/ui/CategoryIcon";
import { typeMeta } from "@/lib/academic";

// 학사 유형 그림 — 유형 색 선에 같은 색을 옅게 칠한다. 색만으로 구분하지 않는다 (요구사항정의서 F1 '색·아이콘').
export function AcademicIcon({ type, size = 32 }: { type: string; size?: number }) {
  const meta = typeMeta(type);
  return (
    <span className="grid flex-none place-items-center" style={{ width: size, height: size, color: meta.color }} title={meta.label}>
      <CategoryIcon of={markOf("academic", type, "academic.etc")} look="ink" size={size * 0.82} />
    </span>
  );
}
