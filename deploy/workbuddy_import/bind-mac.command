#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    echo '请安装 Python 3.9 或更高版本，再打开本文件。'
    exit 1
fi
python3 -B scripts/erp.py bind
result=$?
printf '\n按回车键关闭。'
read -r close_window
exit "$result"
