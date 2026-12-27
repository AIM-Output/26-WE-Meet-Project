import type { Metadata } from "next";
import { Suspense } from "react";
import GuidePage from "@/components/pages/GuidePage";

export const metadata: Metadata = { title: "사용 설명서 · 유니버스" };

export default function Page() {
  return (
    <Suspense>
      <GuidePage />
    </Suspense>
  );
}
