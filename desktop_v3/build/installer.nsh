; 제거할 때 사용자 폴더(작업·설정·AI 키)도 지울지 묻는다 (사용자 결정 2026-12-19).
;   - 기본은 '남김'. 조용한 제거(/S)와 업데이트로 다시 설치될 때는 묻지 않고 남긴다.
;   - 지우는 것: %APPDATA%\ohdo 폴더, Windows 자격 증명 관리자에 넣어 둔 비밀값(ohdo.ai).
; 시험: devloop\scenarios\ux\uninstall_check.ps1 (다른 이름의 폴더로 같은 매크로를 돌린다)
!ifndef OHDO_DATA_DIR
  !define OHDO_DATA_DIR "ohdo"
!endif
!ifndef OHDO_VAULT
  !define OHDO_VAULT "ohdo.ai"
!endif

!macro ohdoDeleteData
  SetShellVarContext current
  RMDir /r "$APPDATA\${OHDO_DATA_DIR}"
  ; 자격 증명 이름은 'ohdo.ai' 또는 '<이름>@ohdo.ai' — 목록의 '=' 뒤가 이름이다(Windows 언어와 무관)
  nsExec::Exec `cmd /c for /f "tokens=1* delims==" %G in ('cmdkey /list ^| findstr /i /c:"@${OHDO_VAULT}" /c:"target=${OHDO_VAULT}"') do cmdkey /delete:%H`
  Pop $R8
!macroend

!macro ohdoAskDeleteData
  ${if} $LANGUAGE == 1042
    StrCpy $R9 "저장된 작업과 설정(AI 키 포함)도 지울까요?$\r$\n$\r$\n'아니요'를 누르면 남겨 두며, 다시 설치하면 그대로 쓸 수 있습니다."
  ${else}
    StrCpy $R9 "Also delete your saved tasks and settings (including AI keys)?$\r$\n$\r$\nChoose No to keep them. They will be there if you install ohdo again."
  ${endif}
  ${if} ${Cmd} `MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "$R9" /SD IDNO IDYES`
    !insertmacro ohdoDeleteData
  ${endif}
!macroend

!macro customUnInstall
  ${ifNot} ${isUpdated}
    !insertmacro ohdoAskDeleteData
    ${if} $installMode == "all"
      SetShellVarContext all
    ${endif}
  ${endif}
!macroend
