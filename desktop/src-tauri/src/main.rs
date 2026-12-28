// 유니버스 데스크톱 앱 껍데기 — 창·트레이만 맡고, 일은 로컬 서버 사이드카(univus-backend, PyInstaller)가 한다.
//
//   1. 시작 화면(splash)을 띄우고 사이드카를 `--exit-with-stdin` 으로 실행한다 (콘솔 창 없이).
//   2. 사이드카가 표준출력에 `UNIVUS_READY {"launchUrl": …}` 를 쓰면 창을 그 주소로 보낸다
//      → 서버가 한 번 쓰는 코드를 세션 쿠키로 바꿔 준다(univ_us_local/backend/app/main.py). 다른 프로그램은 API 를 못 부른다.
//   3. 창을 닫으면 트레이로 숨는다(예약 수집·마감 알림이 계속 돈다). 트레이 메뉴: 열기 · 로그인할 때 실행 · 종료.
//   4. 종료하면 사이드카의 표준입력을 닫아 스스로 끝나게 하고, 5초 안에 안 끝나면 강제로 끝낸다.
//   5. 사이드카가 뜻밖에 끝나면 시작 화면으로 돌아가 다시 띄우고, 준비되면 보던 화면으로 돌아간다.
//      종료 코드는 새 사이드카가 backend.log 에 적는다. 10분 안에 세 번 넘게 끝나면 그만두고 시작 화면에 알린다.
//      (2026-11-11: 사이드카만 조용히 사라져 창이 127.0.0.1 연결 거부로 남았고, 로그에 언제·왜가 없었다)
//   6. 예약 수집(Windows) — 작업 스케줄러가 이 실행 파일을 `--run-module <모듈> …` 로 부르면 앱(창·트레이)을 띄우지 않고
//      사이드카를 같은 인자로 콘솔 창 없이 실행한 뒤 그 종료 코드로 끝난다 (run_module_if_asked).
//   학교 사이트 등 바깥 주소는 앱 창이 아니라 기본 브라우저로 연다. 대시보드(127.0.0.1)에는 Tauri API 를 열지 않는다.
//   강의자료 내려받기는 Windows 에서는 앱 창(WebView2)이 스스로 하고, 맥에서는 여기서 맡는다(on_download).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::collections::HashMap;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::{DownloadEvent, NewWindowResponse};
use tauri::window::Color;
use tauri::{AppHandle, Manager, RunEvent, Url, Webview, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_opener::OpenerExt;

const READY_PREFIX: &str = "UNIVUS_READY ";
// 디자인 v3 "Paper & Pine" 바탕색 (univ_us_local/frontend/DESIGN.md) — 종이 #F8F4F0 (다크 모드 없음)
const PAPER: Color = Color(0xf8, 0xf4, 0xf0, 0xff);
const HIDDEN_ARG: &str = "--hidden"; // 로그인할 때 자동 실행이면 창 없이 트레이로만
#[cfg(windows)]
const RUN_MODULE_ARG: &str = "--run-module"; // 예약 수집이 이 실행 파일을 부를 때의 첫 인자 — 사이드카의 같은 인자(desktop.py)로 그대로 넘긴다
#[cfg(windows)]
const EXIT_NO_SIDECAR: i32 = 127; // 예약 수집인데 사이드카를 띄우지 못함 — 수집기의 종료 코드(0~4)와 겹치지 않는 값
// 창을 닫았을 때 아이콘이 남는 곳 — 안내 문구에 쓴다 (화면 쪽은 frontend/src/lib/os.ts)
const TRAY_PLACE: &str = if cfg!(target_os = "macos") { "화면 위 메뉴 막대" } else { "작업 표시줄 오른쪽 아래" };

// 뜻밖에 끝난 사이드카를 다시 띄우는 한도 — 이 시간 안에 이만큼 넘게 끝나면 고장으로 보고 그만둔다
const RESTART_WINDOW: Duration = Duration::from_secs(10 * 60);
const MAX_RESTARTS: usize = 3;

#[derive(Default)]
struct Sidecar {
    child: Mutex<Option<Child>>,
    quitting: AtomicBool,                // 트레이 '종료'·앱 끝 — 이때 사이드카가 끝나는 것은 정상
    restarts: Mutex<Vec<Instant>>,       // 최근 다시 띄운 시각 (RESTART_WINDOW 안의 것만 남긴다)
    splash: Mutex<Option<Url>>,          // 시작 화면 주소 (첫 준비 줄 때 창이 보고 있던 주소)
    resume: Mutex<Option<String>>,       // 다시 띄운 뒤 돌아갈 대시보드 경로 (/exams?tab=… 등)
}

/// 내려받는 중인 파일 — 요청 주소 → 저장할 이름 (맥은 끝났을 때 어디에 저장했는지 알려 주지 않아 시작할 때 적어 둔다)
#[derive(Default)]
struct Downloads(Mutex<HashMap<String, String>>);

/// 사이드카를 띄울 명령 — 설치본은 resources/sidecar/ 의 실행 파일.
/// 디버그 빌드(`npm run dev` = tauri dev)는 저장소 소스를 desktop/sidecar/.venv(사이드카 빌드와 같은 venv)의 python 으로 바로 띄운다.
/// UNIVUS_SIDECAR=<실행 파일> 이면 그것을 쓴다 — 묶은 사이드카(desktop/sidecar/dist)를 dev 껍데기로 시험할 때.
fn sidecar_command(app: &AppHandle) -> Result<Command, String> {
    if let Ok(p) = std::env::var("UNIVUS_SIDECAR") {
        return Ok(exe_command(PathBuf::from(p)));
    }
    if cfg!(debug_assertions) {
        return dev_command();
    }
    let exe = if cfg!(windows) { "univus-backend.exe" } else { "univus-backend" };
    match app.path().resource_dir() {
        Ok(dir) if dir.join("sidecar").join(exe).exists() => Ok(exe_command(dir.join("sidecar").join(exe))),
        _ => Err("앱 파일 일부를 찾지 못했습니다 — 유니버스를 다시 설치해 주세요".into()),
    }
}

fn exe_command(path: PathBuf) -> Command {
    let mut cmd = Command::new(&path);
    if let Some(dir) = path.parent() {
        cmd.current_dir(dir);
    }
    cmd
}

// 개발 모드 — next dev(화면 즉시 반영)는 tauri.dev.conf.json 의 beforeDevCommand 가 띄우고, 백엔드는 이 포트에 고정한다
// (next.config.ts 의 BACKEND_URL 기본값과 같아야 한다). 데이터는 설치된 앱과 따로 desktop/.dev-data.
const DEV_BACKEND_PORT: &str = "8020";
const DEV_FRONTEND_URL: &str = "http://127.0.0.1:3000";

fn dev_command() -> Result<Command, String> {
    let desktop = PathBuf::from(env!("CARGO_MANIFEST_DIR")).parent().map(PathBuf::from).unwrap_or_default();
    let repo = desktop.parent().map(PathBuf::from).unwrap_or_default();
    let backend = repo.join("univ_us_local").join("backend");
    let venv = desktop.join("sidecar").join(".venv");
    let py = if cfg!(windows) { venv.join("Scripts").join("python.exe") } else { venv.join("bin").join("python") };
    if !py.exists() {
        return Err(format!("개발 모드: {} 이(가) 없습니다 — desktop/README.md 의 개발 준비를 먼저 하세요", py.display()));
    }
    let mut cmd = Command::new(py);
    cmd.current_dir(&backend)
        .args(["-X", "utf8", "desktop.py", "--dev", "--port", DEV_BACKEND_PORT, "--frontend-url", DEV_FRONTEND_URL])
        .arg("--data-root")
        .arg(desktop.join(".dev-data"));
    Ok(cmd)
}

/// 시작 화면의 안내 문구를 바꾼다 (대시보드로 넘어간 뒤에는 #msg 가 없어 아무 일도 없다)
fn show_status(app: &AppHandle, msg: &str) {
    if let Some(w) = app.get_webview_window("main") {
        let text = serde_json::to_string(msg).unwrap_or_default();
        let _ = w.eval(&format!("var m=document.getElementById('msg'); if (m) m.textContent = {text};"));
    }
}

/// 사이드카를 띄운다. `restart_note` 가 있으면 다시 띄우는 것 — 새 사이드카가 그 사연(앞 서버의 종료 코드)을 로그에 적는다.
fn start_sidecar(app: &AppHandle, restart_note: Option<String>) -> Result<(), String> {
    let mut cmd = sidecar_command(app)?;
    // 개발 모드는 서버 로그를 tauri dev 터미널에 그대로 보인다 (설치본은 앱 데이터 폴더/logs/backend.log)
    let stderr = if cfg!(debug_assertions) { Stdio::inherit() } else { Stdio::null() };
    cmd.arg("--exit-with-stdin").stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(stderr);
    if let Some(note) = restart_note {
        cmd.env("UNIVUS_RESTART_NOTE", note);
    }
    #[cfg(all(windows, not(debug_assertions)))]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW — 콘솔 창을 띄우지 않는다 (디버그 빌드는 tauri dev 콘솔을 같이 쓴다)
    }
    let mut child = cmd.spawn().map_err(|e| format!("앱 안의 프로그램을 켜지 못했습니다 — 유니버스를 다시 설치해 주세요 ({e})"))?;
    let pid = child.id();
    let stdout = child.stdout.take();
    app.state::<Sidecar>().child.lock().unwrap().replace(child);

    let handle = app.clone();
    std::thread::spawn(move || {
        let Some(out) = stdout else { return };
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            let Some(json) = line.strip_prefix(READY_PREFIX) else { continue };
            let url = serde_json::from_str::<serde_json::Value>(json)
                .ok()
                .and_then(|v| v["launchUrl"].as_str().and_then(|s| Url::parse(s).ok()));
            match (url, handle.get_webview_window("main")) {
                (Some(mut u), Some(w)) => {
                    let st = handle.state::<Sidecar>();
                    // 시작 화면 주소는 처음 준비될 때 창에서 읽는다 — 창을 만든 직후에는 아직 about:blank 다 (2026-11-11 실측)
                    let mut splash = st.splash.lock().unwrap();
                    if splash.is_none() {
                        *splash = w.url().ok().filter(|s| s.scheme() != "about");
                    }
                    drop(splash);
                    // 다시 띄운 것이면 보던 화면으로 (서버의 /desktop/launch 가 같은 주소 안 경로만 받는다)
                    if let Some(next) = st.resume.lock().unwrap().take() {
                        u.query_pairs_mut().append_pair("next", &next);
                    }
                    let _ = w.navigate(u);
                }
                _ => show_status(&handle, "준비됐다는 신호를 읽지 못했습니다 — 유니버스를 다시 실행해 주세요"),
            }
        }
    });

    // 끝났는지는 표준출력 EOF 가 아니라 프로세스로 본다 — 사이드카가 띄운 자식(수집기·로그인 창)이
    // 표준출력 핸들을 물려받아 살아 있으면 사이드카가 죽어도 EOF 가 오지 않는다
    let handle = app.clone();
    std::thread::spawn(move || loop {
        std::thread::sleep(Duration::from_secs(1));
        let status = {
            let st = handle.state::<Sidecar>();
            let mut slot = st.child.lock().unwrap();
            match slot.as_mut() {
                Some(c) if c.id() == pid => match c.try_wait() {
                    Ok(None) => continue,
                    Ok(Some(s)) => {
                        slot.take();
                        Ok(s)
                    }
                    Err(e) => {
                        slot.take();
                        Err(e)
                    }
                },
                _ => return, // stop_sidecar 가 가져갔다(앱 종료) — 또는 이미 새 사이드카로 바뀌었다
            }
        };
        on_sidecar_exit(&handle, status);
        return;
    });
    Ok(())
}

