"use client";

import Link from "next/link";
import { useAppData } from "@/components/app/AppData";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import TopicLink from "./TopicLink";

/** 대시보드 맨 위 — e클래스를 아직 한 번도 모으지 못한 동안만. 첫 수집이 끝나면 저절로 사라져서 닫기 버튼이 없다 */
export default function FirstSteps() {
  const { status, syncing } = useAppData();
  if (!status?.eclass?.available || status.eclass.lastOkAt) return null;
  return (
    <section aria-label="처음이라면" className="card mb-5 flex flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3.5 md:px-5">
      <CategoryIcon of="guide.start" className="size-8" />
      <div className="min-w-[220px] flex-1">
        <h2 className="text-[15px] font-bold">{syncing ? "처음 모으는 중입니다" : "학교에 로그인하면 과제와 공지, 강의자료가 들어옵니다"}</h2>
        <p className="text-[13px] text-muted">
          {syncing ? "자료 양에 따라 몇 분에서 십여 분 걸립니다. 그동안 다른 화면을 써도 됩니다." : "한 번 로그인해 두면 그다음부터는 앱이 알아서 모읍니다."}
        </p>
      </div>
      <div className="flex items-center gap-2">
        <TopicLink topic={null} className="btn btn-sm">
          사용 설명서
        </TopicLink>
        {!syncing && (
          <Link href="/settings/sources" className="btn btn-primary btn-sm">
            로그인하기
          </Link>
        )}
      </div>
    </section>
  );
}
