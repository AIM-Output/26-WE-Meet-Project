"use client";

import Link from "next/link";
import { EmptyState } from "@/components/ui/Feedback";
import { ArrowsClockwiseIcon, WarningOctagonIcon } from "@/components/ui/icons";
import { Page } from "@/components/ui/Layout";

// 화면을 그리다 멈췄을 때 — 이 파일이 없으면 영어 안내만 남은 빈 화면이 된다. 머리줄은 그대로라 다른 화면으로 갈 수 있다.
// data-error-screen 은 desktop/check_screens.py 가 찾는 표시다.
export default function ScreenError({ error, retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <Page>
      <div data-error-screen>
        <EmptyState
          icon={<WarningOctagonIcon aria-hidden />}
          title="화면을 그리다 멈췄습니다"
          action={
            <>
              <button type="button" className="btn btn-primary" onClick={() => retry()}>
                <ArrowsClockwiseIcon aria-hidden />
                다시 시도
              </button>
              <Link href="/" className="btn">
                대시보드로
              </Link>
            </>
          }
        >
          모아 둔 자료는 그대로 있습니다. 다시 시도해도 같으면 앱을 완전히 종료한 뒤 켜 보세요.
          <span className="mt-2 block break-all text-faint">{error.message.slice(0, 200)}</span>
        </EmptyState>
      </div>
    </Page>
  );
}
