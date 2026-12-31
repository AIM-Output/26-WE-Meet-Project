# desktop — 유니버스 데스크톱 앱 (Tauri + Python 사이드카)

유니버스는 **데스크톱 앱으로만** 실행한다 (2026-10-08 — 브라우저로 여는 로컬 웹 실행 방식·저장소 런처는 없앴다).
기능 코드(`C*_agent`·`F*_agent`)와 대시보드(`univ_us_local/`)를 설치형 앱으로 묶는다. 계획·결정은
[WE-Meet_데스크톱앱_맥지원_계획.md](../WE-Meet_데스크톱앱_맥지원_계획.md) 4단계.

```
UnivUs (Tauri, Rust)                         univus-backend (PyInstaller onedir, Python)
 ├ 시작 화면(splash) ─ 실행 ─────────────────▶ desktop.py: 앱 데이터 폴더 · 지난번 포트(없으면 빈 포트) · FastAPI
 │                     ◀── UNIVUS_READY {launchUrl} (표준출력)
 ├ 창 → http://127.0.0.1:<포트>/desktop/launch?code=… → 세션 쿠키(HttpOnly) → 대시보드
 ├ 트레이: 열기 · 로그인할 때 실행 · 종료          수집기·로그인 창·예약 실행 = 같은 실행 파일 --run-module eclass …
 └ 종료 → 표준입력 닫기 → 사이드카가 스스로 끝남   (기능별 .venv 가 없다 — osenv.module_cmd)
```

