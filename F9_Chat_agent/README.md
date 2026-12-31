# F9_Chat_agent — 자연어 대화 (Function Calling, 유니버스 F9)

`다음 주 목요일 발표 리허설 저녁 8시` · `이번 주 마감 뭐 남았어?` · `e클래스 동기화해줘` 를 한 줄로 처리한다.
요구사항은 [요구사항정의서.md](../요구사항정의서.md) F9 절, 화면은 [Frontend-Route.md](../Frontend-Route.md) 14절.

- **LLM 은 도구를 고르기만 한다.** 모델은 AI팀 학습 모델(도구 11개 — `chat/tools.json`)이고, **이 PC 안에서 돈다**(내장 모델 — 아래).
  사용자 문장은 PC 밖으로 나가지 않는다 — **기본값이다.**
- **답하는 곳은 둘이다**(2026-12-26, 요구사항 F9 D6). 사용자가 **동의하고 자기 API 키를 넣어** 대화 화면에서 `외부 AI` 를 고른 메시지만
  밖으로 나간다(아래 '외부 AI'). 한쪽이 실패해도 다른 쪽으로 넘기지 않는다.
- **읽기**(일정·졸업요건·출결·과제·시험)는 각 기능이 계산한 값을 그대로 옮겨 서버가 문장·목록 카드·근거 링크를 만든다 — 숫자를 다시 계산하지 않는다.
  학기가 바뀐 뒤에도 답한다(2026-12-26, F9-R25): 출결은 이번 학기 과목 — 이름을 말한 과목이 없으면 막 끝난 학기(14일)에서 — · 지난 시험은 학기를 가리지 않고 · 과목이 없으면 화면과 같은 까닭.
  `get_exams` 는 F5 `overview()` 를 부르므로 `/exams` 화면을 열 때와 같이 F5 DB 를 갱신한다(공지 동기화·기본 시험 채우기·지난 시험 닫기).
  확정되지 않은 시험일에는 `예상`(앱이 잡아 둔 날짜) · `확인 필요` 를 붙인다 (2026-12-31).
- **쓰기**(일정 등록·수정·삭제)는 미리보기 카드만 만든다(10분). 사용자가 [확인]을 누르면 서버가 C1 캘린더에 쓴다.
  e클래스 마감·학사일정·수업·시험은 바꾸지 않고 거절한다.
- **설치할 것이 없다** — 표준 라이브러리 + fastapi(라우터). 대화 기록은 `data/chat.db`(gitignore)에만 남는다.

```
F9_Chat_agent/
├── chat/
│   ├── config.py        경로 · .env 읽기 · LLM 을 어디서 돌리나(llm_mode) · system 문구(학습 데이터와 같게) · 문구
│   ├── tools.json       도구 11개 (Univ-Us_Train tools/f9_tools.json 그대로 — x-kind 는 로더가 뗀다)
│   ├── tools.py         도구 목록 읽기 · 읽기 도구 실행 · Deps(백엔드가 넘겨주는 함수)
│   ├── llm.py           urllib 로 chat/completions — 모델과 주고받는 글을 학습 때와 같게 · 실패를 503/502 용 예외로
│   ├── local_llm.py     내장 모델 — 모델·llama-server 내려받기(지문 확인) · 서버 띄우기 · 끄기
│   ├── local_llm.json   내려받을 파일의 주소 · 크기 · sha256 · llama-server 옵션
│   ├── external.py      외부 AI — 동의 · 연결(제공자 · 주소 · 모델) · 키 금고 · 답하는 곳(엔진) 고르기
│   ├── external_llm.py  외부 AI 호출 — OpenAI Responses / OpenAI 호환 chat/completions (urllib) · 모델 목록 · 연결 시험
│   ├── external_turn.py 외부 AI 의 1턴 — 도구 호출 루프 · 밖으로 보내는 칸 고르기 · 쓰기는 미리보기까지만
│   ├── loopback.py      이 PC 안의 서버(127.0.0.1)로 가는 요청은 시스템 프록시를 거치지 않게
│   ├── privacy.py       외부 AI 로 보내기 전 확인 — 학번 · 주민등록번호 · 비밀번호처럼 보이는 글
│   ├── service.py       1턴 처리(2-step 포함) · 시간 검증 · 겹침 · 미리보기 · 확인/취소 · 템플릿 답변
│   ├── store.py         SQLite — messages · actions(대기 중인 쓰기)
│   ├── api.py           FastAPI 라우터 /api/chat* (univ_us_local/backend/app/chat.py 가 붙인다)
│   └── __main__.py      명령줄 (연결 확인용)
├── tests/               가짜 LLM · 가짜 llama-server · 가짜 외부 AI 서버로 루프 · 미리보기 · 확인 · 만료 · 거절 · 내려받기 · 동의 · 키 금고
└── data/                (gitignore) chat.db · llm/(내려받은 모델·llama-server) · external.json · external-key.bin · (설치본이면) .env
```

