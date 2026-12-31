"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowRightIcon,
  CalendarCheckIcon,
  CloudIcon,
  DownloadSimpleIcon,
  PaperPlaneTiltIcon,
  TrashIcon,
  WarningIcon,
} from "@/components/ui/icons";
import { CategoryIcon } from "@/components/ui/CategoryIcon";
import { Page, PageHeader } from "@/components/ui/Layout";
import { Banner } from "@/components/ui/Feedback";
import { Chip } from "@/components/ui/Chip";
import { ProgressBar } from "@/components/ui/Progress";
import { useToast } from "@/components/ui/Toast";
import { useAppData } from "@/components/app/AppData";
import { DEFAULT_CATEGORIES } from "@/components/events/EventForm";
import { EngineBar } from "@/components/chat/EngineBar";
import { ExternalSetup } from "@/components/chat/ExternalSetup";
import { closeQuery, navigateQuery, useQueryValue } from "@/lib/useQueryState";
import { api } from "@/lib/api";
import { canSend, CHAT_EXAMPLES, engineOf } from "@/lib/chat";
import type { ChatEngine, ChatLocalModel, ChatMsg, ChatPreview, ChatStatus, ChatTurn, PreviewEdits } from "@/lib/chat";
import type { CategoryInfo, CategoryKey } from "@/lib/types";
import { addDays, fmtDateTime, fmtTime, parseLocal, toDateStr, toInputDateTime } from "@/lib/dates";

// /chat — 날짜 구분선이 있는 전체 내역 + 같은 입력창(14-5). 쓰기는 미리보기 카드를 확인해야만 실행된다(14-4).
// 메시지는 서버(F9_Chat_agent)가 만들어 저장한다 — 화면은 받은 것을 붙인다. 다만 보낸 말은 답을 기다리는 동안
// 먼저 내 말풍선으로 그려 두고(그 아래 '답을 만드는 중'), 서버가 저장한 메시지가 오면 그 자리에서 바꿔 끼운다(14-7).
//
// 답하는 곳은 둘이고, 입력창 위 막대(EngineBar)에서 고른다(14-9):
//   이 PC 안에서  내장 모델 — 기본. 모델 파일은 처음 한 번, 사용자가 눌렀을 때만 내려받는다(ModelSetup).
//   외부 AI       사용자가 동의하고 자기 API 키를 넣었을 때만(ExternalSetup, ?external=1). 메시지마다 어느 엔진으로 보낼지 적어 보낸다.
// 한쪽이 실패해도 다른 쪽으로 넘기지 않는다 — 어디로 보낼지는 사용자가 고른 그대로다.

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** 화면에 그리는 메시지 — k 는 화면 key. 먼저 그린 내 말풍선을 서버 메시지로 바꿔 끼워도 key 가 그대로라 다시 나타나지 않는다 */
type Row = ChatMsg & { k?: string };

/** 서버가 돌려준 메시지 — 같은 id 는 바꿔 끼우고(화면 key 는 그대로), 새 것은 뒤에 붙인다 */
function merge(xs: Row[], incoming: ChatMsg[]): Row[] {
  const byId = new Map(incoming.map((m) => [m.id, m]));
  const have = new Set(xs.map((x) => x.id));
  return [
    ...xs.map((x) => {
      const n = byId.get(x.id);
      return n ? { ...n, k: x.k } : x;
    }),
    ...incoming.filter((m) => !have.has(m.id)),
  ];
}

/** 409 중 서버 상태가 이미 바뀐 경우(만료·이미 처리) — 이력을 다시 받아 카드 상태를 맞춘다 */
const isStale = (msg: string) => msg.includes("만료") || msg.includes("이미 처리");

/** pending 이지만 expiresAt('YYYY-MM-DDTHH:MM:SS' 로컬)이 지났으면 서버를 기다리지 않고 만료로 그린다 */
function shownState(m: ChatPreview, now: number): ChatPreview["state"] {
  if (m.state !== "pending" || !now || !m.expiresAt) return m.state;
  const t = parseLocal(m.expiresAt).getTime();
  return Number.isFinite(t) && t <= now ? "expired" : m.state;
}

