; 설치 프로그램에 더하는 동작 — tauri.conf.json 의 bundle.windows.nsis.installerHooks 가 이 파일을 넣는다.
;
; 앱을 지우면 앱이 등록해 둔 예약 실행(작업 스케줄러)도 함께 지운다. 남겨 두면 없어진 실행 파일을 몇 시간마다 계속 부르고
; 그때마다 검은 창이 잠깐 뜬다.
;
; 새 버전을 깔면서 '제거 후 설치'를 고른 때(기본값)에는 지우지 않는다 — 켜 둔 예약이 말없이 꺼지기 때문이다.
; 사용자가 직접 지우면 제거 프로그램이 임시 폴더로 옮겨 가서 돌고($EXEDIR 이 설치 폴더가 아니다),
; 설치 프로그램이 부르면(_?=) 설치 폴더에서 바로 돈다. 이것으로 둘을 가른다.
; 다만 '앱 데이터 삭제'를 고르면 예약도 앱의 자료로 보고 언제나 지운다.
;
; 작업 이름은 F1·F6 의 config.TASK_NAME 과 같아야 한다 (univ_us_local/backend/tests/test_installer.py 가 맞춰 본다).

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
