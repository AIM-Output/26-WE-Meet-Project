"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { PaperPlaneTiltIcon, PlusIcon } from "@/components/ui/icons";
import { CategoryIcon, type MarkPath } from "@/components/ui/CategoryIcon";
import { StatusBadge } from "@/components/ui/Chip";
import { Banner, ErrorPanel, SkeletonList } from "@/components/ui/Feedback";
import { Section } from "@/components/ui/Layout";
import { Modal } from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { PhoneConnect, useTestNotice, type ApplyPhone } from "@/components/phone/PhoneConnect";
import { PhoneFacts, PhoneWarning } from "@/components/phone/PhoneFacts";
import { PhonePicks } from "@/components/phone/PhonePicks";
import { PhoneSky } from "@/components/phone/PhoneSky";
import { api } from "@/lib/api";
import { daysUntil, fmtRelative } from "@/lib/dates";
import type { LinkedPhone, PhonePick, PhoneView } from "@/lib/phone";
import { closeQuery, navigateQuery, useQueryValue } from "@/lib/useQueryState";

// /settings/phone — 연결된 휴대폰 · 휴대폰에서 볼 것 · 알림이 언제 오나 · 서버에 무엇이 올라가나. 연결 창은 ?connect=1 (push).

const say = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** 휴대폰에서 마지막으로 연 날 — 서버가 하루에 한 번만 적으므로 날까지만 말한다 */
function openedOn(at: string): string {
  const day = new Date(at);
  const n = daysUntil(new Date(), day);
  if (n <= 0) return "오늘";
  if (n === 1) return "어제";
  return n < 7 ? `${n}일 전` : `${day.getMonth() + 1}/${day.getDate()}`;
}

const KEY = "connect";
const connect = () => navigateQuery({ [KEY]: "1" }, "push");

/** 서버에 되풀이해 묻는다 — 연결하는 동안과 처음 올리는 동안은 2초, 평소에는 15초. 창이 가려져 있으면 쉰다 */
function usePhone(open: boolean) {
  const [view, setView] = useState<PhoneView | null>(null);
  const busy = open || !!(view?.phones.length && !view.sentAt && !view.error);
  const [failed, setFailed] = useState(false);
  const turn = useRef(0);

  const refresh = useCallback(async () => {
    const mine = ++turn.current;
    try {
      const next = await api.phone();
      if (mine !== turn.current) return;
      // 서버에 닿지 못한 답에는 코드가 없다 — 없어진 것이 아니라 모르는 것이므로 앞의 것을 둔다
      setView((v) => (next.error && !next.code && v ? { ...next, code: v.code } : next));
      setFailed(false);
    } catch {
      if (mine === turn.current) setFailed(true);
    }
  }, []);
  const apply = useCallback<ApplyPhone>((change) => {
    turn.current++;
    setView((v) => v && change(v));
  }, []);

  useEffect(() => {
    let id = 0;
    let on = true;
    const loop = async () => {
      if (document.visibilityState !== "hidden") await refresh();
      if (on) id = window.setTimeout(loop, busy ? 2_000 : 15_000);
    };
    id = window.setTimeout(loop, 0);
    return () => {
      on = false;
      window.clearTimeout(id);
    };
  }, [refresh, busy]);

  return { view, failed, refresh, apply };
}

export function PhoneSection() {
  const open = useQueryValue(KEY) === "1";
  const { view, failed, refresh, apply } = usePhone(open);
  const close = () => closeQuery([KEY]);

  if (!view) {
    return failed ? <ErrorPanel message="휴대폰 설정을 불러오지 못했습니다" onRetry={() => void refresh()} /> : <SkeletonList rows={3} />;
  }
  return (
    <>
      {view.phones.length ? <Phones view={view} apply={apply} /> : <Invite />}
      {view.phones.length > 0 && view.consented && <Picks view={view} apply={apply} />}
      <When />
      <Sent view={view} apply={apply} />
      <Modal open={open} onClose={close} title="휴대폰 연결">
        {open && <PhoneConnect view={view} apply={apply} onClose={close} />}
      </Modal>
    </>
  );
}