export default function ChatPage() {
  const toast = useToast();
  const { status: appStatus, refresh } = useAppData();
  const categories = appStatus?.categories ?? DEFAULT_CATEGORIES;
  const q = useQueryValue("q");
  const [msgs, setMsgs] = useState<Row[]>([]);
  const [chatStatus, setChatStatus] = useState<ChatStatus | null>(null);
  const [local, setLocal] = useState<ChatLocalModel | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [text, setText] = useState("");
  const [thinking, setThinking] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const sentQ = useRef(false);
  const busy = useRef(false);
  const refocus = useRef(false);
  const load = useRef<Promise<ChatStatus> | null>(null);
  const [now, setNow] = useState(0);
  /** 외부 AI 로 보내기 전 확인(학번 · 비밀번호처럼 보이는 글) — 이 동안은 아무것도 저장 · 전송되지 않았다 */
  const [hold, setHold] = useState<{ text: string; warn: NonNullable<ChatTurn["warn"]> } | null>(null);
  const setupOpen = useQueryValue("external") === "1";
  /** '외부 AI' 칸을 눌러서 연 창인가 — 그러면 연결이 확인되는 대로 외부 AI 로 바꾼다 */
  const [useAfter, setUseAfter] = useState(false);

  const engine = engineOf(chatStatus);
  /** 보내는 순간의 엔진 — send 가 다시 만들어지지 않게 ref 로 읽는다 */
  const engineRef = useRef<ChatEngine>("local");
  const localReady = canSend(chatStatus, "local");
  const ready = canSend(chatStatus, engine);
  const locked = !ready || thinking || hold !== null;

  /** 지금 화면의 메시지 — send 가 실패했을 때 서버 이력과 견준다(send 를 다시 만들지 않게 ref 로) */
  const msgsRef = useRef<Row[]>([]);
  useEffect(() => {
    msgsRef.current = msgs;
  }, [msgs]);

  /** 서버가 준 대화 상태를 화면에 맞춘다 */
  const applyStatus = useCallback((s: ChatStatus) => {
    engineRef.current = engineOf(s);
    setChatStatus(s);
    setLocal(s.local ?? null);
  }, []);

  useEffect(() => {
    let alive = true;
    const st = api.chatStatus().catch((): ChatStatus => ({ available: false, llmConfigured: false }));
    const hist = api.chatMessages().catch((e) => {
      toast(errText(e), { tone: "error" });
      return { messages: [] as ChatMsg[] };
    });
    load.current = Promise.all([st, hist]).then(([s, h]) => {
      if (alive) {
        applyStatus(s);
        setMsgs((xs) => merge(h.messages, xs));
        setLoaded(true);
      }
      return s;
    });
    return () => {
      alive = false;
    };
  }, [toast, applyStatus]);

  // 모델을 내려받는 동안 진행 상황을 1.5초마다 다시 받는다. 끝나면 상태를 새로 받아 입력창을 푼다.
  const downloading = local?.state === "downloading";
  useEffect(() => {
    if (!downloading) return;
    let alive = true;
    const iv = window.setInterval(() => {
      api
        .chatModel()
        .then((m) => {
          if (!alive) return;
          setLocal(m);
          if (m.state !== "downloading")
            return api.chatStatus().then((s) => {
              if (alive) applyStatus(s);
            });
        })
        .catch(() => {});
    }, 1500);
    return () => {
      alive = false;
      window.clearInterval(iv);
    };
  }, [downloading, applyStatus]);

  const startDownload = async () => {
    try {
      setLocal(await api.chatModelDownload());
    } catch (e) {
      toast(errText(e), { tone: "error" });
    }
  };

  const stopDownload = async () => {
    try {
      setLocal(await api.chatModelCancel());
    } catch (e) {
      toast(errText(e), { tone: "error" });
    }
  };

  // 미리보기 만료 판정용 시계 (15초)
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const t0 = window.setTimeout(tick, 0);
    const iv = window.setInterval(tick, 15000);
    return () => {
      window.clearTimeout(t0);
      window.clearInterval(iv);
    };
  }, []);

  /** t 를 보낸다. 어느 엔진으로 보낼지는 보내는 순간에 고른 것(engineRef) — confirmPii 는 '그래도 보내기'를 눌렀을 때만 */
  const send = useCallback(async (t: string, opts?: { engine?: ChatEngine; confirmPii?: boolean }) => {
    if (busy.current) return;
    busy.current = true;
    const eng = opts?.engine ?? engineRef.current;
    setText("");
    // 답을 기다리는 동안 보낸 말을 먼저 보여 준다 — 서버가 저장한 메시지(echo)가 오면 이 말풍선 자리에 바꿔 끼운다
    const tempId = `local-u-${Date.now()}`;
    setMsgs((m) => [...m, { id: tempId, k: tempId, role: "user", text: t, at: toInputDateTime(new Date()), engine: eng }]);
    setThinking(true);
    try {
      const res = await api.chat(t, { engine: eng, confirmPii: opts?.confirmPii });
      if (res.warn) {
        // 외부 AI 로 보내기 전 확인 — 서버는 아직 저장하지도 보내지도 않았다. 먼저 그린 말풍선을 거두고 확인 카드를 띄운다
        setMsgs((m) => m.filter((x) => x.id !== tempId));
        setHold({ text: t, warn: res.warn });
        return;
      }
      const echo = res.messages.find((x) => x.role === "user");
      setMsgs((m) =>
        merge(echo ? m.map((x) => (x.id === tempId ? { ...echo, k: tempId } : x)) : m.filter((x) => x.id !== tempId), res.messages),
      );
    } catch (e) {
      // 외부 AI 가 실패해도 내장 모델로 넘기지 않는다 — 사용자가 고른 곳으로만 보낸다.
      // 먼저 그린 말풍선은 서버에 남은 것에 맞춘다:
      //   모델이 답하지 못했다 — 사용자 메시지는 저장돼 있다(service.turn · external_turn.turn). 그 메시지로 바꿔 끼우고 아래에 이유를 적는다.
      //   저장 전에 막혔다(연결이 지워졌다 · 값이 틀렸다) — 아무것도 남지 않았다. 말풍선을 거두고 글을 입력창에 돌려준다('보냄'으로 보이면 안 된다).
      const msg = errText(e);
      const known = new Set(msgsRef.current.map((x) => x.id));
      const hist = await api.chatMessages().then(
        (h) => h.messages,
        () => null, // 이력도 못 받았다 — 어느 쪽인지 모르니 말풍선을 그대로 둔다
      );
      const echo = hist ? [...hist].reverse().find((x) => x.role === "user" && x.text === t && !known.has(x.id)) : undefined;
      if (hist && !echo) {
        setMsgs((m) => m.filter((x) => x.id !== tempId));
        setText((cur) => cur || t);
        // 답하는 곳의 상태가 화면과 달라졌을 수 있다(다른 곳에서 연결을 지웠다)
        api.chatStatus().then(applyStatus, () => {});
      } else {
        const fail: Row = { id: `local-${Date.now()}`, role: "system", text: msg, at: toInputDateTime(new Date()), failed: true };
        setMsgs((m) => [...(echo ? m.map((x) => (x.id === tempId ? { ...echo, k: tempId } : x)) : m), fail]);
      }
      toast(msg, { tone: "error" });
    } finally {
      busy.current = false;
      refocus.current = true;
      setThinking(false);
    }
  }, [toast, applyStatus]);

  // ?q= (대시보드 대화 카드) — 이력·상태를 받은 뒤 한 번만 보낸다. 쓸 수 없으면 입력창에만 넣어 둔다.
  useEffect(() => {
    if (!q || sentQ.current || !load.current) return;
    sentQ.current = true;
    load.current.then((s) => {
      const eng = engineOf(s);
      if (canSend(s, eng)) send(q, { engine: eng });
      else setText(q);
    });
  }, [q, send]);

  /** 동의 · 연결 · 엔진이 바뀌었다 — 받은 상태로(없으면 다시 받아) 화면을 맞추고, 대시보드 타일이 쓰는 앱 상태도 새로 받는다 */
  const syncStatus = useCallback(
    (s?: ChatStatus) => {
      (s ? Promise.resolve(s) : api.chatStatus()).then(applyStatus).catch(() => {});
      refresh().catch(() => {});
    },
    [applyStatus, refresh],
  );

  const openSetup = (thenUse: boolean) => {
    setUseAfter(thenUse);
    navigateQuery({ external: "1" }, "push");
  };

  /** 보내기 전 확인을 거둔다 — 쓰던 글은 입력창으로 돌려준다 */
  const dropHold = () => {
    if (!hold) return;
    setText(hold.text);
    setHold(null);
    refocus.current = true;
  };

  /** 답하는 곳 고르기 — 외부 AI 가 아직 준비되지 않았으면(동의 · 연결 전) 그 창부터 연다 */
  const pickEngine = async (next: ChatEngine) => {
    if (next === engine || thinking) return;
    if (next === "external" && !chatStatus?.external?.ready) {
      openSetup(true);
      return;
    }
    dropHold();
    try {
      syncStatus(await api.chatEngine(next));
    } catch (e) {
      toast(errText(e), { tone: "error" });
    }
  };

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [msgs, thinking, hold]);

  // 보내는 동안(또는 보내기 전 확인을 띄운 동안) 잠갔던 입력창으로 포커스를 돌려준다
  useEffect(() => {
    if (!thinking && !hold && refocus.current) {
      refocus.current = false;
      input.current?.focus();
    }
  }, [thinking, hold]);

  const clear = async () => {
    try {
      await api.chatClear();
      setMsgs([]);
    } catch (e) {
      toast(errText(e), { tone: "error" });
    }
  };

  const resync = () =>
    api
      .chatMessages()
      .then((h) => setMsgs((m) => merge(m, h.messages)))
      .catch(() => {});

  const fail = (e: unknown) => {
    const msg = errText(e);
    toast(msg, { tone: "error" });
    if (isStale(msg)) return resync();
  };

  const confirm = async (id: string, edits?: PreviewEdits) => {
    let res: { messages: ChatMsg[] };
    try {
      res = await api.chatConfirm(id, edits);
    } catch (e) {
      await fail(e);
      return;
    }
    setMsgs((m) => merge(m, res.messages));
    const sys = res.messages.filter((x) => x.role === "system").map((x) => x.text);
    toast(sys.join(" · ") || "처리했습니다", { tone: "success" });
    // 캘린더 새로고침 실패는 등록 결과와 별개 — 오류 토스트를 띄우지 않는다
    refresh().catch(() => {});
  };

  const cancel = async (id: string) => {
    try {
      const res = await api.chatCancel(id);
      setMsgs((m) => merge(m, res.messages));
    } catch (e) {
      await fail(e);
    }
  };

  return (
    <Page>
      <PageHeader
        icon={<CategoryIcon of="feature.chat" />}
        title="대화"
        actions={
          <button type="button" className="btn btn-ghost btn-sm" onClick={clear}>
            <TrashIcon aria-hidden />
            대화 지우기
          </button>
        }
      />
      {/* 내장 모델 준비 — '이 PC 안에서'를 골랐을 때만. 외부 AI 로 답하는 동안에는 모델 파일이 없어도 된다 */}
      {chatStatus && engine === "local" && !localReady && (
        <div className="mb-4">
          {local && local.state !== "off" ? (
            <ModelSetup m={local} onDownload={startDownload} onStop={stopDownload} />
          ) : (
            <Banner tone="neutral">{chatStatus.error ? `대화 기능을 불러오지 못했습니다 — ${chatStatus.error}` : "이 PC 에서는 대화를 꺼 두었습니다"}</Banner>
          )}
        </div>
      )}
      <div className="card flex min-h-[60vh] flex-col">
        <div className="flex-1 space-y-3 p-4 md:p-6" aria-live="polite">
          {loaded && msgs.length === 0 && (
            <div className="py-10 text-center">
              <p className="mb-3 text-[14px] text-muted">이렇게 물어보세요</p>
              <div className="flex flex-wrap justify-center gap-2">
                {CHAT_EXAMPLES.map((e) => (
                  <button key={e} type="button" className="btn btn-sm" disabled={locked} onClick={() => send(e)}>
                    {e}
                  </button>
                ))}
              </div>
            </div>
          )}
          <AnimatePresence initial={false}>
            {msgs.map((m, i) => {
              const day = m.at.slice(0, 10);
              const divider = i === 0 || msgs[i - 1].at.slice(0, 10) !== day;
              return (
                <motion.div key={m.k ?? m.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
                  {divider && (
                    <p className="my-4 flex items-center gap-3 text-[12px] font-semibold text-faint">
                      <span className="h-px flex-1 bg-border" />
                      {fmtDateTime(parseLocal(day), false)}
                      <span className="h-px flex-1 bg-border" />
                    </p>
                  )}
                  {m.role === "preview" ? (
                    // state 가 바뀌면(확인·취소·만료) 서버가 준 최종값으로 다시 그린다
                    (() => {
                      const st = shownState(m, now);
                      return <PreviewCard key={st} m={st === m.state ? m : { ...m, state: st }} categories={categories} onConfirm={confirm} onCancel={cancel} />;
                    })()
                  ) : (
                    <Message m={m} />
                  )}
                </motion.div>
              );
            })}
          </AnimatePresence>
          {thinking && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
              <Thinking engine={engine} local={!!chatStatus?.local} />
            </motion.div>
          )}
          {hold && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
              <PiiHold
                text={hold.text}
                warn={hold.warn.text}
                onBack={dropHold}
                onSend={() => {
                  // 그 사이 외부 AI 연결을 지웠으면 보내지 않는다 — 글만 입력창으로 돌려준다
                  if (engineRef.current !== "external") return dropHold();
                  const t = hold.text;
                  setHold(null);
                  send(t, { engine: "external", confirmPii: true });
                }}
              />
            </motion.div>
          )}
          {/* 아래 고정 입력 영역(sticky)에 마지막 말풍선이 가리지 않게 — 맨 끝으로 내릴 때 그 높이만큼 더 내린다 */}
          <div ref={end} className="scroll-mb-44" />
        </div>
        <div className="sticky bottom-0 rounded-b-xl border-t border-border bg-surface">
          <div className="px-3 pt-2.5">
            <EngineBar status={chatStatus} engine={engine} disabled={thinking} onPick={pickEngine} onSetup={() => openSetup(false)} />
          </div>
          <form
            className="flex gap-2 p-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (!locked && text.trim()) send(text.trim());
            }}
          >
            <label htmlFor="chat-in" className="sr-only">
              메시지
            </label>
            <textarea
              id="chat-in"
              ref={input}
              rows={1}
              className="field min-h-[42px] flex-1 resize-none py-2.5"
              placeholder="다음 주 목요일 발표 리허설 저녁 8시"
              value={text}
              disabled={locked}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  if (!locked && text.trim()) send(text.trim());
                }
              }}
            />
            <button type="submit" className="btn btn-primary btn-icon" aria-label="보내기" disabled={locked || !text.trim()}>
              <PaperPlaneTiltIcon aria-hidden />
            </button>
          </form>
        </div>
      </div>
      <ExternalSetup open={setupOpen} onClose={() => closeQuery(["external"])} useAfter={useAfter} engine={engine} onStatus={syncStatus} />
    </Page>
  );
}

