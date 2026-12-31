"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { motion } from "motion/react";
import { Banner } from "@/components/ui/Feedback";
import { useToast } from "@/components/ui/Toast";
import { PhoneFacts, PhoneWarning } from "@/components/phone/PhoneFacts";
import { PhonePicks, PickedChips } from "@/components/phone/PhonePicks";
import { PhoneSky } from "@/components/phone/PhoneSky";
import { api } from "@/lib/api";
import { qrPath, spaced, type LinkedPhone, type PhoneCode, type PhonePick, type PhoneView } from "@/lib/phone";

// 휴대폰 연결 창의 안쪽 — 볼 것 고르기 → 안내와 동의 → QR 과 코드 → 이름과 숫자를 보고 허용 → 알림 켜기. 창(Modal)은 PhoneSection 이 연다.
// 휴대폰을 하나 더 연결할 때는 앞의 둘을 건너뛴다. 코드를 만든 뒤의 순서는 서버의 답(view)이 정한다.
// 창을 닫으면 코드도 거둔다 — 화면에 없는 코드로는 연결되지 않게.

const say = (e: unknown) => (e instanceof Error ? e.message : String(e));
/**
 * 새로 나온 내용으로 초점을 옮긴다 — 누른 버튼이 사라지거나 꺼져도 창 안에 머물고, 화면 낭독기가 새 내용을 읽는다.
 * 창을 막 열었을 때는 옮기지 않는다: 창(Modal)이 여는 버튼을 기억해 두었다가 닫을 때 그리로 돌려준다.
 */
const focusIn = (node: HTMLDivElement | null) => {
  const now = document.activeElement;
  if (node && (now === document.body || node.closest("[data-modal-panel]")?.contains(now))) node.focus({ preventScroll: true });
};
/** 새 단계는 맨 위부터 — 앞 단계에서 내려 둔 자리가 남으면 제목과 안내가 가려진다 */
const enter = (node: HTMLDivElement | null) => {
  node?.parentElement?.scrollTo(0, 0);
  focusIn(node);
};
const NO_RING = { outline: "none" }; // 누르는 곳이 아니라 읽기 시작하는 곳이다

function Step({ children }: { children: ReactNode }) {
  return (
    <motion.div
      ref={enter}
      tabIndex={-1}
      style={NO_RING}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", bounce: 0, visualDuration: 0.24 }}
    >
      {children}
    </motion.div>
  );
}

const Buttons = ({ children }: { children: ReactNode }) => <div className="mt-5 flex flex-wrap items-center justify-end gap-2">{children}</div>;

/** 서버의 답이나 방금 한 일로 화면의 상태를 바꾼다 — 그 전에 떠난 확인의 답은 버린다 */
export type ApplyPhone = (change: (v: PhoneView) => PhoneView) => void;

