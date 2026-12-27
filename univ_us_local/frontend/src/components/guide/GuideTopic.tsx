"use client";

import type { ReactNode } from "react";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { ArrowRightIcon, CaretLeftIcon, CaretRightIcon } from "@/components/ui/icons";
import { PageHeader } from "@/components/ui/Layout";
import { TOPICS, type Howto, type Topic } from "@/lib/guide";
import DayLine from "./DayLine";
import GuideText, { GoLink } from "./GuideText";
import SignMark from "./SignMark";
import TopicLink, { anchorId, openTopic } from "./TopicLink";
import { useAutomation } from "./useAutomation";

/** 찾아온 자리에 옅은 바탕을 깐다 — 줄 사이 선을 덮지 않게 좌우로만 넓힌다 */
const HERE = "-mx-4 rounded-xl bg-primary-soft px-4";

/** 주제 하나 — 왼쪽에서 하고 싶은 일을 훑고, 오른쪽에서 하는 법을 읽는다 */
export default function GuideTopic({ topic, at }: { topic: Topic; at: string | null }) {
  const i = TOPICS.indexOf(topic);
  const both = !!topic.auto && !!topic.notes;
  return (
    <article>
      <PageHeader
        back={{ label: "사용 설명서", onClick: () => openTopic(null) }}
        icon={<CategoryIcon of={topic.mark} />}
        title={topic.title}
        subtitle={topic.line}
        actions={
          topic.open && (
            <GoLink href={topic.open.href} className="btn btn-sm">
              {topic.open.label}
              <ArrowRightIcon aria-hidden />
            </GoLink>
          )
        }
      />

      <section aria-label="사용 방법">
        {topic.howto.map((h) => (
          <HowtoRow key={h.id} howto={h} here={at === h.id} />
        ))}
      </section>

      {topic.figure === "day" && (
        <Part title="앱이 알아서 하는 하루">
          <DayFigure />
        </Part>
      )}

      {topic.signs && (
        <Part title="표시 읽는 법" id="signs" here={at === "signs"}>
          <dl className="grid gap-x-10 md:grid-cols-2">
            {topic.signs.map((s) => (
              <div key={s.text} className="flex items-start gap-4 border-t border-border py-3">
                <dt className="flex w-[104px] flex-none">
                  <SignMark sign={s} />
                </dt>
                <dd className="min-w-0 pt-0.5 text-[14px] text-muted">{s.means}</dd>
              </div>
            ))}
          </dl>
        </Part>
      )}

      {topic.table && (
        <Part title={topic.table.title} id="table" here={at === "table"}>
          <table className="w-full text-left text-[14px]">
            <thead>
              <tr className="text-[13px] text-faint">
                {topic.table.head.map((h) => (
                  <th key={h} scope="col" className="pr-6 pb-2 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {topic.table.rows.map(([k, v]) => (
                <tr key={k} className="border-t border-border align-top">
                  <th scope="row" className="w-[34%] py-2.5 pr-6 font-semibold">
                    {k}
                  </th>
                  <td className="py-2.5 text-muted">{v}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Part>
      )}

      {(topic.auto || topic.notes) && (
        <div className={`grid gap-x-10 ${both ? "md:grid-cols-2" : ""}`}>
          {topic.auto && <Bullets title="알아서 되는 것" items={topic.auto} />}
          {topic.notes && <Bullets title="알아 두세요" items={topic.notes} />}
        </div>
      )}

      <nav aria-label="이전 · 다음 주제" className="mt-14 flex items-center justify-between gap-4 border-t border-border pt-4 text-[14px] font-semibold">
        {i > 0 ? (
          <TopicLink topic={TOPICS[i - 1].key} className="btn btn-ghost -ml-3">
            <CaretLeftIcon aria-hidden />
            {TOPICS[i - 1].label}
          </TopicLink>
        ) : (
          <span />
        )}
        {i < TOPICS.length - 1 && (
          <TopicLink topic={TOPICS[i + 1].key} className="btn btn-ghost -mr-3">
            {TOPICS[i + 1].label}
            <CaretRightIcon aria-hidden />
          </TopicLink>
        )}
      </nav>
    </article>
  );
}

function HowtoRow({ howto: h, here }: { howto: Howto; here: boolean }) {
  return (
    <div className="border-t border-border py-2">
      <div id={anchorId(h.id)} className={`grid gap-x-8 gap-y-2 py-3 transition-colors md:grid-cols-[212px_minmax(0,1fr)] ${here ? HERE : ""}`}>
        <h2 className="text-[15px] leading-[1.6] font-bold">{h.ask}</h2>
        <div className="min-w-0 text-[15px] leading-[1.75]">
          {h.steps && (
            <ol className="space-y-1.5">
              {h.steps.map((s, i) => (
                <li key={i} className="flex gap-3">
                  <span className="num w-3 flex-none font-bold text-primary" aria-hidden>
                    {i + 1}
                  </span>
                  <span className="min-w-0">
                    <GuideText>{s}</GuideText>
                  </span>
                </li>
              ))}
            </ol>
          )}
          {h.text && (
            <p>
              <GuideText>{h.text}</GuideText>
            </p>
          )}
          {h.keys && (
            <dl className="grid w-fit grid-cols-[auto_auto] gap-x-6 gap-y-2">
              {h.keys.map(([k, what]) => (
                <div key={k} className="contents">
                  <dt className="flex gap-1">
                    {k.split(" ").map((x) => (
                      <kbd key={x} className="grid h-6 min-w-6 place-items-center rounded-md border border-border-strong bg-surface px-1.5 font-semibold">
                        {x}
                      </kbd>
                    ))}
                  </dt>
                  <dd className="text-[14px] leading-6 text-muted">{what}</dd>
                </div>
              ))}
            </dl>
          )}
          {h.tip && (
            <p className="mt-2 text-[13px] leading-[1.7] text-muted">
              <GuideText>{h.tip}</GuideText>
            </p>
          )}
          {h.open && (
            <GoLink href={h.open.href} className="mt-2 inline-flex items-center gap-1 text-[13px] font-semibold text-primary hover:underline">
              {h.open.label}
              <CaretRightIcon className="size-3.5" aria-hidden />
            </GoLink>
          )}
        </div>
      </div>
    </div>
  );
}

function Part({ title, id, here, children }: { title: string; id?: string; here?: boolean; children: ReactNode }) {
  return (
    <section id={id && anchorId(id)} className={`mt-10 ${here ? `${HERE} py-4` : ""}`}>
      <h2 className="mb-3 text-[17px] font-bold tracking-tight">{title}</h2>
      {children}
    </section>
  );
}

function Bullets({ title, items }: { title: string; items: string[] }) {
  return (
    <Part title={title}>
      <ul className="list-disc space-y-2 pl-4 text-[14px] leading-[1.7] text-muted marker:text-border-strong">
        {items.map((x) => (
          <li key={x}>
            <GuideText>{x}</GuideText>
          </li>
        ))}
      </ul>
    </Part>
  );
}

function DayFigure() {
  return <DayLine automation={useAutomation()} />;
}
