"use client";

import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowCounterClockwiseIcon,
  CheckCircleIcon,
  CloudArrowUpIcon,
  EyeIcon,
  EyeSlashIcon,
  InfoIcon,
  ShieldCheckIcon,
} from "@/components/ui/icons";
import { Modal } from "@/components/ui/Modal";
import { Banner } from "@/components/ui/Feedback";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import type { ChatEngine, ChatExternal, ChatProbe, ChatStatus } from "@/lib/chat";

// /chat › 외부 AI 로 답하기 — 모달은 ?external=1 (push, Frontend-Route 14-9).
// 순서는 서버가 정한 그대로다: ① 동의 → ② 연결 저장(제공자 · 주소 · API 키 · 모델) → ③ 답하는 곳을 외부 AI 로.
//   동의 전에는 키를 저장하지도, 바깥 주소로 요청을 보내지도 않는다(요구사항 F9-R45).
//   API 키는 PUT 으로 보내기만 하고 서버는 돌려주지 않는다(끝 4글자만). 칸은 모달이 닫히면 사라진다.
//   [저장하고 연결 확인]은 시험 문장 하나만 보낸다 — 내 정보는 싣지 않는다.

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const norm = (u: string) => u.trim().replace(/\/+$/, "");

/** 주소가 내 PC 인가 — 그러면 밖으로 나가지 않고 키도 필요 없다 (서버 external.is_local 과 같은 판정) */
function isLocalUrl(u: string): boolean {
  try {
    return ["127.0.0.1", "localhost", "::1", "[::1]"].includes(new URL(u.trim()).hostname);
  } catch {
    return false;
  }
}

/** 'YYYY-MM-DDTHH:MM:SS' → 'YYYY-MM-DD HH:MM' */
const fmtAt = (at: string | null) => (at ? at.slice(0, 16).replace("T", " ") : "");

export function ExternalSetup({
  open,
  onClose,
  useAfter,
  engine,
  onStatus,
}: {
  open: boolean;
  onClose: () => void;
  /** '외부 AI' 를 눌러서 연 창이다 — 연결이 확인되면 바로 외부 AI 로 바꾼다 */
  useAfter: boolean;
  engine: ChatEngine;
  /** 동의 · 연결 · 엔진이 바뀌었다 — 상태를 주면 그것으로, 안 주면 다시 받아 맞춘다 */
  onStatus: (s?: ChatStatus) => void;
}) {
  return (
    <Modal open={open} onClose={onClose} title="외부 AI 로 답하기">
      {open && <Setup onClose={onClose} useAfter={useAfter} engine={engine} onStatus={onStatus} />}
    </Modal>
  );
}

type Busy = null | "agree" | "models" | "save" | "test" | "engine" | "clear";
type Result = { tone: "ok" | "warn" | "danger"; text: string };

