import Link from "next/link";
import { EmptyState } from "@/components/ui/Feedback";
import { MagnifyingGlassIcon } from "@/components/ui/icons";
import { Page } from "@/components/ui/Layout";

// 없는 주소 — 옛 알림이나 즐겨 쓰던 주소의 화면이 없어졌을 때
export default function NotFound() {
  return (
    <Page>
      <EmptyState
        as="h1"
        icon={<MagnifyingGlassIcon aria-hidden />}
        title="이 주소에는 화면이 없습니다"
        action={
          <>
            <Link href="/" className="btn btn-primary">
              대시보드로
            </Link>
            <Link href="/guide" className="btn">
              사용 설명서
            </Link>
          </>
        }
      >
        새 버전에서 자리가 바뀌었을 수 있습니다.
      </EmptyState>
    </Page>
  );
}
