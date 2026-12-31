; 설치 프로그램에 더하는 동작 — tauri.conf.json 의 bundle.windows.nsis.installerHooks 가 이 파일을 넣는다.
; 여기 적힌 폴더 · 실행 파일 · 작업 이름이 앱과 어긋나면 말없이 아무 일도 안 한다 → univ_us_local/backend/tests/test_installer.py 가 맞춰 본다.

; ── 깔기 전에 앞 버전의 프로그램 폴더(sidecar)를 비운다 (2026-12-27) ──
; 설치 프로그램은 자기가 가진 파일을 덮어쓰기만 하고, 제거 프로그램도 자기가 깐 파일만 지운다. 그래서 새 버전에서 없앤 파일이 남고,
; 앱이 그것을 읽으면 답이 틀린다 — 없앤 졸업요건 규칙 파일이 남아 있으면 그 학번에는 새 규칙 대신 쓰인다.
; 사용자의 자료는 앱 데이터 폴더(kr.univus.desktop)에 있어 여기서 지워지지 않는다.

; 돌고 있는 실행 파일은 지워지지 않는다. 서버 실행 파일부터 지워 보고, 안 지워지면 나머지도 손대지 않고 끝나기를 기다린다(최대 10초)
; — 그래야 중간에 '취소'해도 쓰던 앱이 그대로다. RMDir 에 /REBOOTOK 는 붙이지 않는다(다시 켤 때 새로 깐 파일까지 지운다).
!macro UNIVUS_CLEAR_SIDECAR
  ${For} $R9 1 20
    Delete "$INSTDIR\sidecar\univus-backend.exe"
    ${IfNot} ${FileExists} "$INSTDIR\sidecar\univus-backend.exe"
      RMDir /r "$INSTDIR\sidecar"
    ${EndIf}
    ${IfNot} ${FileExists} "$INSTDIR\sidecar\_internal\*.*"
      ${ExitFor}
    ${EndIf}
    Sleep 500
  ${Next}
!macroend

!macro NSIS_HOOK_PREINSTALL
  ; 설치할 곳은 사용자가 고를 수 있다 — 우리 폴더일 때만 비운다. 앞 버전을 먼저 제거했어도 그때 돌고 있던 서버와 그 라이브러리는
  ; 지워지지 않고 남는다(제거 프로그램은 못 지운 것을 말없이 건너뛴다) → 서버 실행 파일만 있어도 우리 폴더다
  ${If} ${FileExists} "$INSTDIR\sidecar\_internal\univus\*.*"
  ${OrIf} ${FileExists} "$INSTDIR\sidecar\univus-backend.exe"
    ; 앱을 먼저 끝낸다(켜져 있으면 묻는다). 서버는 앱이 끝나면 몇 초 안에 스스로 끝난다.
    ; CheckIfAppIsRunning 은 Tauri 의 설치 틀에 든 매크로다 — 틀은 이 훅 다음에야 부른다
    !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
    !insertmacro UNIVUS_CLEAR_SIDECAR
    ; 그래도 남아 있으면 앞 버전(0.3.2 까지)이 등록한 예약 수집이 앱 없이 도는 것 — 같은 방법으로 묻고 끝낸다.
    ; 지금 방식의 예약 수집은 앱 실행 파일이 띄우므로 위에서 앱과 함께 끝난다(main.rs run_module_if_asked — 앱 실행 파일이 끝나면 수집기도 끝난다)
    ${If} ${FileExists} "$INSTDIR\sidecar\univus-backend.exe"
      !insertmacro CheckIfAppIsRunning "$INSTDIR\sidecar\univus-backend.exe" "${PRODUCTNAME}"
      !insertmacro UNIVUS_CLEAR_SIDECAR
    ${EndIf}
  ${EndIf}
!macroend

; ── 새 버전을 깔아도 '로그인할 때 실행'은 그대로 (2026-12-31) ──
; 새 버전을 깔 때 설치 창의 기본값은 '설치하기 전에 제거하기'이고, 제거 프로그램(Tauri 의 틀)은 시작 프로그램 등록까지 지운다.
; 트레이에서 켜 둔 것이 말없이 꺼져, 다음에 PC 를 켠 날부터 알림과 자동 수집이 오지 않는다. 이미 깔린 앞 버전의 제거 프로그램은 고칠 수
; 없으므로, 설치 창이 뜰 때 적어 두었다가 다 깐 뒤 없어졌으면 되돌린다. 설치할 곳을 바꿨으면 옛 자리를 가리키므로 되돌리지 않는다.
; 등록 이름은 제품 이름이다(tauri-plugin-autostart). 이 파일은 PRODUCTNAME 이 정해지기 전에 들어가므로 함수 안에는 그대로 적는다.
Var UnivusAutostart
!define UNIVUS_RUN_KEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define MUI_CUSTOMFUNCTION_GUIINIT UnivusRememberAutostart
Function UnivusRememberAutostart
  ReadRegStr $UnivusAutostart HKCU "${UNIVUS_RUN_KEY}" "UnivUs"
FunctionEnd

!macro NSIS_HOOK_POSTINSTALL
  StrLen $0 "$INSTDIR\${MAINBINARYNAME}.exe"
  StrCpy $0 $UnivusAutostart $0                      ; 적어 둔 것의 앞부분 = 앱 실행 파일 (뒤에 '창 없이' 인자가 붙는다)
  ReadRegStr $1 HKCU "${UNIVUS_RUN_KEY}" "UnivUs"
  ${If} $1 == ""
  ${AndIf} $0 == "$INSTDIR\${MAINBINARYNAME}.exe"
    WriteRegStr HKCU "${UNIVUS_RUN_KEY}" "UnivUs" $UnivusAutostart
  ${EndIf}
!macroend

; ── 앱을 지우면 예약 실행도 지운다 ──
; 앱을 지우면 앱이 등록해 둔 예약 실행(작업 스케줄러)도 함께 지운다. 남겨 두면 없어진 실행 파일을 몇 시간마다 계속 부른다
; (0.3.2 까지 등록한 것은 PowerShell 을 거쳐서, 그때마다 검은 창도 잠깐 뜬다).
;
; 새 버전을 깔면서 '제거 후 설치'를 고른 때(기본값)에는 지우지 않는다 — 켜 둔 예약이 말없이 꺼지기 때문이다.
; 사용자가 직접 지우면 제거 프로그램이 임시 폴더로 옮겨 가서 돌고($EXEDIR 이 설치 폴더가 아니다),
; 설치 프로그램이 부르면(_?=) 설치 폴더에서 바로 돈다. 이것으로 둘을 가른다.
; 다만 '앱 데이터 삭제'를 고르면 예약도 앱의 자료로 보고 언제나 지운다.
;
; 작업 이름은 F1·F6 의 config.TASK_NAME 과 같아야 한다.

!macro NSIS_HOOK_POSTUNINSTALL
  ${If} $UpdateMode <> 1
    ${If} $EXEDIR != $INSTDIR
    ${OrIf} $DeleteAppDataCheckboxState = 1
      nsExec::Exec '"$SYSDIR\schtasks.exe" /Delete /F /TN "UnivUs-F6-Eclass-Sync"'
      Pop $0
      nsExec::Exec '"$SYSDIR\schtasks.exe" /Delete /F /TN "UnivUs-F1-Academic-Sync"'
      Pop $0
    ${EndIf}
  ${EndIf}
!macroend
