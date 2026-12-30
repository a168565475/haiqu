; assistedInstaller 的静默更新不会进入安装模式页。始终按当前用户，
; 复用 setInstallModePerUser 从 HKCU 的 InstallLocation 还原上次选的目录。
!macro customInit
  StrCpy $hasPerMachineInstallation "0"
  !insertmacro setInstallModePerUser
!macroend

; multiUserUi.nsh 读取此标记后直接跳过安装对象选择页。
!macro customInstallMode
  StrCpy $isForceCurrentInstall "1"
!macroend

; 原地升级也会调用旧版卸载程序，必须保留开机项和任务管理器的禁用状态。
!macro customUnInstall
  ${ifNot} ${isUpdated}
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APP_ID}"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" "${APP_ID}"
  ${endif}
!macroend
