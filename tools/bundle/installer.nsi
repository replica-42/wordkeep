Unicode true
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show

!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "x64.nsh"

!define PRODUCT "拾言 Wordkeep"
!define EXE "wordkeep-app.exe"
!define UNINSTALLER "Uninstall wordkeep-app.exe"
!define PROFILE_DIR "$APPDATA\Wordkeep"
; 升级沿用已有的安装目录和卸载记录。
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
UninstPage custom un.Confirm un.ReadChoice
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
LangString UninstallTitle ${LANG_SIMPCHINESE} "卸载 ${PRODUCT}"
LangString UninstallTitle ${LANG_ENGLISH} "Uninstall ${PRODUCT}"
LangString KeepData ${LANG_SIMPCHINESE} "默认保留个人数据，重新安装后可继续使用原有词表和设置。"
LangString KeepData ${LANG_ENGLISH} "Your word lists and settings are kept by default for future installations."
LangString InstallFolder ${LANG_SIMPCHINESE} "将从以下位置卸载拾言"
LangString InstallFolder ${LANG_ENGLISH} "Wordkeep will be uninstalled from this folder"
LangString DeleteData ${LANG_SIMPCHINESE} "同时删除个人数据"
LangString DeleteData ${LANG_ENGLISH} "Also delete my personal data"
LangString DeleteDetails ${LANG_SIMPCHINESE} "勾选后将永久删除以下文件夹中的所有内容，包括个人词典、停用词、应用设置、缓存和日志。"
LangString DeleteDetails ${LANG_ENGLISH} "This permanently deletes everything in the folder below, including your personal dictionary, stopwords, settings, cache and logs."
LangString DeleteFailed ${LANG_SIMPCHINESE} "拾言已卸载，部分个人数据仍保留在 ${PROFILE_DIR}。"
LangString DeleteFailed ${LANG_ENGLISH} "Wordkeep was uninstalled. Some personal data remains in ${PROFILE_DIR}."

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

Var DeleteCheckbox
Var DeleteProfile

Function un.onInit
  SetRegView 64
  ; 升级和静默卸载跳过确认页，只有用户主动勾选才清理个人数据。
  StrCpy $DeleteProfile ${BST_UNCHECKED}
FunctionEnd

Function un.Confirm
  !insertmacro MUI_HEADER_TEXT "$(UninstallTitle)" "$(KeepData)"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    SetErrorLevel 1
    Quit
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 12u "$(InstallFolder)"
  Pop $0
  ${NSD_CreateText} 0 14u 100% 14u "$INSTDIR"
  Pop $0
  ${NSD_Edit_SetReadOnly} $0 1
  ${NSD_CreateCheckbox} 0 48u 100% 14u "$(DeleteData)"
  Pop $DeleteCheckbox
  ${NSD_SetState} $DeleteCheckbox $DeleteProfile
  ${NSD_CreateLabel} 12u 66u 94% 32u "$(DeleteDetails)"
  Pop $0
  ${NSD_CreateText} 12u 100u 94% 14u "${PROFILE_DIR}"
  Pop $0
  ${NSD_Edit_SetReadOnly} $0 1
  nsDialogs::Show
FunctionEnd

Function un.ReadChoice
  ${NSD_GetState} $DeleteCheckbox $DeleteProfile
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
  ${If} $DeleteProfile == ${BST_CHECKED}
    RMDir /r "${PROFILE_DIR}"
    ${If} ${FileExists} "${PROFILE_DIR}\."
      MessageBox MB_ICONEXCLAMATION "$(DeleteFailed)"
      SetErrorLevel 3
    ${EndIf}
  ${EndIf}
SectionEnd