function Setup({
  onClose,
  useAfter,
  engine,
  onStatus,
}: {
  onClose: () => void;
  useAfter: boolean;
  engine: ChatEngine;
  onStatus: (s?: ChatStatus) => void;
}) {
  const toast = useToast();
  const [view, setView] = useState<ChatExternal | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [provider, setProvider] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("");
  const [show, setShow] = useState(false);
  const [models, setModels] = useState<string[] | null>(null);
  const [modelsNote, setModelsNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<Busy>(null);
  const [result, setResult] = useState<Result | null>(null);
  /** [연결 지우기]를 눌러 한 번 더 묻는 중 */
  const [askClear, setAskClear] = useState(false);
  const clearBtn = useRef<HTMLButtonElement>(null);
  const asked = useRef(false);
  // [취소]로 돌아오면 초점을 [연결 지우기]에 돌려준다(버튼이 바뀌며 초점이 사라지지 않게)
  useEffect(() => {
    if (asked.current && !askClear) clearBtn.current?.focus();
    asked.current = askClear;
  }, [askClear]);

  /** 서버가 준 연결 보기 → 화면. 처음(저장된 것이 없을 때)에는 목록의 첫 제공자를 골라 둔다 */
  const fill = useCallback((v: ChatExternal) => {
    const first = v.providers[0];
    setView(v);
    setProvider(v.provider || first?.key || "custom");
    setBaseUrl(v.baseUrl || (v.provider ? "" : (first?.baseUrl ?? "")));
    setModel(v.model);
    setModels(null); // 다른 주소에서 불러온 목록을 남기지 않는다
  }, []);

  useEffect(() => {
    let alive = true;
    api
      .chatExternal()
      .then((v) => {
        if (alive) fill(v);
      })
      .catch((e) => {
        if (alive) setLoadError(errText(e));
      });
    return () => {
      alive = false;
    };
  }, [fill]);

  if (loadError) return <Banner tone="danger">외부 AI 설정을 불러오지 못했습니다: {loadError}</Banner>;
  if (!view) return <p className="py-8 text-center text-[14px] text-muted">불러오는 중…</p>;

  const isMac = typeof navigator !== "undefined" && /Mac/i.test(navigator.userAgent);
  const where = isMac ? "맥 로그인 키체인" : "이 Windows 계정으로만 풀 수 있게 암호화한 파일";

  // ── ① 동의 ──
  if (!view.consented) {
    const agree = async () => {
      if (busy) return;
      setBusy("agree");
      try {
        fill(await api.chatExternalConsent());
        onStatus();
      } catch (e) {
        toast(`동의를 저장하지 못했습니다: ${errText(e)}`, { tone: "error" });
      } finally {
        setBusy(null);
      }
    };
    return (
      <div className="text-[14px]">
        <p className="mb-4 text-muted">
          기본은 <b className="font-semibold text-text">이 PC 안에서</b>입니다 — 내장 모델이 답하고, 질문도 내 정보도 밖으로 나가지 않습니다. 외부 AI 를
          켜면 내가 넣은 API 키로 그 회사의 AI 가 답합니다. 더 빠르고 정확하지만, 아래 내용이 그 회사 서버로 전송됩니다.
        </p>
        <div className="space-y-2.5">
          <Block icon={<CloudArrowUpIcon aria-hidden />} title="보내는 것" tone="send">
            <li>내가 쓴 질문 — 맥락을 잇기 위해 외부 AI 로 주고받은 최근 대화도 함께</li>
            <li>답에 필요할 때만: 캘린더 일정의 제목 · 시간 · 과목 이름, 과제 · 시험의 이름과 마감 · 장소, 출결 횟수, 졸업 학점(이수 · 남은 학점)</li>
          </Block>
          <Block icon={<ShieldCheckIcon aria-hidden />} title="보내지 않는 것" tone="keep">
            <li>이름 · 학번 · 연락처 · 학교 로그인 정보</li>
            <li>성적(평점 · 과목별 성적) · 일정 메모 · 강의자료 · 장학 / 대외활동 · 프로필</li>
            <li>&apos;이 PC 안에서&apos;로 나눈 대화</li>
          </Block>
          <Block icon={<InfoIcon aria-hidden />} title="알아 둘 것" tone="note">
            <li>질문에 직접 적은 내용은 그대로 전송됩니다. 학번 · 비밀번호처럼 보이는 글이 있으면 보내기 전에 한 번 더 묻습니다.</li>
            <li>API 키는 이 PC 에만 저장합니다({where}). 요금은 내 키에 청구됩니다.</li>
            <li>보낸 내용을 그 회사가 어떻게 보관 · 활용하는지는 그 회사의 약관을 따릅니다.</li>
            <li>일정 등록 · 수정 · 삭제는 어느 쪽이든 [확인]을 눌러야 실행됩니다.</li>
            <li>언제든 &apos;이 PC 안에서&apos;로 되돌릴 수 있고, 연결을 지우면 동의도 함께 철회됩니다.</li>
          </Block>
        </div>
        <Footer>
          <button type="button" className="btn" onClick={onClose}>
            취소
          </button>
          <button type="button" className="btn btn-primary" disabled={busy !== null} onClick={() => void agree()}>
            {busy === "agree" && <span className="spin" aria-hidden />}
            동의하고 계속
          </button>
        </Footer>
      </div>
    );
  }

  // ── ② 연결 ──
  const url = norm(baseUrl);
  const localAddr = isLocalUrl(url);
  /** 저장된 키를 그대로 쓸 수 있는가 — 주소가 저장된 것과 같을 때만(예전 키를 새 주소로 보내지 않는다) */
  const keyUsable = view.hasKey && url === view.baseUrl;
  const haveKey = !!apiKey.trim() || keyUsable || localAddr;
  const valid = !!url && !!model.trim() && haveKey;
  const off = busy !== null;

  const touch = () => {
    setResult(null);
    setModelsNote(null);
  };
  const dropModels = () => {
    setModels(null);
    touch();
  };

  const pickProvider = (key: string) => {
    setProvider(key);
    dropModels();
    if (key === view.provider && view.baseUrl) {
      // 저장해 둔 제공자로 돌아왔다 — 저장된 주소 · 모델을 되살린다
      setBaseUrl(view.baseUrl);
      setModel(view.model);
      return;
    }
    setBaseUrl(view.providers.find((p) => p.key === key)?.baseUrl ?? "");
    setModel("");
  };

  const loadModels = async () => {
    if (off || !url || !haveKey) return;
    setBusy("models");
    touch();
    try {
      const r = await api.chatExternalModels({ baseUrl: url, apiKey: apiKey.trim() || undefined });
      setModels(r.models);
      if (r.models.length === 0) setModelsNote("이 주소가 모델 목록을 주지 않습니다 — 모델 이름을 직접 적어 주세요");
    } catch (e) {
      setModels(null);
      setModelsNote(`모델 목록을 불러오지 못했습니다: ${errText(e)}`);
    } finally {
      setBusy(null);
    }
  };

  /** 답하는 곳을 외부 AI 로 바꾸고 창을 닫는다 */
  const switchNow = async () => {
    setBusy("engine");
    try {
      const s = await api.chatEngine("external");
      onStatus(s);
      toast(
        s.external?.local ? "외부 AI 로 바꿨습니다 — 내 PC 의 모델 서버가 답합니다" : `외부 AI 로 바꿨습니다 — 이제 질문이 ${s.external?.provider || "외부 AI"} 로 전송됩니다`,
        { tone: "success" },
      );
      onClose();
    } catch (e) {
      setResult({ tone: "danger", text: errText(e) });
    } finally {
      setBusy(null);
    }
  };

  const save = async () => {
    if (!valid || off) return;
    setBusy("save");
    setResult(null);
    try {
      const v = await api.chatExternalSave({ provider, baseUrl: url, model: model.trim(), apiKey: apiKey.trim() || undefined });
      setView(v);
      setBaseUrl(v.baseUrl);
      setModel(v.model);
      setApiKey("");
      setShow(false);
    } catch (e) {
      // 값이 틀렸다(422) — 서버는 아무것도 바꾸지 않았다
      setResult({ tone: "danger", text: errText(e) });
      setBusy(null);
      return;
    }
    setBusy("test");
    let probe: ChatProbe;
    try {
      probe = await api.chatExternalTest();
    } catch (e) {
      probe = { ok: false, tools: false, error: errText(e) };
    }
    if (probe.ok && probe.tools && useAfter && engine !== "external") {
      await switchNow();
      return;
    }
    onStatus();
    setResult(
      probe.ok && probe.tools
        ? { tone: "ok", text: "연결됐습니다 — 이 모델로 일정 · 과제를 조회해 답할 수 있습니다." }
        : probe.ok
          ? { tone: "warn", text: "연결은 됐지만 이 모델은 도구 호출을 하지 않습니다 — 일정 · 과제를 조회하지 못해 답이 부정확할 수 있습니다. 다른 모델을 골라 보세요." }
          : { tone: "danger", text: `저장은 했지만 연결 확인에 실패했습니다. ${probe.error || "이유를 알 수 없습니다"}` },
    );
    setBusy(null);
  };

  const clear = async () => {
    if (off) return;
    setBusy("clear");
    try {
      await api.chatExternalClear();
      onStatus();
      toast("외부 AI 연결과 동의를 지웠습니다 — 이제 이 PC 안에서만 답합니다", { tone: "success" });
      onClose();
    } catch (e) {
      toast(`지우지 못했습니다: ${errText(e)}`, { tone: "error" });
    } finally {
      setBusy(null);
    }
  };

  return (
    <form
      className="text-[14px]"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <p className="mb-4 text-[13px] text-muted">
        내 API 키로 연결할 곳을 정합니다. 키는 이 PC 에만 저장합니다({where}) — 화면 · 로그에 다시 나오지 않습니다.
      </p>
      {!view.vault && (
        <Banner tone="warn" className="mb-3">
          이 컴퓨터에서는 API 키를 안전하게 보관할 수 없습니다 — 내 PC(localhost)의 모델 서버만 연결할 수 있습니다.
        </Banner>
      )}

      <label className="label" htmlFor="ext-provider">
        제공자
      </label>
      <select id="ext-provider" className="field" value={provider} disabled={off} onChange={(e) => pickProvider(e.target.value)}>
        {view.providers.map((p) => (
          <option key={p.key} value={p.key}>
            {p.label}
          </option>
        ))}
      </select>

      <label className="label mt-3" htmlFor="ext-url">
        주소
      </label>
      <input
        id="ext-url"
        className="field"
        inputMode="url"
        autoComplete="off"
        spellCheck={false}
        placeholder="https://…/v1"
        value={baseUrl}
        disabled={off}
        onChange={(e) => {
          setBaseUrl(e.target.value);
          dropModels();
        }}
      />
      <p className="hint">{localAddr ? "내 PC 의 모델 서버입니다 — 밖으로 나가지 않습니다." : "질문이 전송되는 곳입니다. OpenAI 호환(chat/completions) 주소면 됩니다."}</p>

      <label className="label mt-3" htmlFor="ext-key">
        API 키{keyUsable && <span className="ml-1 font-normal text-faint">(저장됨{view.keyHint ? ` ${view.keyHint}` : ""})</span>}
      </label>
      <div className="flex items-center gap-2">
        <input
          id="ext-key"
          className="field flex-1"
          type={show ? "text" : "password"}
          autoComplete="off"
          spellCheck={false}
          value={apiKey}
          disabled={off}
          onChange={(e) => {
            setApiKey(e.target.value);
            dropModels();
          }}
          placeholder={keyUsable ? "바꾸려면 새 키를 넣으세요" : localAddr ? "내 PC 주소는 키가 필요 없습니다" : "키를 붙여 넣으세요"}
        />
        <button type="button" className="btn btn-ghost btn-sm" aria-label={show ? "API 키 숨기기" : "API 키 보기"} aria-pressed={show} onClick={() => setShow((v) => !v)}>
          {show ? <EyeSlashIcon aria-hidden /> : <EyeIcon aria-hidden />}
        </button>
      </div>
      {view.hasKey && !keyUsable && !localAddr && <p className="hint">주소를 바꾸면 그 주소의 키를 다시 넣어야 합니다 — 저장된 키는 다른 주소로 보내지 않습니다.</p>}

      <label className="label mt-3" htmlFor="ext-model">
        모델
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <input
          id="ext-model"
          className="field min-w-[180px] flex-1"
          autoComplete="off"
          spellCheck={false}
          placeholder="목록에서 고르거나 이름을 적어 주세요"
          value={model}
          disabled={off}
          onChange={(e) => {
            setModel(e.target.value);
            touch();
          }}
        />
        <button type="button" className="btn" disabled={off || !url || !haveKey} onClick={() => void loadModels()}>
          {busy === "models" ? <span className="spin spin-dark" aria-hidden /> : <ArrowCounterClockwiseIcon aria-hidden />}
          모델 목록 불러오기
        </button>
      </div>
      {models && models.length > 0 && (
        <select
          className="field mt-2"
          aria-label="불러온 모델에서 고르기"
          value={models.includes(model) ? model : ""}
          disabled={off}
          onChange={(e) => {
            if (e.target.value) setModel(e.target.value);
            touch();
          }}
        >
          <option value="">불러온 모델 {models.length}개에서 고르기</option>
          {models.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      )}
      <p className="hint">{modelsNote ?? "도구 호출(function calling)을 지원하는 모델이어야 일정 · 과제를 조회해 답합니다."}</p>

      {result && (
        <div role="status" className="mt-4">
          <Banner
            tone={result.tone === "ok" ? "primary" : result.tone}
            icon={result.tone === "ok" ? <CheckCircleIcon aria-hidden /> : undefined}
            action={
              result.tone === "ok" && engine !== "external" ? (
                <button type="button" className="btn btn-primary btn-sm" disabled={off} onClick={() => void switchNow()}>
                  외부 AI 로 대화하기
                </button>
              ) : undefined
            }
          >
            {result.text}
          </Banner>
        </div>
      )}

      <p className="mt-4 text-[12px] text-faint">
        {view.consentedAt ? `${fmtAt(view.consentedAt)} 에 외부 AI 사용에 동의했습니다. ` : ""}연결을 지우면 키 · 연결 · 동의가 함께 지워집니다.
      </p>
      <Footer>
        {askClear ? (
          // 키를 다시 넣어야 하는 일이라 한 번 더 묻는다.
          // key 를 달아 버튼을 새로 만든다 — 같은 자리의 [닫기] · [저장] 버튼을 이어 쓰면 초점이 사라지고, 두 번 누를 때 다른 버튼이 눌린다
          <Fragment key="ask">
            <p className="mr-auto text-[13px] font-semibold text-danger-text" role="status">
              저장한 키 · 연결 · 동의를 모두 지울까요?
            </p>
            <button type="button" className="btn" disabled={off} autoFocus onClick={() => setAskClear(false)}>
              취소
            </button>
            <button type="button" className="btn btn-danger" disabled={off} onClick={() => void clear()}>
              {busy === "clear" && <span className="spin spin-dark" aria-hidden />}
              지우기
            </button>
          </Fragment>
        ) : (
          <Fragment key="main">
            <button ref={clearBtn} type="button" className="btn btn-ghost btn-danger mr-auto" disabled={off} onClick={() => setAskClear(true)}>
              연결 지우기
            </button>
            <button type="button" className="btn" onClick={onClose}>
              닫기
            </button>
            <button type="submit" className="btn btn-primary" disabled={!valid || off}>
              {(busy === "save" || busy === "test" || busy === "engine") && <span className="spin" aria-hidden />}
              {busy === "test" ? "연결 확인하는 중" : "저장하고 연결 확인"}
            </button>
          </Fragment>
        )}
      </Footer>
    </form>
  );
}

const BLOCK = {
  send: "border-[color:color-mix(in_oklab,var(--accent)_28%,transparent)] bg-accent-soft [&>p]:text-accent-text",
  keep: "border-primary-line bg-primary-soft [&>p]:text-primary",
  note: "border-border bg-surface-2 [&>p]:text-muted",
};

/** 동의 화면의 한 덩어리 — 제목 + 목록 */
function Block({ icon, title, tone, children }: { icon: ReactNode; title: string; tone: keyof typeof BLOCK; children: ReactNode }) {
  return (
    <section className={`rounded-xl border px-4 py-3 ${BLOCK[tone]}`}>
      <p className="mb-1.5 flex items-center gap-1.5 text-[13px] font-bold [&>svg]:size-4">
        {icon}
        {title}
      </p>
      <ul className="list-disc space-y-1 pl-5 text-[13px] leading-relaxed text-text marker:text-faint">{children}</ul>
    </section>
  );
}

/** 모달 아래에 붙어 있는 버튼 줄 — 내용이 길어 스크롤해도 버튼이 보인다.
 *  모달 본문의 아래 여백(pb-5)만큼 더 내려 붙인다(-bottom-5 · -mb-5) — 그러지 않으면 버튼 줄 아래로 내용이 비친다 */
function Footer({ children }: { children: ReactNode }) {
  return (
    <div className="sticky -bottom-5 -mx-5 mt-4 -mb-5 flex flex-wrap items-center justify-end gap-2 border-t border-border bg-surface px-5 py-3 md:-mx-6 md:rounded-b-2xl md:px-6">
      {children}
    </div>
  );
}