/** 2889513984 → "2.7GB" */
const fmtGB = (n?: number | null) => (typeof n === "number" ? `${(n / 1024 ** 3).toFixed(1)}GB` : "");
const DOWNLOAD_STEP: Record<string, string> = { server: "실행 파일 받는 중", model: "모델 파일 받는 중", verify: "받은 파일 확인 중" };

/** 내장 모델 준비 — 아직 없으면 [모델 내려받기], 받는 중이면 진행 막대. 준비됐으면 아무것도 그리지 않는다 */
function ModelSetup({ m, onDownload, onStop }: { m: ChatLocalModel; onDownload: () => Promise<void>; onStop: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    try {
      await fn();
    } finally {
      setBusy(false);
    }
  };

  if (m.state === "unsupported") return <Banner tone="neutral">{m.message ?? "이 PC 에서는 대화 모델을 쓸 수 없습니다"}</Banner>;

  if (m.state === "downloading") {
    const p = m.progress;
    const pct = p && p.total > 0 ? Math.floor((p.done / p.total) * 100) : 0;
    return (
      <div className="card p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[14px]">
          <span className="font-semibold">{DOWNLOAD_STEP[p?.what ?? ""] ?? "내려받는 중"}</span>
          <span className="num text-muted">
            {pct}%{p?.what === "model" ? ` · ${fmtGB(p.done)} / ${fmtGB(p.total)}` : ""}
          </span>
        </div>
        <ProgressBar value={p?.done ?? 0} max={p?.total ?? 0} label="대화 모델 내려받기" />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-[13px] text-muted">다른 화면으로 가도 계속 받습니다. 멈췄다가 다시 받으면 이어서 받습니다.</p>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(onStop)}>
            멈춤
          </button>
        </div>
      </div>
    );
  }

  if (m.state !== "absent") return null;
  return (
    <Banner
      tone="primary"
      action={
        <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => run(onDownload)}>
          <DownloadSimpleIcon aria-hidden />
          모델 내려받기{m.model?.bytes ? ` (${fmtGB(m.model.bytes)})` : ""}
        </button>
      }
    >
      대화는 이 PC 안에서 도는 모델이 답합니다. 처음 한 번 모델 파일을 내려받아야 합니다.
      <span className="mt-1 block font-normal">답하는 동안 메모리를 4GB쯤 씁니다. 메모리가 8GB인 PC 라면 다른 프로그램을 닫고 쓰는 것이 좋습니다.</span>
      <span className="mt-1 block font-normal">내려받지 않고 쓰려면 아래에서 &apos;외부 AI&apos;를 고르세요 — 내 API 키가 필요합니다.</span>
      {m.error && <span className="mt-1 block font-normal">{m.error}</span>}
    </Banner>
  );
}