function Invite() {
  return (
    <Section>
      <div className="flex flex-col items-center px-2 py-4 text-center">
        <PhoneSky state="idle" />
        <h2 className="mt-3 text-[19px] font-bold tracking-tight">휴대폰을 연결해 보세요</h2>
        <p className="mt-1.5 max-w-[440px] text-[14px] text-muted">
          일정이나 과제처럼 내가 고른 것만 휴대폰에서 보고, 마감 알림은 PC 가 꺼져 있어도 제때 받습니다. 휴대폰에 앱을 따로 설치하지 않습니다.
        </p>
        <button type="button" className="btn btn-primary mt-5" onClick={connect}>
          휴대폰 연결
        </button>
        <p className="hint mt-3">안드로이드는 크롬이나 삼성 인터넷, 아이폰은 iOS 16.4 부터 됩니다</p>
      </div>
    </Section>
  );
}

function Phones({ view, apply }: { view: PhoneView; apply: ApplyPhone }) {
  const toast = useToast();
  const test = useTestNotice();
  const [cut, setCut] = useState<LinkedPhone | null>(null);
  const disconnect = async (phone: LinkedPhone) => {
    setCut(null);
    try {
      const v = await api.disconnectPhone(phone.id);
      apply(() => v);
      toast(`${phone.name}의 연결을 끊었습니다`, { tone: "success" });
    } catch (e) {
      toast(`끊지 못했습니다: ${say(e)}`, { tone: "error" });
    }
  };
  return (
    <>
      {!view.consented ? (
        <Banner
          tone="warn"
          action={
            <button type="button" className="btn btn-sm" onClick={connect}>
              다시 확인하기
            </button>
          }
        >
          서버에 올리는 내용이 달라져서 잠시 멈췄습니다. 확인하고 동의하면 이어집니다
        </Banner>
      ) : (
        view.error && <Banner tone="warn">{view.error}. 이미 맡겨 둔 알림은 제때 가고, 새 내용은 다시 연결되는 대로 갑니다</Banner>
      )}
      <Section
        title="연결된 휴대폰"
        icon={<CategoryIcon of="setting.phone" />}
        action={
          <button type="button" className="btn btn-sm" onClick={connect}>
            <PlusIcon aria-hidden />
            휴대폰 하나 더 연결
          </button>
        }
      >
        <ul className="divide-y divide-border">
          {view.phones.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3 first:pt-1">
              <CategoryIcon of="device.phone" className="size-7" />
              <div className="min-w-[180px] flex-1">
                <p className="flex flex-wrap items-center gap-2 text-[15px] font-semibold">
                  {p.name}
                  {p.push ? <StatusBadge tone="ok">알림 켜짐</StatusBadge> : <StatusBadge tone="warn">알림 꺼짐</StatusBadge>}
                </p>
                <p className="text-[13px] text-muted">
                  {p.push ? `휴대폰에서 마지막으로 연 날 ${openedOn(p.lastSeenAt)}` : "휴대폰에서 유니버스를 열고 알림 켜기를 눌러 주세요"}
                </p>
              </div>
              <button type="button" className="btn btn-sm" aria-label={`${p.name} 연결 끊기`} onClick={() => setCut(p)}>
                끊기
              </button>
            </li>
          ))}
        </ul>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border pt-3">
          <p className="flex-1 text-[13px] text-muted">{view.sentAt ? `마지막으로 보낸 때 ${fmtRelative(view.sentAt)}` : "고른 것을 보내는 중입니다"}</p>
          <button type="button" className="btn btn-sm" disabled={test.busy || !view.phones.some((p) => p.push)} onClick={() => void test.send()}>
            {test.busy ? <span className="spin spin-dark" aria-hidden /> : <PaperPlaneTiltIcon aria-hidden />}
            시험 알림 보내기
          </button>
        </div>
      </Section>
      <Modal
        open={!!cut}
        onClose={() => setCut(null)}
        size="sm"
        title={`${cut?.name ?? "휴대폰"}의 연결을 끊을까요?`}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setCut(null)}>
              취소
            </button>
            <button type="button" className="btn btn-danger" onClick={() => cut && void disconnect(cut)}>
              끊기
            </button>
          </>
        }
      >
        <p className="text-[14px] text-muted">
          그 휴대폰에는 알림이 더 가지 않고, 일정이나 과제도 볼 수 없습니다. {view.phones.length === 1 && "마지막 휴대폰이라 서버에 올린 것도 함께 지웁니다. "}다시 쓰려면 새로 연결하면 됩니다.
        </p>
      </Modal>
    </>
  );
}