/// 사이드카가 끝났다 — 앱을 끝내는 중이 아니면 뜻밖의 종료이므로 다시 띄운다.
fn on_sidecar_exit(app: &AppHandle, status: std::io::Result<ExitStatus>) {
    let st = app.state::<Sidecar>();
    if st.quitting.load(Ordering::SeqCst) {
        return;
    }
    let code = exit_code(status);

    // 보던 대시보드 화면을 기억하고 시작 화면으로 — 죽은 서버 주소의 '연결 거부' 화면에 남지 않게
    if let Some(w) = app.get_webview_window("main") {
        let splash = st.splash.lock().unwrap().clone();
        if let Some(path) = w.url().ok().and_then(|u| dashboard_path(&u, splash.as_ref())) {
            st.resume.lock().unwrap().replace(path);
        }
    }
    let now = Instant::now();
    let allowed = {
        let mut times = st.restarts.lock().unwrap();
        times.retain(|t| now.duration_since(*t) < RESTART_WINDOW);
        let ok = times.len() < MAX_RESTARTS;
        if ok {
            times.push(now);
        }
        ok
    };
    if !allowed {
        show_splash(app, Some(&format!(
            "유니버스가 자꾸 멈춥니다 — {TRAY_PLACE}의 유니버스 아이콘을 오른쪽 버튼으로 눌러 '종료'한 뒤 다시 실행해 주세요 (종료 코드 {code} · 자세한 기록: 앱 데이터 폴더의 logs/backend.log)"
        )));
        return;
    }
    show_splash(app, None);
    std::thread::sleep(Duration::from_secs(1)); // 바로 다시 죽는 경우에 빈틈 없이 도는 것을 막는다
    if st.quitting.load(Ordering::SeqCst) {
        return;
    }
    if let Err(msg) = start_sidecar(app, Some(format!("앞 서버가 종료 코드 {code} 로 끝나서 앱이 다시 띄움"))) {
        show_splash(app, Some(&msg));
    }
}

