Unicode true
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"

!define PRODUCT "拾言 Wordkeep"
!define EXE "wordkeep-app.exe"
!define UNINSTALLER "Uninstall wordkeep-app.exe"
; Use the existing installation and uninstall records for upgrades.
!define GUID "aee74126-52a2-56ce-8eb6-37b93746cd5b"
!define INSTALL_KEY "Software\${GUID}"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${GUID}"

Name "${PRODUCT}"
OutFile "${INSTALLER}"
InstallDir "$LOCALAPPDATA\Programs\wordkeep-app"
InstallDirRegKey HKCU "${INSTALL_KEY}" "InstallLocation"

!define MUI_ICON "icons\icon.ico"
!define MUI_UNICON "icons\icon.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"

!ifdef SIGN_UNINSTALLER
  !uninstfinalize '"$%WORDKEEP_SIGNING_PYTHON%" "$%WORDKEEP_SIGNING_SCRIPT%" "%1"' = 0
!endif

LangString ExitApp ${LANG_SIMPCHINESE} "请先退出拾言，再重试。"
LangString ExitApp ${LANG_ENGLISH} "Close Wordkeep and try again."
LangString UpgradeFailed ${LANG_SIMPCHINESE} "旧版本卸载失败，请退出拾言后重试。"
LangString UpgradeFailed ${LANG_ENGLISH} "Could not remove the previous version. Close Wordkeep and try again."

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Wordkeep requires a 64-bit version of Windows." /SD IDOK
    SetErrorLevel 1
    Quit
  ${EndIf}
  SetRegView 64
FunctionEnd

Section "Wordkeep"
  ReadRegStr $R0 HKCU "${INSTALL_KEY}" "InstallLocation"
  ${If} $R0 != ""
  ${AndIf} ${FileExists} "$R0\${UNINSTALLER}"
    InitPluginsDir
    ClearErrors
    CopyFiles /SILENT "$R0\${UNINSTALLER}" "$PLUGINSDIR\uninstall.exe"
    ${IfNot} ${Errors}
      ExecWait '"$PLUGINSDIR\uninstall.exe" /S /currentuser --updated _?=$R0' $R1
    ${EndIf}
    ${If} ${Errors}
    ${OrIf} $R1 != 0
      MessageBox MB_ICONSTOP "$(UpgradeFailed)" /SD IDOK
      SetErrorLevel 2
      Quit
    ${EndIf}
  ${EndIf}

  ClearErrors
  SetOutPath "$INSTDIR"
  File /r "${APP_DIR}\*"
  WriteUninstaller "$INSTDIR\${UNINSTALLER}"
  IfErrors 0 +3
    SetErrorLevel 3
    Quit
  CreateShortCut "$SMPROGRAMS\${PRODUCT}.lnk" "$INSTDIR\${EXE}"
  CreateShortCut "$DESKTOP\${PRODUCT}.lnk" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "${INSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${INSTALL_KEY}" "ShortcutName" "${PRODUCT}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${PRODUCT} ${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\${UNINSTALLER}"'
  WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\${UNINSTALLER}" /S'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Function un.onInit
  SetRegView 64
FunctionEnd

Section "Uninstall"
  ClearErrors
  Delete "$INSTDIR\${EXE}"
  ${If} ${Errors}
    MessageBox MB_ICONSTOP "$(ExitApp)" /SD IDOK
    SetErrorLevel 2
    Quit
  ${EndIf}
  SetOutPath "$TEMP"
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\licenses"
  Delete "$INSTDIR\${UNINSTALLER}"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${PRODUCT}.lnk"
  Delete "$DESKTOP\${PRODUCT}.lnk"
  DeleteRegKey HKCU "${INSTALL_KEY}"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "--updated" $1
  ${If} ${Errors}
    RMDir /r "$APPDATA\Wordkeep"
  ${EndIf}
SectionEnd