function Picks({ view, apply }: { view: PhoneView; apply: ApplyPhone }) {
  const toast = useToast();
  const [want, setWant] = useState<PhonePick[] | null>(null); // 저장하는 동안 보여 줄 것
  const next = useRef<PhonePick[] | null>(null);
  const saving = useRef(false);
  const change = async (picks: PhonePick[]) => {
    setWant(picks);
    next.current = picks;
    if (saving.current) return; // 앞의 것을 저장하는 중이면 끝난 뒤 마지막으로 고른 것만 이어서 저장한다
    saving.current = true;
    try {
      while (next.current) {
        const now = next.current;
        next.current = null;
        const v = await api.putPhonePicks(now);
        apply(() => v);
      }
    } catch (e) {
      next.current = null;
      toast(`바꾸지 못했습니다: ${say(e)}`, { tone: "error" });
    }
    saving.current = false;
    setWant(null);
  };
  return (
    <Section title="휴대폰에서 볼 것" icon={<CategoryIcon of="setting.phone" />}>
      <p className="mb-3 text-[14px] text-muted">켠 것만 서버에 올라가 휴대폰에 보이고, 그 알림도 함께 갑니다. 끄면 서버에서 바로 지웁니다.</p>
      <PhoneWarning />
      <PhonePicks value={want ?? view.picks} onChange={(picks) => void change(picks)} />
    </Section>
  );
}

const WHEN: { mark: MarkPath; what: string; when: string }[] = [
  { mark: "day.deadline", what: "과제 · 장학 · 대외활동 마감, 학사일정", when: "PC 가 꺼져 있어도 정한 시각에" },
  { mark: "feature.briefing", what: "브리핑", when: "정한 시각에. PC 가 꺼져 있으면 건수만 적은 짧은 요약이 대신 옵니다" },
  { mark: "feature.assignments", what: "새 과제 · 새 글 · 새 장학 · 바뀐 일정", when: "PC 가 가져온 때. 밤 10시부터 아침 8시 사이에 온 것은 아침 8시에" },
];

function When() {
  return (
    <Section title="알림이 오는 때" icon={<CategoryIcon of="setting.notifications" />}>
      <ul className="divide-y divide-border">
        {WHEN.map((row) => (
          <li key={row.what} className="flex items-start gap-3 py-2.5">
            <CategoryIcon of={row.mark} className="mt-0.5 size-6" />
            <div className="grid flex-1 gap-x-4 sm:grid-cols-[220px_1fr]">
              <p className="text-[14px] font-semibold">{row.what}</p>
              <p className="text-[14px] text-muted">{row.when}</p>
            </div>
          </li>
        ))}
      </ul>
      <p className="hint">
        휴대폰에서 볼 것으로 고른 종류 가운데{" "}
        <Link href="/settings/notifications" className="font-semibold text-primary hover:underline">
          알림·브리핑
        </Link>
        에서 켜 둔 알림만 옵니다. PC 가 꺼진 사이에 낸 과제는 마감 알림이 그대로 올 수 있습니다.
      </p>
    </Section>
  );
}

function Sent({ view, apply }: { view: PhoneView; apply: ApplyPhone }) {
  const toast = useToast();
  const [ask, setAsk] = useState(false);
  const forget = async () => {
    setAsk(false);
    try {
      const v = await api.forgetPhones();
      apply(() => v);
      toast("모두 끊고 서버에서 지웠습니다", { tone: "success" });
    } catch (e) {
      toast(`지우지 못했습니다: ${say(e)}`, { tone: "error" });
    }
  };
  return (
    <Section title="서버에 올라가는 내용" icon={<CategoryIcon of="setting.sources" />}>
      {!(view.phones.length && view.consented) && <PhoneWarning />}
      <PhoneFacts />
      {view.consented && (
        <div className="mt-2 flex justify-end">
          <button type="button" className="btn btn-danger btn-sm" onClick={() => setAsk(true)}>
            모두 끊고 서버에서 지우기
          </button>
        </div>
      )}
      <Modal
        open={ask}
        onClose={() => setAsk(false)}
        size="sm"
        title="모두 끊고 서버에서 지울까요?"
        footer={
          <>
            <button type="button" className="btn" onClick={() => setAsk(false)}>
              취소
            </button>
            <button type="button" className="btn btn-danger" onClick={() => void forget()}>
              모두 지우기
            </button>
          </>
        }
      >
        <p className="text-[14px] text-muted">연결한 휴대폰과 서버에 올린 것이 바로 지워집니다. 이 PC 의 알림과 자료는 그대로입니다. 다시 쓰려면 처음부터 연결하면 됩니다.</p>
      </Modal>
    </Section>
  );
}