| 폴더·파일 | 내용 |
|---|---|
| `src-tauri/` | Rust 껍데기 — `src/main.rs`(사이드카·창·트레이·바깥 링크), `tauri.conf.json`, `icons/` |
| `src-tauri/tauri.dev.conf.json` | 개발 모드(`npm run dev`) 덧씌움 — 식별자 `.dev`, next dev 띄우기 |
| `splash/` | 서버가 뜰 때까지 보이는 시작 화면 (Tauri API 없음) |
| `sidecar/` | `univus-backend.spec`(PyInstaller) · `build.py` · `requirements.txt`(**저장소의 유일한 python venv** `sidecar/.venv` — 빌드·개발·테스트 공용) · `constraints.txt`(그 venv 에 들어가는 꾸러미의 시험한 판 — [올리는 법](../DEVELOPMENT.md#6-릴리스-팀원에게-배포)) |
| `cli.py` | 개발용 명령줄 — 기능 모듈을 개발 데이터(또는 `--app` 앱 데이터)로 돌린다 |
| `.dev-data/` | (git 제외) 개발 모드 데이터 |

## 동작

- **데이터**: 설치 폴더(`%LOCALAPPDATA%\UnivUs`)가 아니라 `%LOCALAPPDATA%\kr.univus.desktop\data` / `~/Library/Application Support/kr.univus.desktop/data` 에 기능 폴더와 같은 모양으로
  (`<폴더>/F6_Eclass_agent/data` …, C0 `osenv.appdata`). **이 폴더가 원본이다** — 저장소의 `data/`·`state/` 는 쓰지 않는다. 서버 로그 `logs/backend.log`, Chromium `pw-browsers/`.
- **Chromium**: 없거나 **앱에 든 Playwright 와 판이 다르면**(첫 실행 · 앱을 올린 뒤) 백그라운드로 받는다(`logs/browsers.log`). 받는 동안 로그인·가져오기는 "내려받는 중"이라고 답한다.
  폴더가 있는지만 보지 않는다 — Playwright 는 판마다 정해진 Chromium 만 띄워서(`chromium-1255` 처럼 폴더 이름 끝이 판 번호) 예전 판 폴더가 남아 있어도 쓸 수 없다. 받기에 성공하면 그때의 판 목록 해시를 `pw-browsers/.univus-browsers` 에 적고, 실행할 때마다 지금 것과 견준다(`desktop.py` `_ensure_browsers`, 2026-11-30). 옛 판 폴더는 Playwright 가 지운다.
- **대화 모델**(F9): 대화 화면에서 `모델 내려받기`를 눌렀을 때만 받는다 — 모델 약 2.7GB + `llama-server`(Windows 약 25MB · 맥 약 17MB)를 `F9_Chat_agent/data/llm/` 에, 크기·sha256 을 확인하고.
  대화를 처음 보낼 때 사이드카가 `llama-server` 를 127.0.0.1 의 빈 포트에 띄우고(띄울 때마다 새 키), 앱이 끝나면 같이 끈다. 자세한 것은 [F9_Chat_agent/README.md](../F9_Chat_agent/README.md).
- **주소**: 켤 때마다 같은 포트를 쓴다(앱 데이터 폴더의 `ports.txt` — 다른 프로그램이 쓰고 있으면 빈 포트로 뜨고, 다음에 비면 되돌아온다).
  화면이 기억하는 보기 · 정렬 · 접힘은 창의 localStorage 에 있고 그 자리는 주소마다 따로라서, 포트가 바뀌면 처음 상태로 열린다(2026-12-27).
- **보안**: 서버는 127.0.0.1 에만 열리고, 앱 창이 가진 세션 쿠키가 없으면 모든 요청에 403 —
  같은 PC 의 다른 프로그램·브라우저 탭이 성적·일정·로그인 세션을 다루는 API 를 부를 수 없다. 대시보드에는 Tauri API 를 열지 않는다.
- **창 닫기 = 트레이로 숨기기** (예약 수집·마감 알림은 계속). 완전히 끝내려면 트레이 → 종료. 두 번 실행하면 떠 있는 창을 앞으로.
- **사이드카가 뜻밖에 끝나면** 창이 시작 화면("다시 시작하는 중")으로 돌아가 사이드카를 다시 띄우고, 준비되면 보던 화면으로 돌아간다
  (`/desktop/launch?…&next=<경로>` — 이 서버 안 경로만). 새 사이드카가 앞 서버의 종료 코드를 `logs/backend.log` 에 적는다
  (`다시 시작 — 앞 서버가 종료 코드 0x… 로 끝나서 앱이 다시 띄움`). 10분 안에 세 번 넘게 끝나면 그만두고 시작 화면에 오류를 띄운다.
  로그 줄에는 시각이 붙고, 서버가 스스로 끝날 때는 `서버 끝 — <이유>` 가, Windows 콘솔 제어 이벤트(CTRL_CLOSE·LOGOFF·SHUTDOWN)를 받으면 그 이름이 남는다.
  `서버 끝` 줄 없이 `다시 시작` 이 나오면 밖에서 끝낸 것(강제 종료·충돌)이다 (2026-11-11 — 사이드카만 조용히 사라져 창이 '연결 거부'로 남았던 일).
- **기록 파일**(`logs/` · 기능 폴더의 `*.log`)은 2MB 를 넘으면 `.1` 로 접는다(C0 `osenv.rotate_log`) — 몇 달 켜 두어도 끝없이 커지지 않는다.
- **바깥 링크**(e클래스·학교 공지)는 기본 브라우저로, 강의자료 원문 등 로컬 주소는 앱 창으로.
- **내려받기**: Windows 는 앱 창이 스스로 저장하고 진행도 보여 준다. 맥의 앱 창은 맡아 주는 곳이 없으면 조용히 취소하므로 `main.rs` 의 `on_download` 가 '다운로드' 폴더에 저장하고 화면에 알린다.
- **새 버전 안내** (2026-12-27): 서버가 하루 한 번 GitHub 의 최신 릴리스를 묻고, 지금 버전(`tauri.conf.json` 의 `version`)보다 높으면 대시보드 맨 위에 한 줄로 알린다 — `univ_us_local/backend/app/updates.py`. 내려받는 곳을 여는 데까지만 하고 설치는 사람이 한다(아래 '코드 서명').
  물은 날 · 최신 버전 · 닫은 버전은 앱 데이터 폴더의 `update.json` 에 있다. 요청에는 사용자 정보도 지금 버전도 넣지 않는다.
  GitHub 은 로그인하지 않은 요청을 한 주소(IP)에서 한 시간에 60번까지만 받는다. 학교 와이파이처럼 여럿이 한 주소를 쓰면 답을 못 받는 날이 있는데, 그날은 조용히 넘어가고 다음 날 다시 묻는다.
  릴리스하기 전에 이 줄을 보려면 `desktop/.dev-data/update.json` 에 `{"latest": "9.9.9"}` 를 적고 `npm run dev`.
- **새 버전을 깔면** 앞 버전의 프로그램 폴더(`%LOCALAPPDATA%\UnivUs\sidecar`)를 먼저 비운다 (2026-12-27) — 덮어쓰기만 하면 새 버전에서 없앤 파일이 남고, 앱이 그것을 읽는다.
  앱이나 예약 수집이 돌고 있으면 묻고 끝낸 뒤에 비우고, '취소'하면 아무것도 지우지 않는다. 자료 폴더는 건드리지 않는다 — `src-tauri/installer/hooks.nsh`(프로그램 폴더나 서버 실행 파일의 이름을 바꾸면 여기도, `test_installer.py` 가 본다). 맥은 앱을 통째로 바꾸므로 남지 않는다.
- **새 버전을 깔아도 트레이의 '로그인할 때 실행'은 그대로** — 설치 창의 기본값('설치하기 전에 제거하기')은 앞 버전의 제거 프로그램을 돌리고, 그것이 시작 프로그램 등록까지 지운다. 설치 창이 뜰 때 적어 두었다가 다 깐 뒤에 되돌린다(`src-tauri/installer/hooks.nsh`, 2026-12-31).
- **앱을 지우면** 예약 실행도 함께 지운다 — `src-tauri/installer/hooks.nsh`(작업 이름을 바꾸면 여기도, `test_installer.py` 가 본다). 맥은 제거 프로그램이 없어 사용자가 끄고 지운다(설명서 '맥에서 앱 지우기').
- **학교 로그인**: 수집 원천 → e클래스 → `로그인 창 열기`(휴대폰 2차 인증 한 번) · `자동 로그인 정보 저장`(아이디·비밀번호를 DPAPI/키체인에 — 완전 무인).
- **예약 실행**: 대시보드 `켜기` 가 Windows 작업 스케줄러 / 맥 launchd 에 **앱 실행 파일**을 등록한다(`--run-module eclass tick` · `bachelor tick`). 휴대폰을 연결했으면 수집이 끝난 뒤 고른 종류의 새 자료와 알림을 서버에 올린다(`desktop.py` 의 `_send_to_phone`, C5) — 못 올려도 수집은 된 것이고 까닭은 그 실행 기록에 남는다.
  작업 이름 `UnivUs-F6-Eclass-Sync` · `UnivUs-F1-Academic-Sync`, launchd 라벨 `kr.univus.f6-eclass-sync` · `kr.univus.f1-academic-sync` — 바꾸면 기존 등록을 못 찾는다.
  Windows 에서 등록하는 것은 `UnivUs.exe`(창이 없는 프로그램)다 (2026-12-28). `--run-module` 로 불리면 `main()` 맨 앞에서 앱을 띄우지 않고 `sidecar\univus-backend.exe` 를 창 없이 띄우고,
  끝나기를 기다렸다가 같은 종료 코드로 끝난다(수집기를 못 띄우면 127) — `src-tauri/src/main.rs` 의 `run_module_if_asked`. 앱이 켜져 있어도 돈다(앱을 하나만 띄우는 장치보다 앞에서 갈린다).
  수집기는 이 프로세스에 묶여 있어(Job Object) 설치 프로그램이 `UnivUs.exe` 를 끝내면 함께 끝난다(설치 틀은 Windows 다시 시작 관리자로 끝낸다 — 창이 없는 이 프로세스도 바로 끝난다). 0.3.2 까지는 `powershell.exe -WindowStyle Hidden` 을 거쳤는데 Windows 11 의 기본 터미널에서는 창이 그대로 떴다 —
  그때 켜 둔 예약은 새 버전의 서버가 시작할 때 같은 주기로 다시 등록한다(`app/main.py` 의 `_upgrade_tasks`). 실행 파일 이름 · 자리 · 인자가 어긋나지 않는지는 `test_scheduled_runs.py` 가 본다.
  Rust 만 빌드해 시험할 때는 `cargo build --release` 가 만드는 `target/release/univus-desktop.exe`(이름만 다르다)에 `UNIVUS_SIDECAR=<수집기 실행 파일>` 을 주고 부른다.

## 빌드 (설치 파일)

준비: Python 3.12 · Node 20+ · Rust(rustup) · Windows 는 Visual Studio C++ 빌드 도구 / 맥은 Xcode 명령줄 도구.

```bash
py -3.12 desktop/sidecar/build.py     # 화면 npm run build → sidecar/.venv 맞추기 → PyInstaller (맥: python3.12 …)
cd desktop
npm install
npx tauri build                       # → src-tauri/target/release/bundle/ (Windows nsis 설치 파일 약 46MB · 맥 .app/.dmg)
```

- `univ_us_local/frontend/out` 은 커밋하지 않는다 — `build.py` 가 매번 만든다(이미 만들었으면 `--skip-frontend`). 만들기 전에 깔린 화면 꾸러미가 `package-lock.json` 과 같은지 보고, 다르면 `npm ci` 로 맞춘다 — `git pull` 만 하고 만들면 자동 검사가 시험한 것과 다른 판이 들어간다.
- 묶기 전에 `notices.py` 가 함께 싣는 공개 소프트웨어(npm · 파이썬 · Rust)의 저작권 고지를 모아 `out/licenses.txt` 로 만든다 — 설명서 첫 화면 맨 아래 '오픈소스 고지'가 연다.
- `npm run build` 뒤에는 `scripts/segment-files.mjs` 가 저절로 돈다(`postbuild`) — 윈도우에서 만들면 화면 이동용 파일의 이름이 어긋나 404 가 나던 것을 바로잡는다.
- `build.py` 는 마지막에 묶은 실행 파일로 `--self-check`(기능 폴더의 모든 모듈 import)를 돌린다 — PyInstaller 가 놓친 모듈은 그 기능을 쓸 때에야 터지므로(2026-10-08 `osenv.creds`) 실패하면 빌드도 실패한다.
  기능 코드(`osenv` 포함)는 PYZ 가 아니라 원본 `.py` 로 묶는다(`univus-backend.spec`).
- **모든 화면 열어 보기** — `desktop/check_screens.py` 가 빈 데이터(처음 설치한 상태)로 서버를 켜고 화면을 하나씩 열어 스크립트 오류 · 404 · 빈 화면 · 가로 넘침 · 서버 오류를 센다. 묶은 앱은 `--app`, 그림은 `--shots <폴더>`.
  맥의 앱 창과 같은 엔진은 `--engine webkit`(한 번 `python -m playwright install webkit`). 맥 자동 검사와 릴리스가 이것을 돌리고, 릴리스는 하나라도 걸리면 설치 파일을 만들지 않는다.
  멀쩡한 앱을 문제로 세지 않게 (2026-12-29): 화면마다 새 창에서 연다(한 창으로 차례로 넘기면, 첫 화면이 첫 설정으로 넘어가던 이동과 부딪쳐 맥에서 가끔 멈췄다) · 늦게 그려진 화면은 더 기다려 다시 잰다 · 화면을 닫을 때 Windows 의 서버 기록에 남는 '연결이 끊겼다'는 줄은 서버 오류로 세지 않는다. 이 예외들이 진짜 문제까지 빼지 않는지는 백엔드 `tests/test_check_screens.py` 가 본다.
- 설치본을 새로 깔기 전에 트레이 → 종료. 아이콘: `src-tauri/icons/source.png` 를 바꾸고 `npm run icon`.

## 개발 모드 (`npm run dev`)

설치본을 빌드하지 않고 소스 그대로 앱 창에서 돌린다. 화면(`univ_us_local/frontend/src`)을 고치면 창에 바로 반영되고,
백엔드·기능 코드(`.py`)를 고치면 `npm run dev` 를 다시 띄운다 (Rust `src-tauri/` 는 tauri dev 가 알아서 다시 빌드).

준비 (한 번):

```bash
py -3.12 -m venv desktop/sidecar/.venv                                          # 맥: python3.12 -m venv …
desktop/sidecar/.venv/Scripts/python -m pip install -r desktop/sidecar/requirements.txt   # 맥: …/.venv/bin/python
cd univ_us_local/frontend && npm ci && cd ../../desktop && npm install
```

```bash
cd desktop
npm run dev        # = tauri dev --config src-tauri/tauri.dev.conf.json
```

```
tauri dev ─ beforeDevCommand ─▶ next dev 127.0.0.1:3000 (univ_us_local/frontend, 즉시 반영)
   │                                   │ rewrites: /api · /desktop/launch · /study-calendar · /fonts/pretendard.woff2
   └ 디버그 빌드 창 ─ 실행 ─▶ desktop/sidecar/.venv python desktop.py --dev --port 8020 --frontend-url http://127.0.0.1:3000
                                         --data-root desktop/.dev-data
```

| | 설치본 | 개발 모드 |
|---|---|---|
| 식별자 | `kr.univus.desktop` | `kr.univus.desktop.dev` (`tauri.dev.conf.json`) — 설치본이 떠 있어도 따로 뜬다, WebView2 프로필도 따로 |
| 데이터 | `%LOCALAPPDATA%\kr.univus.desktop\data` | `desktop/.dev-data` (git 제외) |
| 화면 | 묶은 `frontend/out` | next dev (`:3000`) |
| 백엔드 | 사이드카 실행 파일, 지난번 포트(없으면 빈 포트) | 저장소 소스(`desktop/sidecar/.venv`), 포트 `8020` 고정 (`next.config.ts` 의 `BACKEND_URL` 기본값과 같아야 한다) |
| 로그인 창·수집기 | 같은 실행 파일 `--run-module` | 같은 venv python `-m` |
| Chromium | 앱 데이터 폴더 `pw-browsers/` | `desktop/sidecar/.venv/pw-browsers` (첫 실행 때 받는다) |
| 서버 로그 | `logs/backend.log` | tauri dev 터미널 |
| 예약 실행 | 켜기/끄기 됨 | **꺼짐** (`--dev` → `F1_TASKS`·`F6_TASKS=off`) — 같은 작업 이름이라 설치본 등록을 덮어쓰지 않게 |
| 새 버전 확인 | 하루 한 번 | **묻지 않는다** (`UNIVUS_UPDATE_CHECK=off`) — 적어 둔 답이 있으면 보여 주기는 한다 |

- **개발 데이터 채우기**: `.dev-data` 를 지운 뒤 `C0_Platform_agent` 에서 `python -m osenv copy-data --to ../desktop/.dev-data`
  (설치된 앱의 데이터를 복사, 덮어쓰지 않음). 비워 두면 첫 설정(온보딩) 화면부터 시작한다.
- **명령줄**: 개발 venv 를 켜고 저장소 루트에서 `python desktop/cli.py <패키지> …` — 예 `eclass sync --dry-run` · `bachelor list` · `login status`.
  `--app` 을 앞에 붙이면 설치된 앱의 데이터로 (앱이 떠 있으면 수집·쓰기는 피할 것). 패키지 목록은 `cli.py` 머리말.
- **테스트**: 기능 폴더마다 개발 venv 로 `python -m pytest tests -q` (C0 는 `python -m pytest C0_Platform_agent/tests -q`). CI 도 같은 꾸러미로 돈다 — `checks.yml`(Windows, PR 마다)와 `macos.yml`(맥).
- 3000·8020 포트가 비어 있어야 한다. 묶은 사이드카를 dev 창으로 시험하려면 `UNIVUS_SIDECAR=<sidecar/dist/…/univus-backend(.exe)>` (이때는 데이터·포트가 설치본 규칙).
- 앱 창 밖 브라우저로 `http://127.0.0.1:3000` 을 열면 API 가 403 이다 (세션 쿠키는 앱 창만 가진다) — 정상.

**주의 (Windows, Claude 데스크톱 앱 안에서 작업할 때)**: Claude 앱은 MSIX 패키지라, 거기서 띄운 프로세스가 `%LOCALAPPDATA%` 에 새로 만드는 파일은
실제 위치가 아니라 `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Local\` 로 간다. 설치 파일 실행·`copy-data --from`(기본 위치)은 그 안에서 하지 말 것.
개발 모드 데이터는 저장소 안(`desktop/.dev-data`)이라 영향이 없다.

## 코드 서명 — 설치할 때 나오는 보안 경고 (2026-12-27 조사)

지금은 서명이 없다. Windows 는 "Windows의 PC 보호"가 뜨고(추가 정보 → 실행), Windows 11 의 스마트 앱 컨트롤이 켜진 PC 에서는 아예 막힌다.
맥은 임시 서명(`signingIdentity: "-"`)이라 처음 한 번 '그래도 열기'를 눌러야 한다. **코드만 고쳐서 없애는 방법은 없다** —
Windows 는 파일과 서명자의 [평판](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)을 보고, 서명이 없으면 새 버전마다 0 에서 다시 시작한다.

| 길 | 비용 | 팀이 직접 할 일 | 얻는 것 |
|---|---|---|---|
| [SignPath Foundation](https://signpath.org/terms) (오픈소스용) | 무료 | 저장소 라이선스 정하기 · 팀원 모두 2단계 인증 · README 에 서명 정책 절 · 신청 | 서명자 'SignPath Foundation'. 버전이 바뀌어도 평판이 이어져 경고가 차차 사라진다 |
| [Microsoft Store](https://learn.microsoft.com/en-us/windows/apps/publish/whats-new-individual-developer) | 무료 (개인 등록) | 개발자 계정(신분증 확인) · 심사 | 스토어에서 받으면 경고가 없다. 다만 앱을 MSIX 로 다시 묶어야 한다 — 예약 실행 · 로그인할 때 실행 · 데이터 폴더가 모두 걸리는 따로 큰 작업 |
| [Azure Artifact Signing](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) | 월 $9.99 | 사업자 확인이 되는 조직 계정 (개인은 미국 · 캐나다만) | 조직 이름으로 서명 |
| [Apple Developer Program](https://v2.tauri.app/distribute/sign/macos/) | 연 $99 | 가입 · Developer ID 인증서 · 저장소 비밀값 등록 | 맥에서 '그래도 열기' 없이 열린다 (공증) |

이미 해 둔 것: 실행 파일 두 개의 이름 · 버전 · 저작권 · 아이콘(`tauri.conf.json`, 사이드카는 `univus-backend.spec` 의 `file_info`), 소개 주소, UPX 압축 안 함, 설치 파일은 공개된 코드에서 GitHub Actions 가 만듦.

길이 정해지면 고칠 곳
- **Windows**: 서명할 것은 `UnivUs.exe` · 제거 프로그램 · 설치 파일(Tauri `bundle.windows.signCommand` 가 맡는다)과 `univus-backend.exe`(resources 라 Tauri 가 서명하지 않는다 — `npx tauri build` 전에 따로).
- **맥**: `signingIdentity: "-"` 를 지우고 `release.yml` 의 마지막 단계에 `APPLE_CERTIFICATE` · `APPLE_CERTIFICATE_PASSWORD` · `APPLE_SIGNING_IDENTITY` 와 공증용 값(`APPLE_ID` · `APPLE_PASSWORD` · `APPLE_TEAM_ID`). 사이드카 안의 실행 파일도 같은 인증서로 — `univus-backend.spec` 의 `codesign_identity` · `entitlements_file`.
- `tauri.conf.json` 에 `publisher` 를 넣지 말 것 — 설치 프로그램이 앞 버전의 설치 위치를 적어 두는 자리(`HKCU\Software\univus\UnivUs`)가 달라져, 이미 깐 사람이 새 버전으로 올릴 때 앞 버전을 찾지 못한다.

## 아직 안 한 것 (계획 문서 4단계)

- 코드 서명 — 위 절에서 길을 고르고 팀이 신청해야 한다
- 자동 업데이트(tauri-plugin-updater) — 서명 키·배포 위치(GitHub Releases) 결정 필요. 지금은 새 버전이 나왔다고 알리기만 한다(위 '새 버전 안내')
- 인텔 맥용 설치 파일 (CI 는 Apple Silicon 만 만든다)

설치 파일·릴리스는 `.github/workflows/release.yml` — 버전 태그(`v*`)를 push 하면 Windows `.exe`·맥 `.dmg` 를 만들어 Releases 초안에 올린다. 순서는 [DEVELOPMENT.md](../DEVELOPMENT.md) 6절.