/// 종료 코드 글자 — Windows 는 NTSTATUS 처럼 16진수(0xC000013A = Ctrl+C·콘솔 닫힘, 0xC0000005 = 메모리 접근 위반)
fn exit_code(status: std::io::Result<ExitStatus>) -> String {
    match status {
        Ok(s) => match s.code() {
            Some(c) if cfg!(windows) => format!("{:#010X}", c as u32),
            Some(c) => c.to_string(),
            None => s.to_string(), // 유닉스 신호
        },
        Err(e) => format!("알 수 없음({e})"),
    }
}

/// 대시보드(로컬 서버) 주소이면 경로+쿼리 — 시작 화면·실행 코드 주소는 돌아갈 곳이 아니다
/// (개발 모드의 시작 화면은 tauri dev 가 http://127.0.0.1:1430 에서 보여 주므로 주소의 출처로 가른다)
fn dashboard_path(url: &Url, splash: Option<&Url>) -> Option<String> {
    let local = matches!(url.scheme(), "http" | "https") && matches!(url.host_str(), Some("127.0.0.1") | Some("localhost"));
    let is_splash = splash.is_some_and(|s| s.origin() == url.origin());
    if !local || is_splash || url.path().starts_with("/desktop/") {
        return None;
    }
    Some(match url.query() {
        Some(q) => format!("{}?{q}", url.path()),
        None => url.path().to_string(),
    })
}