/** 외부 AI 로 보내기 전 확인 — 학번 · 비밀번호처럼 보이는 글이 있을 때. 고르기 전에는 저장도 전송도 하지 않는다(F9-R48) */
function PiiHold({ text, warn, onBack, onSend }: { text: string; warn: string; onBack: () => void; onSend: () => void }) {
  return (
    <div role="group" aria-label="보내기 전 확인" className="ml-auto w-full max-w-[460px] rounded-2xl border border-warn-line bg-warn-soft p-4 text-[14px]">
      <p className="mb-1 flex items-center gap-2 font-bold text-warn-text">
        <WarningIcon className="size-4 flex-none" aria-hidden />
        보내기 전에 확인해 주세요
      </p>
      <p className="text-warn-text">{warn}</p>
      <p tabIndex={0} className="mt-2 max-h-32 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-surface px-3 py-2 text-[13px] text-muted">{text}</p>
      <p className="mt-2 text-[12px] text-warn-text">아직 저장하지도 보내지도 않았습니다.</p>
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        <button type="button" className="btn btn-sm" onClick={onSend}>
          그래도 보내기
        </button>
        <button type="button" className="btn btn-primary btn-sm" autoFocus onClick={onBack}>
          보내지 않기
        </button>
      </div>
    </div>
  );
}

