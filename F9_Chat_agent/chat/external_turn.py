"""외부 AI 엔진의 1턴 — 사용자가 동의하고 자기 API 키를 넣은 뒤 '외부 AI' 모드로 보낸 메시지만 여기로 온다 (요구사항 F9 D6 · R45~R49).

내장 모델(service.turn)과 같은 도구 11개를 쓰되, 답 문장을 외부 AI 가 쓴다.
    읽기 도구     결과를 **화면에 보이는 만큼만** 추려 외부 AI 에 돌려주고, 외부 AI 가 그 값으로 답을 쓴다 + 근거 화면 링크
    쓰기 도구     미리보기 카드만 만든다 — 실행은 [확인] 뒤 서버가 한다(내장 모델과 같은 길, F9-R40). 값이 틀리면 이유를 돌려줘 다시 고르게 한다
    실행 · 이동   내장 모델과 같은 처리(service._dispatch) — 실행 기록 · 링크
도구만 부르고 끝나는 턴(쓰기 · 실행 · 이동)은 외부 AI 를 한 번만 부른다. 읽은 값이 있거나 고쳐 부를 오류가 있을 때만 다시 부른다.

밖으로 나가는 것 — 이것이 전부다 (F9-R47)
    · 이번 질문
    · 앞선 대화 중 **지금과 같은 주소의 외부 AI 로 주고받은 턴**의 글과 그 턴에서 만든 미리보기 · 실행 기록 한 줄
      (내장 모델로 주고받은 턴도, 다른 주소로 보냈던 턴도 보내지 않는다 — 내 PC 의 모델 서버에 물은 것이 나중에 바깥 회사로 가지 않게)
    · 도구 결과 — 일정(id · 제목 · 종류 · 시각 · 과목 이름) · 과제(제목 · 과목 · 종류 · 마감 · 급한 이유) · 시험(이름 · 과목 · 날짜 · 장소)
      · 출결(과목 · 상태 · 결석/지각/공결 횟수 · 남은 결석) · 졸업요건(남은/이수/필요 학점 · 부족한 영역 한 줄)
보내지 않는 것
    이름 · 학번 · 연락처 · 성적(평점 · 과목별 성적) · 일정 메모 · 강의자료 · 장학/대외활동 · 프로필 · e클래스 주소 · 로그인 정보
    — 도구가 주는 값에서 위 표의 칸만 골라 새 dict 를 만든다(받은 dict 를 그대로 넘기지 않는다).

학번 · 주민등록번호 · 비밀번호처럼 보이는 글이 있으면 보내기 전에 한 번 묻는다(privacy — F9-R48).
외부 AI 가 실패하면 그대로 실패다 — 내장 모델로 넘어가지 않는다(F9-R49).
"""
from __future__ import annotations

import copy
import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional

from . import config as C
from . import external as X
from . import external_llm, llm, privacy, store
from . import service as S
from . import tools as T
from .tools import Deps

Reader = Callable[[Deps, datetime, dict], tuple[dict, Optional[dict]]]


# ---------------------------------------------------------------- 보내는 도구 목록 · system 문구

def specs() -> tuple[list[dict], dict[str, str]]:
    """외부 AI 에 보낼 도구 목록 + {이름: 종류}. tools.json(내장 모델이 학습한 목록)은 그대로 두고 **보내는 모양만** 다듬는다:
    format 키워드와 빈 required 를 뗀다(받지 않는 제공자가 있다) · update_event.patch 의 칸을 적는다 · run_sync 는 되는 것(eclass)만."""
    tools, kinds = T.load()
    tools = [_plain(copy.deepcopy(t)) for t in tools]
    by_name = {t["function"]["name"]: t["function"] for t in tools}
    fields = by_name["create_event"]["parameters"]["properties"]
    by_name["update_event"]["parameters"]["properties"]["patch"] = {
        "type": "object", "description": "바꿀 필드만 넣는다",
        "properties": {k: copy.deepcopy(fields[k]) for k in ("title", "start", "end", "allDay", "category")}}
    sync = by_name["run_sync"]
    sync["description"] = "e클래스 과제 · 자료 수집을 실행한다. 이미 돌고 있으면 상태만 돌려준다."
    sync["parameters"]["properties"]["source"] = {"type": "string", "enum": ["eclass"], "description": "수집 원천 — eclass 만 된다"}
    return tools, kinds