## 내장 모델

대화 모델은 AI팀이 학습한 모델을 GGUF 로 바꾼 파일이고, [llama.cpp](https://github.com/ggml-org/llama.cpp) 의 `llama-server` 가 이 PC 안에서 돌린다(Windows 는 CPU, 맥은 GPU).

| | |
|---|---|
| 언제 받나 | 대화 화면에서 **[모델 내려받기]** 를 눌렀을 때만 (자동으로 받지 않는다). 끊기면 다시 눌러 이어서 받는다 |
| 무엇을 받나 | `llama-server` 묶음(Windows 약 25MB · 맥 약 17MB, llama.cpp 공식 릴리스) → 모델 파일 약 2.7GB(Hugging Face). 주소·크기·sha256 은 [`chat/local_llm.json`](chat/local_llm.json) |
| 확인 | 받은 파일의 크기와 sha256 이 `local_llm.json` 과 같아야 쓴다. 다르면 지우고 실패로 알린다 |
| 어디에 두나 | `data/llm/` — 설치본은 `%LOCALAPPDATA%\kr.univus.desktop\data\F9_Chat_agent\data\llm\`, 맥은 `~/Library/Application Support/kr.univus.desktop/data/F9_Chat_agent/data/llm/` (`model/` · `server/<버전>/` · `server.log`) |
| 언제 뜨나 | 대화를 처음 보낼 때. 127.0.0.1 의 빈 포트, 띄울 때마다 새로 만든 키(키가 없는 요청은 401) |
| 언제 꺼지나 | 앱이 끝날 때 — 답을 만드는 중이어도 바로(2026-12-31). 모델이 답하지 못하면(응답 없음 · 5xx) 끄고 다음 질문 때 새로 띄운다(2026-12-31 — 앱을 다시 켤 때까지 같은 실패가 되풀이됐다). 10분 동안 쓰지 않으면 모델을 메모리에서 내리고, 다음 질문 때 다시 올린다. 앱이 강제로 끝나면 Windows 는 같이 끝나고(Job Object), 맥은 앱을 다시 켤 때 정리한다 |
| 되는 PC | Windows 64비트 · Apple 칩이 든 맥(macOS 13.3 이상 — 앱과 같다). `local_llm.json` 의 `server.builds` 에 있는 것만 된다. 앱을 내놓는 OS 가 빠지면 `tests/test_local_llm.py` 가 실패한다 |
| 메모리 · 속도 | 메모리 약 4GB. 처음 보는 입력은 수십 초(데스크톱 i5-14400F 에서 23~34초), 같은 분 안에 이어지는 호출은 4~15초 — 입력의 대부분이 도구 정의(약 2,000 토큰)이고 맨 앞의 날짜·시각 줄이 분마다 바뀌어서다 |

**어느 파일인가**: `f9-r1-Q5_K_M.gguf`(2.69GiB). AI 저장소에서 양자화 세 가지를 llama-server 에 올려 앱과 같은 요청으로 다시 채점했다(2026-11-27, 턴 정확도).

| | eval 358턴 | real_dev 189턴 (사람이 쓴 문장) |
|---|---:|---:|
| 어댑터(학습 직후 · GPU 4비트) | 351 (98.0%) | 178 (94.2%) |
| Q8_0 · 3.99GiB | 351 (98.0%) | 180 (95.2%) |
| **Q5_K_M · 2.69GiB** | 350 (97.8%) | 179 (94.7%) |
| Q4_K_M · 2.33GiB | 345 (96.4%) | 172 (91.0%) |

고르는 규칙은 "최고 점수와 1%p 이내인 것 중 가장 작은 파일"(학습 가이드 10장). Q4_K_M 은 더 작지만 두 시험 모두 1%p 넘게 떨어져 뺐다 — 일정 제목을 빠뜨리거나 '낼'을 오늘로 읽는 답이 늘었다.

**학습 때와 같은 글로 주고받는다** — 한 글자라도 다르면 정확도가 떨어진다.

- `llama-server` 는 `--reasoning off` 로 띄운다(프롬프트 끝에 빈 생각 블록 — 학습·재채점과 같다). 이 옵션은 `local_llm.json` 의 `args` 에 있다.
- 수정·삭제의 두 번째 호출에서 앞 턴의 도구 호출은 `<tool_call>{"name": …, "arguments": {…}}</tool_call>` 한 줄로 펴서 보낸다(`llm.wire_messages`).
  OpenAI 모양(`tool_calls`)으로 보내면 llama-server 가 줄바꿈을 넣어 학습 때와 다른 프롬프트가 된다.
- llama-server 는 이 모델의 도구 호출을 `tool_calls` 가 아니라 글로 돌려준다 → `llm.read_message` 가 `<tool_call>` 을 읽는다.
- 모델에 돌려주는 일정 목록(`tools.event_brief`)은 학습 데이터와 같은 모양이다 — 시각은 분 단위, `end` 가 없으면 키를 뺀다.
  한 번에 읽을 수 있는 양(8,192 토큰)을 넘지 않게 7,000자까지만 싣는다(`config.LOCAL_RESULT_CHARS`, 2026-12-31) — 다 못 실으면 바꿀 수 있는 내 일정만, 그래도 넘치면
  일부만 보고 엉뚱한 것을 고르게 하지 않고 `기간을 더 좁혀` 달라고 답한다. '이번 학기 스터디 지워 줘'처럼 긴 기간이면 늘 실패하던 것이다.

**진짜 파일로 확인하기**: `python tests/check_local_llm.py` 가 지금 이 OS 용 `llama-server` 를 받아 풀고, 시험용 아주 작은 모델(1.2MB)로 띄워 답 하나를 받은 뒤 끈다(1분 안쪽).
`--full` 을 붙이면 진짜 대화 모델(약 2.7GB · 메모리 약 4GB)까지 받아 "내일 오후 3시에 팀 회의 잡아줘"로 일정 등록 카드가 나오는지 본다.
맥은 팀에 기계가 없어 `.github/workflows/macos.yml` 이 GitHub 의 맥에서 돌린다 — `--full` 은 Actions 화면에서 직접 실행할 때 고른다.

**모델을 바꿀 때**: AI 저장소에서 새 GGUF 를 만들고 재채점한 뒤(가이드 10장 · `scripts/make_gguf.sh` · `scripts/eval_gguf.sh`) Hugging Face 에 올리고,
`local_llm.json` 의 `model`(`file` · `url` · `bytes` · `sha256`)을 그 파일 값으로 바꾼다. `system 문구`·`tools.json` 이 학습 데이터와 같은지는
AI 저장소의 `scripts/check_app_prompt.py` 로 본다.

개발·시험용 덮어쓰기(`.env` 또는 환경변수): `F9_MODEL_FILE=<gguf 경로>` · `F9_LLAMA_SERVER=<llama-server 경로>`(둘 다 주면 내려받지 않는다) ·
`F9_MODEL_URL` · `F9_LLAMA_THREADS` · `F9_LLAMA_CTX`(기본 8192) · `F9_LLAMA_IDLE`(초, 기본 600) · `F9_LOCAL_LLM=off`(내장 모델 끄기).

## 외부 AI — 사용자가 동의하고 자기 API 키를 넣었을 때만

대화 화면 입력창 위에서 `이 PC 안에서`(기본) / `외부 AI` 를 고른다. `외부 AI` 는 내장 모델보다 빠르고 답을 문장으로 쓰지만 **질문이 PC 밖으로 나간다** —
그래서 **동의 → 연결 저장 → 고르기** 순서를 서버가 지킨다(동의 전에는 키를 저장하지도, 바깥 주소로 요청하지도 않는다. 요구사항 F9-R45~R49 · 화면은 Frontend-Route 14-9).

| | |
|---|---|
| 연결 | 제공자(OpenAI · Google AI Studio · Upstage · Groq · OpenRouter · 직접 입력) · 주소 · 모델 · API 키. OpenAI 는 Responses API, 그 밖은 OpenAI 호환 `chat/completions`. 모델 이름은 코드에 두지 않는다 — 그 주소의 `/models` 에서 고르거나 직접 적는다 |
| 키 | **OS 금고에만** — Windows: DPAPI 로 암호화한 `data/external-key.bin`(이 Windows 계정으로만 풀린다) · macOS: 로그인 키체인. `data/external.json`(제공자 · 주소 · 모델 · 동의한 때 · 고른 엔진)에는 키가 없고, 로그 · API 응답에는 끝 4글자만 나온다 |
| 주소 | `https` 만 받는다. 내 PC 의 모델 서버(`localhost` · `127.0.0.1`)는 `http` · 키 없이 되고, 이때는 밖으로 나가지 않는다. 주소를 바꾸면 그 주소의 키를 다시 넣어야 한다(저장된 키를 다른 곳으로 보내지 않는다) · 다른 주소로 넘기는 응답(3xx)은 따라가지 않는다 |
| 보내는 것 | 이번 질문 · **지금과 같은 주소의** 외부 AI 로 주고받은 앞 턴(최근 6턴 — 연결한 곳을 바꾸면 예전 곳과 나눈 대화는 새 곳으로 보내지 않는다, 2026-12-31) · 도구가 읽은 값 중 정해 둔 칸 — 일정(제목 · 종류 · 일시 · 과목) · 과제(제목 · 과목 · 마감 · 급한 이유) · 시험(이름 · 과목 · 일시 · 장소) · 출결(상태 · 횟수) · 졸업 학점(남은 · 이수 · 필요) |
| 보내지 않는 것 | 이름 · 학번 · 연락처 · 성적 · 일정 메모 · 강의자료 · 장학/대외활동 · 프로필(이번 학기 과목이 없는 까닭에 든 학적 포함 — '과목이 없다'까지만) · e클래스 주소 · 로그인 정보 · `이 PC 안에서`로 나눈 턴. 도구가 준 값을 그대로 넘기지 않고, 위 칸만 골라 새로 만든다(`external_turn.py`) |
| 보내기 전 확인 | 글에 학번 · 주민등록번호 · 비밀번호처럼 보이는 것이 있으면 저장 · 전송 없이 `warn` 만 돌려준다 → 화면이 묻고, `confirmPii: true` 로 다시 보낼 때만 나간다(`privacy.py` — 막는 장치가 아니라 한 번 더 묻는 장치) |
| 도구 | 내장 모델과 같은 11개. 읽기는 값을 추려 돌려주고 **외부 AI 가 답을 쓴다**(+ 근거 화면 링크) · 쓰기는 미리보기만(실행은 [확인]) · 한 턴에 호출 6번 · 도구 8개까지 |
| 실패 | 502 — **내장 모델로 넘어가지 않는다.** 사용자 메시지는 남고 답만 없다. 화면에는 무엇을 하면 되는지만, 자세한 까닭은 `backend.log` 에만(키는 들어가지 않는다) |
| 지우기 | `DELETE /api/chat/external` — 키 · 연결 · 동의를 지우고 답하는 곳을 `local` 로 |

[대화 지우기]는 파일에서도 지운다 — 지운 자리를 덮어쓰고(`secure_delete`) 파일을 다시 쓴다(2026-12-31, `store.clear`).

아래 `.env` 의 `F9_LLM_*` 와는 **다른 길**이다 — 그것은 학습 모델을 다른 서버에서 돌려 보는 개발용이고 학습 때의 프롬프트를 그대로 쓴다.
외부 AI 연결은 사용자가 화면에서 저장한 것만 읽고 `.env` 로 대신 채우지 않는다.
구조는 Fiveguys 판 앱의 CA2 '내 AI API 키로 답하기'에서 가져왔다(캠퍼스 지식베이스 · 강의자료 도구 · 스트리밍은 가져오지 않았다).
**실제 제공자의 키로는 아직 확인하지 못했다** — 테스트는 가짜 서버로 돈다(요구사항정의서 F9 12절 · Q8).

## .env — 바깥 서버로 돌릴 때만

내장 모델을 쓰면 `.env` 가 필요 없다. AI팀 GPU 서버 등 **바깥 OpenAI 호환 서버**로 시험하려면 `.env.example` 을 `.env` 로 복사해 채운다 —
세 값이 다 있으면 내장 모델 대신 그 서버로 간다. **키는 커밋하지 않는다**(`.env` 는 gitignore, 사이드카 번들에도 들어가지 않는다).

```
F9_LLM_BASE_URL=http://127.0.0.1:8600/v1        # 내 PC 터널 → pod
F9_LLM_API_KEY=<UNIVUS_API_KEY 와 같은 값>
F9_LLM_MODEL=univus-f9
F9_LLM_TIMEOUT=60                                # 초 (기본: 바깥 서버 60 · 내장 모델 300)
# F9_LLM=off                                     # 대화 끄기
```

`F9_LLM_*` 가 없으면 공용 슬롯 `LLM_MAIN_BASE_URL` · `LLM_MAIN_API_KEY` · `LLM_MAIN_MODEL` 을 대신 받는다.
찾는 순서: `DATA_DIR/.env` → `DATA_DIR` 의 부모 `/.env` → `F9_Chat_agent/.env` (앞의 파일이 이긴다). 환경변수가 있으면 그것이 먼저다.
`.env` 값은 F9 안에서만 쓰고 **환경변수로 내보내지 않는다** — 같은 프로세스의 F11·F12 와 그 수집기가 F9 모델로 요청하지 않게.
설치본은 `%LOCALAPPDATA%\kr.univus.desktop\data\F9_Chat_agent\data\.env` 에 둔다.

대화를 보낼 수 없을 때 `/api/chat` 의 답: 모델을 아직 받지 않았으면 503 `대화 모델이 아직 없습니다 …`, 대화를 꺼 두었으면 503 `이 PC 에서는 대화를 꺼 두었습니다`,
모델 서버가 뜨지 못했거나 바깥 서버가 죽어 있으면 502.
`engine: "external"` 로 보냈을 때는 동의가 없으면 409, 연결(주소 · 모델 · 키)이 없으면 503, 외부 AI 가 답하지 못하면 502 다.

## 명령

```
cd F9_Chat_agent
python -m pytest tests -q                 # 테스트 (fastapi · httpx · pytest)
python -m chat status                     # LLM 설정 · 내장 모델 상태
python -m chat "내일 일정 뭐 있어?"         # 한 턴 (백엔드 없이 — 읽기 값은 비어 있다)
```
