import type { Metadata } from "next";
import { Suspense } from "react";
import { PhoneSettings } from "@/components/pages/SettingsPages";

export const metadata: Metadata = { title: "휴대폰 · 유니버스" };

export default function Page() {
  return (
    <Suspense>
      <PhoneSettings />
    </Suspense>
  );
}