# 도구 설명에 붙은 우리 기능 번호 '(F2)' — 사용자에게 뜻이 없는 말이라, 답에 따라 나오지 않게 보내기 전에 뗀다
_CODE = re.compile(r"\([CF]\d{1,2}\)")


def _plain(node: Any) -> Any:
    if isinstance(node, dict):
        out = {k: _plain(v) for k, v in node.items() if not (k == "format" and "type" in node)}
        if isinstance(out.get("description"), str):
            out["description"] = _CODE.sub("", out["description"])
        if out.get("required") == []:
            del out["required"]
        return out
    if isinstance(node, list):
        return [_plain(x) for x in node]
    return node


def _week(monday: date) -> str:
    return f"{monday:%Y-%m-%d}(월)~{monday + timedelta(days=6):%Y-%m-%d}(일)"


def system_prompt(now: datetime) -> str:
    """역할 + 오늘 + 이번 주 · 다음 주의 날짜(요일을 틀리지 않게) + 규칙."""
    mon = now.date() - timedelta(days=now.weekday())
    return (f"{C.EXTERNAL_ROLE}\n"
            f"오늘은 {now:%Y-%m-%d}({C.WEEKDAY_KO[now.weekday()]}) {now:%H:%M} 이다. 주의 시작은 월요일이다 — "
            f"이번 주는 {_week(mon)}, 다음 주는 {_week(mon + timedelta(days=7))}.\n"
            f"{C.EXTERNAL_RULES}")


# ---------------------------------------------------------------- 앞선 대화 (지금과 같은 주소의 외부 AI 로 주고받은 턴만)

_PREVIEW_KIND = {"create": "등록", "update": "수정", "delete": "삭제"}
_PREVIEW_STATE = {"pending": "확인 대기", "confirmed": "확인해서 실행됨", "canceled": "취소함", "expired": "만료됨"}


def _preview_line(m: dict, now: datetime) -> str:
    m = S.view(m, now)
    span = S.span_text(str(m.get("start") or ""), m.get("end") or None, bool(m.get("allDay")))
    return (f"[미리보기 카드 — {_PREVIEW_KIND.get(str(m.get('kind')), '쓰기')}] {m.get('title')} · {span} · "
            f"{_PREVIEW_STATE.get(str(m.get('state')), str(m.get('state')))}")


def history(con: sqlite3.Connection, now: datetime, to: str) -> list[dict]:
    """[{role: user|assistant, content}] — 주소 to 로 보낸 질문과 그 턴의 답만, 최근 EXTERNAL_HISTORY_TURNS 턴.
    한 턴 = 외부 AI 로 보낸 사용자 메시지 + 다음 사용자 메시지 전까지 나온 것(외부 AI 의 답 · 미리보기 한 줄 · 실행 기록).
    답이 하나도 없던 턴(실패)은 뺀다. 내장 모델로 보낸 턴과 다른 주소로 보낸 턴(어디로 보냈는지 적혀 있지 않은 예전 것도)은 통째로 건너뛴다."""
    turns: list[tuple[str, list[str]]] = []
    cur: Optional[tuple[str, list[str]]] = None
    for m in store.list_messages(con, None, C.HISTORY_MAX):
        role = m.get("role")
        if role == "user":
            if cur and cur[1]:
                turns.append(cur)
            cur = (str(m.get("text") or ""), []) if m.get("engine") == "external" and m.get("to") == to and m.get("text") else None
        elif cur is None:
            continue
        elif role == "assistant" and m.get("engine") == "external" and m.get("text"):
            cur[1].append(str(m["text"]))
        elif role == "preview":
            cur[1].append(_preview_line(m, now))
        elif role == "system" and m.get("text"):
            cur[1].append(f"[실행 기록] {m['text']}")
    if cur and cur[1]:
        turns.append(cur)
    out: list[dict] = []
    for q, answers in turns[-C.EXTERNAL_HISTORY_TURNS:]:
        out.append({"role": "user", "content": q})
        out.append({"role": "assistant", "content": "\n".join(answers)})
    return out


