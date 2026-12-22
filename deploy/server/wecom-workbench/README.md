# 企业微信原生数字卡片

服务器在每小时整点、半点启动 haiqu-wecom-workbench.service，用当前运行的 ERP 后端读取成员的岗位和待办。只有数字、指标名称和不带单据号的明细入口发往企微。应用可见范围内无可用指标的账号显示普通 ERP 入口。

运维文件位于 /opt/haiqu-erp/wecom-workbench。service 和 timer 从该目录链接到 systemd。只读预演命令如下。

```sh
docker exec -i haiqu-erp-server-backend-1 python - < /opt/haiqu-erp/wecom-workbench/sync.py
```

运行 `systemctl start haiqu-wecom-workbench.service` 会实际同步；通过 `journalctl -u haiqu-wecom-workbench.service` 查看最近结果，通过 `systemctl list-timers haiqu-wecom-workbench.timer` 核对下次运行时间。
