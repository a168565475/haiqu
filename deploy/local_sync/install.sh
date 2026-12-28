#!/bin/sh
# 装一次就行：告诉 macOS “看到同步的条子才跑一次小帮手”。平时不运行。
# 卸载：sh deploy/local_sync/install.sh --uninstall
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd -P)
label=com.haiqu.erp.local-sync
plist="$HOME/Library/LaunchAgents/$label.plist"
domain="gui/$(id -u)"

launchctl bootout "$domain/$label" 2>/dev/null || true
if [ "${1:-}" = "--uninstall" ]; then
  rm -f "$plist"
  echo "已卸载。"
  exit 0
fi

case "$repo" in
  */.claude/worktrees/*) echo "请在 ERP 主目录里运行，不要在临时代码里装。" >&2; exit 1 ;;
esac
mkdir -p "$repo/data/local_sync/requests" "$HOME/Library/LaunchAgents"
rm -f "$plist"
plutil -create xml1 "$plist"
plutil -insert Label -string "$label" "$plist"
plutil -insert ProgramArguments -json '[]' "$plist"
plutil -insert ProgramArguments.0 -string /usr/bin/python3 "$plist"
plutil -insert ProgramArguments.1 -string "$repo/deploy/local_sync/helper.py" "$plist"
plutil -insert QueueDirectories -json '[]' "$plist"
plutil -insert QueueDirectories.0 -string "$repo/data/local_sync/requests" "$plist"
plutil -lint -s "$plist"
launchctl bootstrap "$domain" "$plist"
echo "装好了。以后在本机“生产任务单”页点“同步正式站数据”就行，不用再管它。"