/// 창을 시작 화면으로 — error 가 없으면 '다시 시작하는 중', 있으면 오류 모양 (splash/index.html 이 쿼리를 읽는다)
fn show_splash(app: &AppHandle, error: Option<&str>) {
    // 처음 준비되기 전에 끝났으면 아직 모른다 — Tauri 2 의 앱 주소 (Windows http://tauri.localhost · 맥 tauri://localhost)
    let saved = app.state::<Sidecar>().splash.lock().unwrap().clone();
    let fallback = if cfg!(windows) { "http://tauri.localhost/index.html" } else { "tauri://localhost/index.html" };
    let Some(mut url) = saved.or_else(|| Url::parse(fallback).ok()) else { return };
    url.set_query(None);
    match error {
        Some(e) => url.query_pairs_mut().append_pair("error", e),
        None => url.query_pairs_mut().append_pair("restart", "1"),
    };
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.navigate(url);
    }
}

fn stop_sidecar(app: &AppHandle) {
    let st = app.state::<Sidecar>();
    st.quitting.store(true, Ordering::SeqCst); // 이제 끝나는 사이드카는 다시 띄우지 않는다
    let Some(mut child) = st.child.lock().unwrap().take() else { return };
    drop(child.stdin.take()); // 표준입력을 닫으면 사이드카가 스스로 끝난다 (--exit-with-stdin)
    for _ in 0..50 {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    let _ = child.kill();
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

/// 앱 창 안에서 열어도 되는 주소 — 시작 화면(tauri://, http://tauri.localhost)과 로컬 서버(127.0.0.1)
fn is_local(url: &Url) -> bool {
    matches!(url.scheme(), "tauri" | "about" | "data")
        || matches!(url.host_str(), Some("127.0.0.1") | Some("localhost") | Some("tauri.localhost"))
}

fn open_outside(app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "http" | "https" | "mailto") {
        let res = app.opener().open_url(url.as_str(), None::<&str>);
        #[cfg(debug_assertions)]
        eprintln!("desktop: 바깥 링크 → 기본 브라우저 {url} ({res:?})"); // 개발 모드(tauri dev) 터미널에만
        let _ = res;
    }
}

/// 맥에서 내려받기 — 맥의 앱 창(WKWebView)은 맡아 주는 곳이 없으면 내려받기를 조용히 취소한다
/// (강의자료 '내려받기'를 눌러도 아무 일도 일어나지 않았다, 2026-12-27 확인).
/// '다운로드' 폴더에 저장하고(같은 이름이 있으면 번호가 붙는다), 끝나면 화면에 알린다 — 맥에는 브라우저 같은 내려받기 표시가 없다.
/// 화면 쪽은 frontend/src/components/app/DownloadNotice.tsx.
fn on_download(webview: Webview, event: DownloadEvent<'_>) -> bool {
    let downloads = webview.state::<Downloads>();
    match event {
        DownloadEvent::Requested { url, destination } => {
            if !is_local(&url) {
                return false; // 앱 창에서 내려받는 것은 이 앱의 자료뿐이다 — 바깥 파일은 기본 브라우저가 연다
            }
            let name = destination.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
            downloads.0.lock().unwrap().insert(url.to_string(), name);
        }
        DownloadEvent::Finished { url, success, .. } => {
            let name = downloads.0.lock().unwrap().remove(url.as_str()).unwrap_or_default();
            let detail = serde_json::json!({ "name": name, "ok": success });
            let _ = webview.eval(format!("window.dispatchEvent(new CustomEvent('univus:download', {{ detail: {detail} }}))"));
        }
        _ => {}
    }
    true
}

/// macOS 가 다운로드 폴더 등에서 연 앱을 임시 경로(/private/var/folders/…/AppTranslocation/…)로 옮겨 실행했는지
fn translocated() -> bool {
    std::env::current_exe().map(|p| p.to_string_lossy().contains("/AppTranslocation/")).unwrap_or(false)
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "유니버스 열기", true, None::<&str>)?;
    let on_login = app.autolaunch().is_enabled().unwrap_or(false);
    let autostart = CheckMenuItem::with_id(app, "autostart", "로그인할 때 실행", true, on_login, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "종료", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &autostart, &PredefinedMenuItem::separator(app)?, &quit])?;
    let check = autostart.clone();
    TrayIconBuilder::with_id("main")
        .icon(app.default_window_icon().cloned().expect("앱 아이콘"))
        .tooltip("유니버스")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, ev| match ev.id().as_ref() {
            "open" => show_main(app),
            "autostart" => {
                let want = check.is_checked().unwrap_or(false);
                let al = app.autolaunch();
                if want && translocated() {
                    // 격리(App Translocation) 경로는 다음 부팅에 사라진다 — 그 경로로 로그인 항목을 쓰지 않는다
                    let _ = check.set_checked(false);
                    let _ = check.set_text("로그인할 때 실행 — 먼저 응용 프로그램 폴더로 옮겨 주세요");
                    return;
                }
                let _ = if want { al.enable() } else { al.disable() };
                let _ = check.set_checked(al.is_enabled().unwrap_or(false));
            }
            "quit" => {
                stop_sidecar(app);
                app.exit(0);
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, ev| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = ev {
                show_main(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

/// 예약 수집 (Windows) — 작업 스케줄러가 `UnivUs.exe --run-module eclass tick --log …` 로 부르면 앱을 띄우지 않고
/// 사이드카를 같은 인자로 **콘솔 창 없이** 실행해, 끝나면 그 종료 코드로 끝난다. 그렇게 불린 것이 아니면 그냥 돌아온다.
///
/// 작업 스케줄러가 콘솔 프로그램(사이드카 · powershell)을 직접 부르면 Windows 가 콘솔 창을 만든다. Windows 11 에서는 그 창이
/// Windows 터미널이고 `powershell -WindowStyle Hidden` 으로도 숨겨지지 않아, 수집하는 몇 분 동안(연결이 안 돼 재시도를 기다리면
/// 한 시간 넘게) 화면에 떠 있었다 (2026-12-28 실측). 이 실행 파일은 콘솔이 없는 프로그램이라 창이 생기지 않고,
/// 자식은 CREATE_NO_WINDOW 로 띄운다 — 앱이 사이드카를 띄울 때(start_sidecar)와 같다.
///
/// main 의 맨 앞에서 부른다 — '한 번만 실행'(single_instance)보다 앞이어야 앱이 켜져 있어도 예약 수집이 돈다.
/// 현재 폴더는 바꾸지 않는다: 작업 스케줄러가 정해 준 기능 폴더에서 사이드카가 모듈을 찾는다 (desktop.py run_module).
#[cfg(windows)]
fn run_module_if_asked() {
    use std::os::windows::process::CommandExt;

    let mut args = std::env::args_os().skip(1);
    if args.next().as_deref() != Some(std::ffi::OsStr::new(RUN_MODULE_ARG)) {
        return;
    }
    // 사이드카 자리 — 설치본은 이 실행 파일 옆의 sidecar 폴더. UNIVUS_SIDECAR 는 앱을 띄울 때(sidecar_command)와 같은 시험용 길
    let sidecar = std::env::var_os("UNIVUS_SIDECAR").map(PathBuf::from).or_else(|| {
        let dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
        Some(dir.join("sidecar").join("univus-backend.exe"))
    });
    let child = sidecar.and_then(|exe| {
        Command::new(exe)
            .arg(RUN_MODULE_ARG)
            .args(args)
            .stdin(Stdio::null())
            .stdout(Stdio::null()) // 수집기는 --log 파일에 쓴다
            .stderr(Stdio::null())
            .creation_flags(0x0800_0000) // CREATE_NO_WINDOW
            .spawn()
            .ok()
    });
    let code = match child {
        Some(mut child) => {
            tie_to_this_process(&child);
            child.wait().ok().and_then(|s| s.code()).unwrap_or(1)
        }
        None => EXIT_NO_SIDECAR,
    };
    std::process::exit(code);
}

/// 자식을 이 프로세스에 묶는다 (Windows 작업 개체) — 이 프로세스가 끝나면 자식과 그 자식(Chromium)까지 Windows 가 끝낸다.
/// 작업 스케줄러의 '끝내기'·시간 제한과 설치 프로그램은 이 프로세스를 끝낸다. 그때 수집기가 남으면 설치 폴더의 파일을 쥐고 있어
/// 새 버전을 까는 길을 막는다 (installer/hooks.nsh). 묶지 못해도 수집은 그대로 돈다.
#[cfg(windows)]
fn tie_to_this_process(child: &Child) {
    use std::ffi::c_void;
    use std::os::windows::io::AsRawHandle;

    // JOBOBJECT_EXTENDED_LIMIT_INFORMATION — 칸의 순서와 크기는 Windows 가 정한 것이다 (64비트에서 144바이트)
    #[repr(C)]
    #[derive(Default)]
    struct BasicLimits {
        per_process_user_time_limit: i64,
        per_job_user_time_limit: i64,
        limit_flags: u32,
        minimum_working_set_size: usize,
        maximum_working_set_size: usize,
        active_process_limit: u32,
        affinity: usize,
        priority_class: u32,
        scheduling_class: u32,
    }
    #[repr(C)]
    #[derive(Default)]
    struct ExtendedLimits {
        basic: BasicLimits,
        io_info: [u64; 6],
        process_memory_limit: usize,
        job_memory_limit: usize,
        peak_process_memory_used: usize,
        peak_job_memory_used: usize,
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn CreateJobObjectW(attributes: *const c_void, name: *const u16) -> *mut c_void;
        fn SetInformationJobObject(job: *mut c_void, class: i32, info: *const c_void, size: u32) -> i32;
        fn AssignProcessToJobObject(job: *mut c_void, process: *mut c_void) -> i32;
    }
    const EXTENDED_LIMIT_INFORMATION: i32 = 9; // JobObjectExtendedLimitInformation
    const KILL_ON_JOB_CLOSE: u32 = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

    let mut limits = ExtendedLimits::default();
    limits.basic.limit_flags = KILL_ON_JOB_CLOSE;
    // 작업 개체의 핸들은 닫지 않는다 — 이 프로세스가 끝날 때 Windows 가 닫고, 그때 아직 남은 프로세스가 끝난다
    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        let size = std::mem::size_of::<ExtendedLimits>() as u32;
        if !job.is_null() && SetInformationJobObject(job, EXTENDED_LIMIT_INFORMATION, &limits as *const ExtendedLimits as *const c_void, size) != 0 {
            AssignProcessToJobObject(job, child.as_raw_handle() as *mut c_void);
        }
    }
}

fn main() {
    #[cfg(windows)]
    run_module_if_asked(); // 예약 수집으로 불렸으면 여기서 끝난다 — 앱은 시작하지 않는다
    let app = tauri::Builder::default()
        // 두 번째로 실행하면 새로 띄우지 않고 떠 있는 창을 앞으로 (사이드카가 둘이 되지 않게) — 맨 먼저 등록해야 한다
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_main(app)))
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec![HIDDEN_ARG])))
        // 링크 클릭 가로채기(open_js_links_on_click)는 끈다 — 그 스크립트는 target="_blank" 클릭을 막고 Tauri API(IPC)로 열려고 하는데,
        // 대시보드(127.0.0.1)에는 Tauri API 를 열지 않으므로 아무것도 열리지 않았다(e클래스·학사일정 '원문 보기', 2026-10-08).
        // 새 창 요청은 아래 on_new_window 가 받는다 — 바깥 주소는 기본 브라우저, 로컬 주소는 앱 창.
        .plugin(tauri_plugin_opener::Builder::new().open_js_links_on_click(false).build())
        .manage(Sidecar::default())
        .manage(Downloads::default())
        .setup(|app| {
            let handle = app.handle().clone();
            let nav = handle.clone();
            let popup = handle.clone();
            let hidden = std::env::args().any(|a| a == HIDDEN_ARG);
            let mut window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("유니버스")
                .inner_size(1280.0, 860.0)
                .min_inner_size(960.0, 640.0)
                // 창 바탕 = 디자인 v3 종이색 — 시작 화면 → 대시보드로 넘어갈 때 흰색이 번쩍이지 않게
                .background_color(PAPER)
                .visible(!hidden)
                // Tauri 의 파일 끌어놓기 처리를 끈다 — 켜 두면 Windows(WebView2)에서 화면의 HTML5 끌어놓기가 막혀
                // 강의자료(F4) '파일 끌어다 추가'가 브라우저와 달리 동작하지 않는다. Tauri 의 DragDropEvent 는 쓰지 않는다.
                .disable_drag_drop_handler()
                .on_navigation(move |url| {
                    if is_local(url) {
                        return true;
                    }
                    open_outside(&nav, url); // 학교 사이트 등은 기본 브라우저로
                    false
                })
                .on_new_window(move |url, _features| {
                    // target="_blank" — 로컬 서버(강의자료 원문 등)는 앱 창으로(세션 쿠키 공유), 바깥 주소는 기본 브라우저로
                    if is_local(&url) {
                        #[cfg(debug_assertions)]
                        eprintln!("desktop: 새 앱 창 {url}");
                        NewWindowResponse::Allow
                    } else {
                        open_outside(&popup, &url);
                        NewWindowResponse::Deny
                    }
                });
            if cfg!(target_os = "macos") {
                window = window.on_download(on_download); // Windows 는 앱 창이 스스로 저장하고 진행도 보여 준다 — 끼어들지 않는다
            }
            window.build()?;
            build_tray(&handle)?;
            if let Err(msg) = start_sidecar(&handle, None) {
                show_status(&handle, &msg);
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // 창을 닫으면 끝내지 않고 트레이로 — 예약 수집·마감 알림은 계속 돈다
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("유니버스 앱을 시작하지 못했습니다");

    app.run(|app, event| match event {
        RunEvent::Exit => stop_sidecar(app),
        #[cfg(target_os = "macos")]
        RunEvent::Reopen { .. } => show_main(app),
        _ => {}
    });
}