export function PhoneConnect({ view, apply, onClose }: { view: PhoneView; apply: ApplyPhone; onClose: () => void }) {
  const toast = useToast();
  // 아무것도 미리 골라 두지 않는다. 전에 고른 것이 있으면 그것부터 보여 준다
  const [step, setStep] = useState<"pick" | "agree" | "code">(view.consented && view.phones.length && view.picks.length ? "code" : "pick");
  const [picks, setPicks] = useState<PhonePick[]>(view.picks);
  const [again] = useState(!view.consented && view.phones.length > 0); // 안내가 바뀌어 다시 동의한다 — 연결은 그대로다
  const [code, setCode] = useState<(PhoneCode & { until: number }) | null>(null);
  const [left, setLeft] = useState(0);
  const [over, setOver] = useState<string | null>(null); // 코드를 더 쓸 수 없는 까닭
  const [linked, setLinked] = useState<LinkedPhone | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const alive = useRef(false); // 서버에 거둘 코드가 있다

  const make = useCallback(async () => {
    setBusy(true);
    setProblem(null);
    try {
      const c = await api.newPhoneCode();
      alive.current = true;
      setCode({ ...c, until: performance.now() + c.expiresIn * 1000 });
      setLeft(c.expiresIn);
      setOver(null);
      apply((v) => ({ ...v, code: { waiting: null } }));
    } catch (e) {
      setProblem(say(e));
    } finally {
      setBusy(false);
    }
  }, [apply]);

  const agree = async () => {
    setBusy(true);
    setProblem(null);
    try {
      const v = await api.putPhonePicks(picks, true);
      apply(() => v);
      if (again) {
        toast("휴대폰으로 이어서 보냅니다", { tone: "success" });
        return onClose();
      }
      setStep("code");
      await make();
    } catch (e) {
      setProblem(say(e));
      setBusy(false);
    }
  };

  // 고를 것이 없으면 열자마자 코드를 만든다. 한 박자 늦춘다 — 개발 모드가 효과를 두 번 돌려도 요청은 한 번
  const first = useRef({ make, ready: step === "code" });
  useEffect(() => {
    const { make: start, ready } = first.current;
    const id = window.setTimeout(() => ready && void start(), 0);
    return () => {
      window.clearTimeout(id);
      if (alive.current) void api.cancelPhoneCode().catch(() => {});
    };
  }, []);

  useEffect(() => {
    if (!code) return;
    const id = window.setInterval(() => setLeft(Math.max(0, Math.ceil((code.until - performance.now()) / 1000))), 500);
    return () => window.clearInterval(id);
  }, [code]);

  const answer = async (waiting: { name: string; check: string }, yes: boolean) => {
    setBusy(true);
    setProblem(null);
    try {
      if (yes) {
        const v = await api.allowPhone(waiting.check);
        apply(() => v);
        setLinked(v.phones.reduce((a, b) => (b.linkedAt > a.linkedAt ? b : a)));
      } else {
        await api.cancelPhoneCode();
        apply((v) => ({ ...v, code: null }));
        setOver("연결을 거절했습니다. 코드도 함께 없앴습니다.");
      }
      alive.current = false;
    } catch (e) {
      setProblem(say(e));
    } finally {
      setBusy(false);
    }
  };

  const trouble = problem && (
    <div ref={focusIn} tabIndex={-1} style={NO_RING} className="mb-3">
      <Banner tone="warn">{problem}</Banner>
    </div>
  );

  if (linked) return <Linked phone={view.phones.find((p) => p.id === linked.id) ?? linked} onClose={onClose} />;

  const waiting = view.code?.waiting;
  if (code && waiting && !over) {
    return (
      <Step key="ask">
        <PhoneSky state="waiting" />
        <h3 className="mt-2 text-center text-[17px] font-bold">이 휴대폰을 연결할까요?</h3>
        <div className="my-4 rounded-xl border border-border bg-surface-2 py-4 text-center">
          <p className="text-[14px] font-semibold text-muted">{waiting.name}</p>
          <p className="num text-[52px] leading-tight font-extrabold text-primary">{waiting.check}</p>
        </div>
        {trouble}
        <p className="text-[14px] text-muted">
          휴대폰 화면에 같은 숫자가 보이면 <b className="font-semibold text-text">허용</b>을 누르세요. 숫자가 다르거나 모르는 휴대폰이면 거절하세요.
        </p>
        <Buttons>
          <button type="button" className="btn" disabled={busy} onClick={() => void answer(waiting, false)}>
            거절
          </button>
          <button type="button" className="btn btn-primary min-w-24" disabled={busy} onClick={() => void answer(waiting, true)}>
            {busy && <span className="spin" aria-hidden />}
            허용
          </button>
        </Buttons>
      </Step>
    );
  }

  // 시간이 지났거나, 서버에서 코드가 없어졌거나(다른 곳에서 새로 만듦), 거절했다
  const ended = code && (over ?? (left <= 0 || (!view.code && !view.error) ? "시간이 지나 이 코드는 쓸 수 없습니다." : null));
  if (ended) {
    return (
      <Step key="over">
        <PhoneSky state="idle" />
        <p className="mt-2 text-center text-[15px] font-semibold">{ended}</p>
        {trouble}
        <Buttons>
          <button type="button" className="btn" onClick={onClose}>
            닫기
          </button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void make()}>
            {busy && <span className="spin" aria-hidden />}
            새 코드 만들기
          </button>
        </Buttons>
      </Step>
    );
  }

  if (code) return <CodeStep code={code} left={left} trouble={trouble ?? (view.error && <Banner tone="warn">{view.error}</Banner>)} />;

  if (step === "pick") {
    return (
      <Step key="pick">
        <h3 className="text-[17px] font-bold">휴대폰에서 볼 것을 골라 주세요</h3>
        <p className="mt-1 mb-1 text-[14px] text-muted">
          고른 것만 유니버스 서버에 올라가 휴대폰으로 갑니다. 그 알림도 함께 갑니다. 고르지 않은 것은 올리지 않습니다.
        </p>
        <PhonePicks value={picks} onChange={setPicks} />
        {/* 목록이 길어 창 아래에 붙여 둔다 — 고르는 동안에도 몇 가지인지와 [다음]이 보인다 */}
        <div className="sticky -bottom-5 -mx-5 -mb-5 flex items-center gap-2 border-t border-border bg-surface px-5 py-3 md:-mx-6 md:rounded-b-2xl md:px-6">
          <p className="mr-auto text-[13px] text-muted" role="status">
            {picks.length ? `${picks.length}가지를 골랐습니다` : "하나 이상 골라 주세요"}
          </p>
          <button type="button" className="btn" onClick={onClose}>
            취소
          </button>
          <button type="button" className="btn btn-primary" disabled={!picks.length} onClick={() => setStep("agree")}>
            다음
          </button>
        </div>
      </Step>
    );
  }

  if (step === "agree") {
    return (
      <Step key="agree">
        <h3 className="mb-2.5 text-[17px] font-bold">서버에 개인정보가 올라갑니다</h3>
        <PhoneWarning />
        <div className="mt-3 mb-1">
          <PickedChips value={picks} />
        </div>
        <PhoneFacts />
        <p className="hint mb-3">동의하지 않아도 앱은 지금 그대로 쓸 수 있습니다. 연결한 뒤에도 언제든 끄거나 끊고 서버에서 지울 수 있습니다.</p>
        {trouble}
        <Buttons>
          <button type="button" className="btn" disabled={busy} onClick={() => setStep("pick")}>
            이전
          </button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void agree()}>
            {busy && <span className="spin" aria-hidden />}
            {again ? "동의하고 이어서 쓰기" : "동의하고 연결하기"}
          </button>
        </Buttons>
      </Step>
    );
  }

  return (
    <Step key="make">
      {problem ? (
        <>
          {trouble}
          <Buttons>
            <button type="button" className="btn" onClick={onClose}>
              닫기
            </button>
            <button type="button" className="btn btn-primary" onClick={() => void make()}>
              다시 하기
            </button>
          </Buttons>
        </>
      ) : (
        <p className="flex items-center justify-center gap-2 py-16 text-[14px] text-muted" role="status">
          <span className="spin spin-dark" aria-hidden />
          연결 코드를 만드는 중…
        </p>
      )}
    </Step>
  );
}