/** 답을 기다리는 동안 — 상대 말풍선 자리에 점 세 개 · '답을 만드는 중' · 기다린 초. 내장 모델이면 CPU 로 계산해 오래 걸린다고 알린다 */
function Thinking({ engine, local }: { engine: ChatEngine; local: boolean }) {
  const [sec, setSec] = useState(0);
  useEffect(() => {
    const t0 = Date.now();
    const iv = window.setInterval(() => setSec(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => window.clearInterval(iv);
  }, []);
  return (
    <div role="status" className="w-fit max-w-[85%] rounded-2xl rounded-bl-md bg-surface-3 px-4 py-3 text-[14px]">
      <p className="flex items-center gap-2 font-semibold">
        <span className="flex items-center gap-1" aria-hidden>
          <span className="size-1.5 animate-bounce rounded-full bg-muted" />
          <span className="size-1.5 animate-bounce rounded-full bg-muted [animation-delay:0.15s]" />
          <span className="size-1.5 animate-bounce rounded-full bg-muted [animation-delay:0.3s]" />
        </span>
        {engine === "external" ? "외부 AI 가 답을 만드는 중" : "답을 만드는 중"}
        {/* 초는 1초마다 바뀌므로 화면 읽기 프로그램이 매번 읽지 않게 숨긴다 */}
        {sec > 0 && (
          <span className="num font-normal text-faint" aria-hidden>
            {sec}초
          </span>
        )}
      </p>
      {engine === "local" && local && <p className="mt-1 text-[13px] text-muted">이 PC 에서 계산해 수십 초 걸릴 수 있습니다</p>}
    </div>
  );
}

function Message({ m }: { m: Exclude<ChatMsg, ChatPreview> }) {
  if (m.role === "user")
    return (
      <div className="ml-auto w-fit max-w-[80%]">
        <p className="rounded-2xl rounded-br-md bg-primary px-4 py-2 text-[14px] text-on-primary">{m.text}</p>
        {/* 밖으로 나간 질문은 표시해 둔다 — 한 대화에 두 엔진이 섞여도 어느 글이 나갔는지 알 수 있게 */}
        {m.engine === "external" && (
          <p className="mt-1 flex items-center justify-end gap-1 text-[12px] text-faint">
            <CloudIcon className="size-3" aria-hidden />
            외부 AI 로 보냄
          </p>
        )}
      </div>
    );
  if (m.role === "system")
    return m.failed ? (
      // 답을 받지 못했다 — 실행 기록(등록했습니다 …)과 헷갈리지 않게 다른 아이콘 · 색으로
      <p className="flex items-center justify-center gap-1.5 text-[12px] text-warn-text">
        <WarningIcon className="size-3.5 flex-none" aria-hidden />
        {m.text}
      </p>
    ) : (
      <p className="flex items-center justify-center gap-1.5 text-[12px] text-faint">
        <CalendarCheckIcon className="size-3.5" aria-hidden />
        {m.text}
      </p>
    );
  const ext = m.engine === "external";
  return (
    <div className="w-fit max-w-[85%] rounded-2xl rounded-bl-md bg-surface-3 px-4 py-3 text-[14px]">
      {/* 내장 모델의 답은 목록 카드의 머리말(한 줄)이라 굵게, 외부 AI 의 답은 여러 줄 글이라 줄바꿈을 살려 보통 굵기로 — 글자 그대로 그린다(마크다운 · 링크로 바꾸지 않는다) */}
      <p className={ext ? "whitespace-pre-wrap break-words leading-relaxed" : "font-semibold"}>{m.text}</p>
      {m.list && m.list.length > 0 && (
        <ul className="mt-2 space-y-1">
          {m.list.map((x, i) => {
            const row = (
              <>
                <span className="font-medium">{x.title}</span>
                <span className="num text-muted">{x.when}</span>
                <span className="text-faint">{x.sub}</span>
              </>
            );
            return (
              <li key={`${i}-${x.title}`}>
                {x.href ? (
                  <Link href={x.href} className="flex gap-3 rounded hover:underline">
                    {row}
                  </Link>
                ) : (
                  <span className="flex gap-3">{row}</span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {m.link && (
        <Link href={m.link.href} className="mt-2 inline-flex items-center gap-1 font-semibold text-primary hover:underline">
          {m.link.label}
          <ArrowRightIcon className="size-3.5" aria-hidden />
        </Link>
      )}
      {/* 외부 AI 의 답이 읽은 화면들 — 숫자를 원래 화면에서 확인할 수 있게 */}
      {m.links && m.links.length > 0 && (
        <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {m.links.map((l) => (
            <Link key={l.href} href={l.href} className="inline-flex items-center gap-1 font-semibold text-primary hover:underline">
              {l.label}
              <ArrowRightIcon className="size-3.5" aria-hidden />
            </Link>
          ))}
        </p>
      )}
      {ext && (
        <p className="mt-2 flex items-center gap-1 text-[12px] text-faint">
          <CloudIcon className="size-3 flex-none" aria-hidden />
          <span className="min-w-0 break-all">외부 AI{m.model ? ` · ${m.model}` : ""}</span>
        </p>
      )}
    </div>
  );
}

const CATEGORY_KEYS: CategoryKey[] = ["personal", "study", "team", "etc"];
const CARD_TITLE: Record<ChatPreview["kind"], string> = { create: "이렇게 등록할까요?", update: "이렇게 바꿀까요?", delete: "이 일정을 삭제할까요?" };
const DONE_LABEL: Record<ChatPreview["kind"], string> = { create: "등록함", update: "바꿈", delete: "삭제함" };

/** 읽기 전용 일시 — 종일은 end(exclusive) 하루 전까지, 시각은 같은 날이면 끝 시각만 */
function fmtWhen(start: string, end: string, allDay: boolean): string {
  const s = parseLocal(start);
  if (allDay) {
    const last = end ? addDays(parseLocal(end), -1) : s;
    return last > s ? `${fmtDateTime(s, false)} ~ ${fmtDateTime(last, false)}` : fmtDateTime(s, false);
  }
  if (!end) return fmtDateTime(s);
  const e = parseLocal(end);
  return start.slice(0, 10) === end.slice(0, 10) ? `${fmtDateTime(s)}~${fmtTime(e)}` : `${fmtDateTime(s)} ~ ${fmtDateTime(e)}`;
}

/** 'YYYY-MM-DD' ± n일 */
const shiftDate = (d: string, n: number) => toDateStr(addDays(parseLocal(d), n));

/** 시각 일정의 끝 — 시작 날짜 + 고른 시각. 시작 시각 이하이면 다음 날로 넘긴다(자정 넘김) */
function endAt(start: string, time: string): string {
  const day = start.slice(0, 10);
  return time <= start.slice(11, 16) ? `${shiftDate(day, 1)}T${time}` : `${day}T${time}`;
}

/** 미리보기 카드 — 확인 전에는 아무것도 바뀌지 않는다. 고친 값은 확인할 때 서버로 같이 보낸다 */
function PreviewCard({
  m,
  categories,
  onConfirm,
  onCancel,
}: {
  m: ChatPreview;
  categories: Record<CategoryKey, CategoryInfo>;
  onConfirm: (id: string, edits?: PreviewEdits) => Promise<void>;
  onCancel: (id: string) => Promise<void>;
}) {
  const [title, setTitle] = useState(m.title);
  const [start, setStart] = useState(m.start);
  // 종일이면 화면에는 끝 날짜를 포함(inclusive)으로 — 서버 값(exclusive) 하루 전, 시작보다 앞서면 시작으로
  const [end, setEnd] = useState(() => {
    if (!m.allDay) return m.end;
    const last = m.end ? shiftDate(m.end, -1) : m.start;
    return last < m.start ? m.start : last;
  });
  const [category, setCategory] = useState<CategoryKey>(m.category);
  const [saving, setSaving] = useState(false);
  const allDay = m.allDay;
  const done = m.state !== "pending";
  const off = done || saving;
  const isDelete = m.kind === "delete";
  const labelOf = (k: string) => categories[k as CategoryKey]?.label ?? k;

  const run = async (fn: () => Promise<void>) => {
    if (saving) return;
    setSaving(true);
    try {
      await fn();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className={`w-full max-w-[460px] rounded-2xl border-2 p-4 ${done ? "border-border bg-surface-2" : "border-primary bg-surface"}`}>
      <p className="mb-3 flex flex-wrap items-center gap-2 text-[14px] font-bold">
        {CARD_TITLE[m.kind]}
        {m.state === "confirmed" && <Chip tone="ok">{DONE_LABEL[m.kind]}</Chip>}
        {m.state === "canceled" && <Chip>취소함</Chip>}
        {m.state === "expired" && <Chip tone="warn">만료됨 — 다시 말씀해 주세요</Chip>}
      </p>
      {m.kind === "update" && m.before && (
        <p className="mb-3 text-[13px] text-muted">
          <span className="text-faint">바꾸기 전 </span>
          <span className="line-through">
            {m.before.title} · {fmtWhen(m.before.start, m.before.end, m.before.allDay)} · {labelOf(m.before.category)}
          </span>
        </p>
      )}
      {isDelete ? (
        <dl className="grid grid-cols-[48px_1fr] gap-x-3 gap-y-2 text-[14px]">
          <dt className="text-muted">제목</dt>
          <dd className="font-medium">{m.title}</dd>
          <dt className="text-muted">일시</dt>
          <dd className="num">{fmtWhen(m.start, m.end, m.allDay)}</dd>
          <dt className="text-muted">분류</dt>
          <dd>{m.categoryLabel || labelOf(m.category)}</dd>
        </dl>
      ) : (
        <dl className="grid grid-cols-[48px_1fr] gap-x-3 gap-y-2 text-[14px]">
          <dt className="text-muted">제목</dt>
          <dd>
            <input className="field field-sm" value={title} onChange={(e) => setTitle(e.target.value)} disabled={off} aria-label="제목" />
          </dd>
          <dt className="text-muted">일시</dt>
          <dd className="flex flex-wrap gap-1">
            {allDay ? (
              <>
                <input
                  type="date"
                  className="field field-sm w-auto"
                  value={start}
                  onChange={(e) => {
                    const v = e.target.value;
                    setStart(v);
                    if (v) setEnd((x) => (x < v ? v : x));
                  }}
                  disabled={off}
                  aria-label="시작"
                />
                <input
                  type="date"
                  className="field field-sm w-auto"
                  value={end}
                  min={start}
                  onChange={(e) => {
                    const v = e.target.value;
                    if (v) setEnd(v < start ? start : v);
                  }}
                  disabled={off}
                  aria-label="끝 (포함)"
                />
              </>
            ) : (
              <>
                <input
                  type="datetime-local"
                  className="field field-sm w-auto"
                  value={start}
                  onChange={(e) => {
                    const v = e.target.value;
                    setStart(v);
                    // 끝은 시각만 고치므로 날짜는 시작 날짜를 따른다 (시작 시각 이하이면 다음 날)
                    if (v) setEnd((x) => endAt(v, x.slice(11, 16)));
                  }}
                  disabled={off}
                  aria-label="시작"
                />
                <span className="flex flex-col">
                  <input
                    type="time"
                    className="field field-sm w-auto"
                    value={end.slice(11, 16)}
                    onChange={(e) => {
                      const v = e.target.value;
                      if (v) setEnd(endAt(start, v));
                    }}
                    disabled={off}
                    aria-label="끝"
                    aria-describedby={end.slice(0, 10) !== start.slice(0, 10) ? `${m.id}-end-day` : undefined}
                  />
                  {end.slice(0, 10) !== start.slice(0, 10) && (
                    <span id={`${m.id}-end-day`} className="mt-0.5 text-[12px] text-faint">
                      끝 {fmtDateTime(parseLocal(end), false)}
                    </span>
                  )}
                </span>
              </>
            )}
          </dd>
          <dt className="text-muted">분류</dt>
          <dd>
            <select className="field field-sm w-auto" value={category} onChange={(e) => setCategory(e.target.value as CategoryKey)} disabled={off} aria-label="분류">
              {CATEGORY_KEYS.map((k) => (
                <option key={k} value={k}>
                  {labelOf(k)}
                </option>
              ))}
            </select>
          </dd>
        </dl>
      )}
      {m.conflict && !done && (
        <Banner tone="warn" className="mt-3" icon={<WarningIcon aria-hidden />}>
          {m.conflict}
        </Banner>
      )}
      {m.warning && !done && (
        <Banner tone="warn" className="mt-3" icon={<WarningIcon aria-hidden />}>
          {m.warning}
        </Banner>
      )}
      {!done && (
        <div className="mt-3 flex justify-end gap-2">
          <button type="button" className="btn btn-sm" disabled={saving} onClick={() => run(() => onCancel(m.id))}>
            취소
          </button>
          <button
            type="button"
            className={`btn btn-sm ${isDelete ? "btn-danger" : "btn-primary"}`}
            disabled={saving || (!isDelete && !title.trim())}
            onClick={() => run(() => onConfirm(m.id, isDelete ? undefined : { title: title.trim(), start, end: allDay ? shiftDate(end, 1) : end, allDay, category }))}
          >
            {isDelete ? "삭제" : "확인"}
          </button>
        </div>
      )}
    </div>
  );
}