# ---------------------------------------------------------------- 읽기 도구 → 외부 AI 에 돌려줄 값 (칸을 골라 새로 만든다)

def _clip(rows: list, content: dict, key: str) -> dict:
    total = len(rows)
    content[key] = rows[:C.EXTERNAL_LIST_MAX]
    if total > C.EXTERNAL_LIST_MAX:
        content["note"] = f"{total}건 중 앞의 {C.EXTERNAL_LIST_MAX}건만 실었다. 나머지는 범위를 좁혀 다시 조회한다."
    return content


def _filled(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, "", [], {})}


def _count(v: Any) -> Optional[str]:
    return S.num(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _event_row(ev: dict, today: date) -> dict:
    p = ev.get("extendedProps") or {}
    brief = T.event_brief(ev)                            # id · title · kind · start · end — 내장 모델에 돌려주는 범위(F9-R42)
    kind = brief["kind"]
    row: dict[str, Any] = {}
    if kind == "user":
        row["id"] = brief["id"]                          # 바꿀 수 있는 것은 내 일정뿐 — 다른 일정의 id 는 싣지 않는다
    row.update(title=str(brief.get("title") or ""), kind=kind)
    if kind == "deadline":
        row["when"] = S.due_when(p.get("due") or ev.get("end") or ev.get("start"), today)
    else:
        row["when"] = S.when(ev.get("start"), bool(ev.get("allDay")), today)
        row["start"] = brief.get("start")
        if brief.get("end"):
            row["end"] = brief["end"]
        if ev.get("allDay"):
            row["allDay"] = True
    course = p.get("courseShort") or p.get("course") or p.get("courseName")
    if course:
        row["course"] = str(course)
    if kind == "user" and p.get("isTodo"):
        row["todo"] = "끝냄" if p.get("done") else "할 일"
    return row


def _read_events(deps: Deps, now: datetime, args: dict) -> tuple[dict, Optional[dict]]:
    span = S._span(args)
    if span is None:
        return {"error": "from · to 는 YYYY-MM-DD 로 준다."}, None
    frm, to, kinds = span
    evs = T.events(deps, frm, to, kinds)
    content = {"period": S._period(frm, to), "count": len(evs)}
    if not evs:
        content["empty"] = "이 기간에는 해당하는 일정이 없다."
    return _clip([_event_row(ev, now.date()) for ev in evs], content, "items"), S.events_link(kinds)


def _read_graduation(deps: Deps, now: datetime, args: dict) -> tuple[dict, Optional[dict]]:
    g = T.graduation(deps)
    link = {"label": "졸업요건 열기", "href": "/graduation"}
    if not g.get("available") or g.get("hasData") is False or g.get("remaining") is None:
        return {"empty": "졸업요건 데이터가 아직 없다. 졸업요건 화면에서 성적표를 불러오라고 안내한다."}, link
    return _filled({"남은 학점": S.num(g["remaining"]), "이수 학점": S.num(g.get("earned")), "필요 학점": S.num(g.get("required")),
                    "아직 부족한 것": g.get("headline")}), link


def _read_attendance(deps: Deps, now: datetime, args: dict) -> tuple[dict, Optional[dict]]:
    courses = T.attendance_courses(deps)
    link = {"label": "출결 열기", "href": "/attendance"}
    names = [str(c.get("short") or c.get("name") or "") for c in courses]
    want = S._norm(args.get("course"))
    if want:
        courses = S._find_courses(deps, courses, want)
        if not courses:
            return _filled({"empty": f"'{str(args.get('course')).strip()[:40]}' 과목을 찾지 못했다.",
                            "이번 학기 과목": names[:C.EXTERNAL_LIST_MAX]}), link
    elif not courses:
        if T.no_courses(deps):                           # 까닭에는 학적(프로필)이 들어 있어 보내지 않는다 — 화면에 적혀 있다
            return {"empty": "이번 학기에는 출결을 볼 과목이 없다. 왜 없는지는 출결 화면에 적혀 있다고 안내한다."}, link
        return {"empty": "출결 데이터가 아직 없다. 출결 화면에서 시간표를 입력하라고 안내한다."}, link
    rows = []
    for c in courses:
        s = c.get("summary") or {}
        rem = s.get("remaining")
        why = S._uncounted(c)
        if why:                                          # 셀 수업이 없으면 횟수를 싣지 않는다 — 0 이 '더 못 빠진다'로 읽힌다
            rows.append({"과목": S._course_title(c), "상태": why})
            continue
        rows.append(_filled({
            "과목": S._course_title(c), "상태": str(s.get("levelLabel") or "—"),
            "남은 결석": _count(max(0, rem)) if _count(rem) is not None else None,
            "결석": _count(s.get("absentCount")), "지각": _count(s.get("lateCount")), "공결": _count(s.get("excusedCount")),
            "결석 한도": _count(s.get("allowed"))}))
    return _clip(rows, {"count": len(rows)}, "courses"), link


def _read_assignments(deps: Deps, now: datetime, args: dict) -> tuple[dict, Optional[dict]]:
    rows = T.assignments(deps)
    g = C.ASSIGNMENT_GROUPS.get(str(args.get("group") or ""))
    link = {"label": "과제 목록 열기", "href": "/assignments"}
    label = "급한 순"
    if g:
        rows = [r for r in rows if r.get("group") == g]
        label = C.GROUP_LABEL[g]
    if not rows:
        return {"empty": f"{label} 과제가 없다."}, link
    items = [_filled({"제목": str(r.get("title") or ""), "과목": r.get("courseShort"), "종류": r.get("kindLabel"),
                      "마감": S.due_when(r.get("due"), now.date()), "묶음": r.get("groupLabel"), "이유": r.get("reason")})
             for r in rows]
    return _clip(items, {"순서": label, "count": len(rows)}, "items"), link


_UNSURE = {"예상": "예 — 공지 전이라 학사일정의 시험 기간으로 잡아 둔 날짜다",
           "확인 필요": "예 — 공지에서 읽었지만 확실하지 않아 학생이 아직 확인하지 않은 날짜다"}


def _read_exams(deps: Deps, now: datetime, args: dict) -> tuple[dict, Optional[dict]]:
    ov = T.exams(deps)
    upcoming = args.get("upcoming") is not False
    rows = list(ov.get("exams" if upcoming else "past") or [])
    link = {"label": "시험 열기", "href": "/exams"}
    noun = "다가오는 시험" if upcoming else "지난 시험"
    if not rows:
        return {"empty": f"{noun}이 없다."}, link
    items = []
    for e in rows:
        d, t = str(e.get("date") or ""), str(e.get("time") or "")
        w = S.when(f"{d}T{t[:5]}" if d and t else d, not t, now.date()) if d else "날짜 미정"
        items.append(_filled({
            "이름": str(e.get("title") or e.get("typeLabel") or "시험"), "과목": str(e.get("course") or e.get("courseName") or ""),
            "종류": e.get("typeLabel"), "일시": w, "D-day": e.get("ddayLabel"), "장소": e.get("place"),
            "날짜가 임시인가": _UNSURE.get(T.exam_unsure(e))}))
    return _clip(items, {"범위": noun, "count": len(rows)}, "items"), link


READERS: dict[str, Reader] = {
    "list_events": _read_events,
    "get_graduation": _read_graduation,
    "get_attendance": _read_attendance,
    "list_assignments": _read_assignments,
    "get_exams": _read_exams,
}


def _fit(content: dict) -> str:
    """도구 결과 → 외부 AI 에 보낼 글. 상한을 넘으면 목록을 절반씩 줄인다(JSON 을 중간에서 자르지 않는다)."""
    out = dict(content)
    text = json.dumps(out, ensure_ascii=False)
    key = next((k for k in ("items", "courses") if isinstance(out.get(k), list)), None)
    while len(text) > C.EXTERNAL_RESULT_CHARS and key and len(out[key]) > 1:
        out[key] = out[key][:max(1, len(out[key]) // 2)]
        out["note"] = f"길어서 앞의 {len(out[key])}건만 실었다."
        text = json.dumps(out, ensure_ascii=False)
    if len(text) > C.EXTERNAL_RESULT_CHARS:
        return json.dumps({"error": "결과가 너무 길어 싣지 못했다. 범위를 좁혀 다시 물어 달라고 안내한다."}, ensure_ascii=False)
    return text


# ---------------------------------------------------------------- 도구 한 번

def _args(tc: dict) -> tuple[str, str, Optional[dict]]:
    """service.tool_calls 의 한 줄 → (호출 id, 이름, 인자 — JSON 객체가 아니면 None)."""
    raw = tc.get("arguments")
    args: Any = None
    if isinstance(raw, dict):
        args = raw
    elif isinstance(raw, str):
        try:
            args = json.loads(raw) if raw.strip() else {}
        except ValueError:
            args = None
    elif raw is None:
        args = {}
    return str(tc.get("id") or ""), str(tc.get("name") or ""), args if isinstance(args, dict) else None


def _write_error(err: Optional[str]) -> dict:
    """쓰기 도구가 미리보기를 못 만든 이유 — 사용자에게 보일 문장 + 외부 AI 가 고쳐 부를 수 있게 한 줄."""
    err = err or C.MSG["again"]
    hint = {C.MSG["bad_date"]: "start · end 를 YYYY-MM-DD(종일) 또는 YYYY-MM-DDTHH:MM 으로 다시 준다. 달력에 없는 날짜는 안 된다.",
            C.MSG["again"]: "인자가 맞지 않는다 — title 은 1~200자, update_event 의 patch 에는 바꿀 칸이 하나 이상 있어야 한다.",
            C.MSG["no_target"]: "그 id 의 내 일정이 없다 — list_events(kinds=[\"user\"]) 로 다시 찾는다. 못 찾으면 날짜와 제목을 되묻는다."}.get(err)
    return _filled({"error": err, "hint": hint})


def _run(con: sqlite3.Connection, deps: Deps, now: datetime, name: str, args: Optional[dict], kinds: dict[str, str],
         out: list[dict], links: list[dict], tag: dict) -> tuple[dict, bool]:
    """도구 하나 → (외부 AI 에 돌려줄 값, 외부 AI 를 한 번 더 불러야 하나). 화면에 낼 것은 out · links 에 쌓는다."""
    if name not in kinds:
        return {"error": f"'{name[:40]}' 도구는 없다. 있는 도구만 쓴다."}, True
    if args is None:
        return {"error": "arguments 가 JSON 객체가 아니다. 다시 부른다."}, True
    kind = kinds[name]
    if kind == "read":
        content, link = READERS[name](deps, now, args)
        if link and link not in links:
            links.append(link)
        return content, True
    if kind == "write":
        plan, err = (S._plan_create(deps, now, args) if name == "create_event" else S._plan_change(deps, now, name, args))
        if plan is None:
            return _write_error(err), True
        card = S._preview(con, now, **plan)
        out.append(card)
        f = plan["f"]
        return _filled({"status": "미리보기 카드를 화면에 띄웠다. 아직 실행되지 않았다 — 사용자가 [확인]을 눌러야 한다.",
                        "title": f["title"], "when": S.span_text(f["start"], f["end"], f["allDay"]),
                        "warning": plan.get("warning"), "conflict": plan.get("conflict")}), False
    msg = S._dispatch(con, deps, now, {"name": name, "args": args, "bad": False}, kinds)      # run · navigate
    if msg.get("role") == "assistant":
        msg = store.put_message(con, {**msg, **tag})
    out.append(msg)
    return {"status": "화면에 이렇게 알렸다.", "shown": msg.get("text")}, False


# ---------------------------------------------------------------- 1턴

def turn(con: sqlite3.Connection, deps: Deps, text: Any, confirm_pii: bool = False) -> dict:
    """POST /api/chat {engine: "external"} — {reply, messages} 또는 보내기 전 확인이 필요하면 {reply: None, messages: [], warn}."""
    text = llm.whole(str(text or "")).strip()
    if not text:
        raise S.Invalid(C.MSG["empty"])
    if len(text) > C.MAX_TEXT:
        raise S.Invalid(C.MSG["too_long"])
    if not X.consented():
        raise S.Conflict(C.MSG["ext_no_consent"])
    slot = X.slot()
    if not slot.ready:
        raise llm.NotConfigured(C.MSG["ext_not_configured"])
    if not confirm_pii and not X.is_local(slot.base_url):
        found = privacy.find(text)
        if found:                                        # 묻기 전에는 저장하지도 보내지도 않는다
            return {"reply": None, "messages": [], "warn": {"kinds": found, "text": privacy.warning(found)}}

    now = S.now_of(deps)
    past = history(con, now, slot.base_url)
    out = [store.add_message(con, {"id": S._new_id(con, "u"), "role": "user", "text": text, "at": S.stamp(now),
                                   "engine": "external", "to": slot.base_url})]
    con.commit()                                        # 외부 AI 가 실패해도 사용자 메시지는 남긴다
    chat = deps.external_chat or (lambda messages, tools: external_llm.chat(messages, tools, slot=slot))
    tool_specs, kinds = specs()
    tag = {"engine": "external", "model": slot.model}
    msgs: list[dict] = [{"role": "system", "content": system_prompt(now)}, *past, {"role": "user", "content": text}]
    links: list[dict] = []
    used, final = 0, ""
    last = C.EXTERNAL_MAX_STEPS - 1
    for step in range(C.EXTERNAL_MAX_STEPS):
        reply = llm.whole(chat(msgs, tool_specs) or {})
        calls = S.tool_calls(reply)
        said = str(reply.get("content") or "").strip()
        if not calls:
            final = said
            break
        if step == last:                                # 마지막 응답에서도 도구를 불렀다 — 실행하지 않고 여기서 끝낸다
            final = said or C.MSG["ext_limit"]
            break
        msgs.append(reply)                              # OpenAI 의 추론 상태(_responses_output)는 이 턴 안에서만 되돌려 보낸다
        again = False
        for tc in calls:
            cid, name, args = _args(tc)
            if used >= C.EXTERNAL_MAX_TOOL_CALLS:
                content, more = {"error": "도구 호출 상한을 넘었다. 더 부르지 말고 지금까지의 결과로 답한다."}, True
            else:
                used += 1
                content, more = _run(con, deps, now, name, args, kinds, out, links, tag)
            if step == last - 1:
                content = {**content, "notice": "다음이 마지막 응답이다 — 도구를 더 부르지 말고 지금까지의 결과로 답한다."}
            again = again or more
            msgs.append({"role": "tool", "tool_call_id": cid, "content": _fit(content)})
        con.commit()                                    # 다음 호출을 기다리는 동안 DB 를 잡고 있지 않게 (확인 · 취소가 막히지 않는다)
        if not again:                                   # 쓰기 · 실행 · 이동만 했다 — 화면에 낼 것은 이미 만들었다
            break
    extra = {**tag, **({"links": links} if links else {})}
    if final:
        out.append(S._say(con, now, final, extra=extra))
    elif len(out) == 1:                                 # 답도, 카드도 없다
        out.append(S._say(con, now, C.MSG["ext_empty"], extra=extra))
    return S._turn_result(out)