const HOW = ["휴대폰 카메라로 QR 을 비추고, 뜨는 주소를 누릅니다", "휴대폰에 열린 화면에서 연결하기를 누릅니다", "이 창에 나온 휴대폰의 이름과 숫자를 보고 허용합니다"];

function CodeStep({ code, left, trouble }: { code: PhoneCode; left: number; trouble: ReactNode }) {
  const qr = useMemo(() => qrPath(code.url), [code.url]);
  return (
    <Step key="code">
      <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-start">
        <svg
          viewBox={`0 0 ${qr.size} ${qr.size}`}
          shapeRendering="crispEdges"
          role="img"
          aria-label="휴대폰을 연결하는 QR 코드"
          className="size-[212px] flex-none rounded-xl border border-border bg-surface text-text"
        >
          <path d={qr.d} fill="currentColor" />
        </svg>
        <div className="min-w-0 flex-1">
          <h3 className="text-[17px] font-bold">휴대폰 카메라로 찍어 주세요</h3>
          <ol className="mt-2 space-y-2 text-[14px] text-muted">
            {HOW.map((text, i) => (
              <li key={text} className="flex gap-2.5">
                <span className="num mt-px grid size-5 flex-none place-items-center rounded-full bg-surface-3 text-[11px] font-bold text-text">{i + 1}</span>
                {text}
              </li>
            ))}
          </ol>
        </div>
      </div>
      <div className="mt-5 rounded-xl bg-surface-2 px-4 py-3">
        <p className="text-[13px] text-muted">카메라로 찍기 어려우면 휴대폰에서 이 주소를 열고 코드를 넣으세요</p>
        <p className="mt-0.5 text-[14px] font-semibold break-all select-text">{code.url.replace(/^https?:\/\//, "").replace(/\/?#.*/, "")}</p>
        <p className="num mt-1 text-[28px] leading-tight font-extrabold tracking-[0.08em] text-primary select-text">{spaced(code.code)}</p>
      </div>
      {trouble && <div className="mt-3">{trouble}</div>}
      <p className="mt-3 flex items-center gap-2 text-[13px] text-muted">
        <span className="spin spin-dark" aria-hidden />
        휴대폰을 기다리는 중
        <span className="num ml-auto" aria-label={`남은 시간 ${Math.floor(left / 60)}분 ${left % 60}초`}>
          {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} 남음
        </span>
      </p>
    </Step>
  );
}

function Linked({ phone, onClose }: { phone: LinkedPhone; onClose: () => void }) {
  const test = useTestNotice();
  return (
    <Step key="linked">
      <PhoneSky state="linked" />
      <h3 className="mt-2 text-center text-[17px] font-bold">{phone.push ? "이제 휴대폰으로도 알림이 갑니다" : "연결했습니다. 알림은 휴대폰에서 켜 주세요"}</h3>
      <p className="mx-auto mt-1.5 max-w-[400px] text-center text-[14px] text-muted" role="status">
        {phone.push ? (
          <>{phone.name}에 시험 알림을 보내 잘 오는지 확인해 보세요.</>
        ) : (
          <>
            고른 것은 휴대폰에서 바로 볼 수 있습니다. 알림까지 받으려면 휴대폰 화면에서 <b className="font-semibold text-text">알림 켜기</b>를 누르세요. 아이폰은 먼저 홈 화면에 추가해야 합니다.
          </>
        )}
      </p>
      <Buttons>
        <button type="button" className="btn" onClick={onClose}>
          닫기
        </button>
        <button type="button" className="btn btn-primary" disabled={!phone.push || test.busy} onClick={() => void test.send()}>
          {test.busy ? <span className="spin" aria-hidden /> : !phone.push && <span className="spin" aria-hidden />}
          {phone.push ? "시험 알림 보내기" : "켜기를 기다리는 중"}
        </button>
      </Buttons>
    </Step>
  );
}

/** 시험 알림 — 알림을 켜 둔 휴대폰 모두에 */
export function useTestNotice() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      const { sent, failed } = await api.testPhone();
      if (sent) toast("시험 알림을 보냈습니다. 몇 초 안에 휴대폰에 뜹니다", { tone: "success" });
      else if (failed) toast("보내지 못했습니다. 휴대폰에서 유니버스를 열어 알림을 다시 켜 주세요", { tone: "error" });
      else toast("알림을 켠 휴대폰이 없습니다. 휴대폰에서 알림 켜기를 먼저 눌러 주세요", { tone: "error" });
    } catch (e) {
      toast(`보내지 못했습니다: ${say(e)}`, { tone: "error" });
    } finally {
      setBusy(false);
    }
  };
  return { busy, send };
}
