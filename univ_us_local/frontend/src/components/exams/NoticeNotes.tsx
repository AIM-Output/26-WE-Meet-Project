"use client";

import { useState } from "react";
import { ArrowSquareOutIcon, XIcon } from "@/components/ui/icons";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { CourseChip } from "@/components/ui/Chip";
import { navigateQuery } from "@/lib/useQueryState";
import { uploadedDay, type ExamNote } from "@/lib/exams";

// 날짜를 확인할 공지 (F5-R02, 2026-12-31) — 시험을 말하는데 날짜를 찾지 못했거나, 아는 날짜와 다른 날짜가 나오는 글.
// 전에는 서버가 찾아 놓고도 아무 데도 보이지 않아, 학생은 시험이 빠진 줄을 몰랐다.
// 급한 일이 아니라서 상태 색을 쓰지 않고 셋까지만 편다. 시험을 넣거나 날짜를 고치면 저절로 사라진다.

const SHOW = 3;

export function NoticeNotes({ notes, busy, onDismiss }: { notes: ExamNote[]; busy?: boolean; onDismiss: (key: string) => void }) {
  const [all, setAll] = useState(false);
  if (notes.length === 0) return null;
  const rest = notes.length - SHOW;
  return (
    <section className="card px-4 py-3" aria-labelledby="exam-notes">
      <h2 id="exam-notes" className="flex items-center gap-1.5 text-[14px] font-bold">
        <CategoryIcon of="eclass.notice" className="size-5" />
        날짜를 확인할 공지
        <span className="num text-faint">{notes.length}</span>
      </h2>
      <ul className="mt-1 divide-y divide-border">
        {(all ? notes : notes.slice(0, SHOW)).map((n) => (
          <li key={n.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2.5">
            <div className="min-w-0 flex-1 basis-60">
              <p className="flex items-center gap-2">
                <CourseChip name={n.course} color={n.color} />
                <span className="num text-[12px] text-faint">
                  {uploadedDay(n.postedAt)}
                  {n.about && " 무렵"}
                </span>
              </p>
              {n.url ? (
                <a
                  href={n.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex max-w-full items-center gap-1 text-[14px] font-semibold hover:text-primary hover:underline"
                >
                  <span className="truncate">{n.title}</span>
                  <ArrowSquareOutIcon className="size-3.5 flex-none text-faint" aria-hidden />
                </a>
              ) : (
                <p className="truncate text-[14px] font-semibold">{n.title}</p>
              )}
              <p className="text-[13px] text-muted">{n.why}</p>
            </div>
            <div className="flex flex-none items-center gap-1">
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() => navigateQuery(n.examId ? { edit: n.examId } : { new: "exam", course: n.courseId, type: n.type }, "push")}
              >
                {n.examId ? "날짜 고치기" : n.type === "presentation" ? "발표 추가" : "시험 추가"}
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-icon btn-sm"
                aria-label={`‘${n.title}’ 닫기`}
                title="닫기"
                disabled={busy}
                onClick={() => onDismiss(n.key)}
              >
                <XIcon aria-hidden />
              </button>
            </div>
          </li>
        ))}
      </ul>
      {rest > 0 && (
        <button type="button" className="btn btn-ghost btn-sm -ml-3" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "접기" : `${rest}건 더 보기`}
        </button>
      )}
    </section>
  );
}
