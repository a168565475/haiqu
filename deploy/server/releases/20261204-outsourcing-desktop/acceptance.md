# 正式站桌面外发更新

业务范围为多色车缝外发、三种建单入口的候选筛选、材料发出时的逐色填写状态。手机和企微工作台沿用正式站已发布资源。用户授权仅更新桌面多色外发必需的正式库结构，验收只试填。

## 临时资源登记

- 本机 /private/tmp/hq-outsourcing-desktop-20261204-2030 用于冻结源码、隔离测试、发布脚本和桌面构建。核对归属后在 Git 发布和验收结束时清理。
- 正式站 /opt/haiqu-erp/incoming/20261204-outsourcing-desktop 用于收包，完成后按确切路径清理。/opt/haiqu-erp/releases/20261204-outsourcing-desktop 和同名 deployment-logs 为正式版本与验收留档。
- 本机隔离测试如需额外容器或库，在创建前将其具体名称补充到本记录。
- 本机 Postgres / test_hq_outsourcing_release_20261204_2030 由 Django 创建、销毁和复查，供冻结后端测试；一次性本机容器为 hq-outsourcing-release-qa-20261204-2030；本机 backend/{base,overlay,candidate,qa} 位于上述专用临时目录中。

## 发布和核对

- 桌面静态文件构建继承正式版本 `20261204-demand-sources-bom-cancel`，源码绑定 `050395cef4fa4ffe48b6f5e28a8d7945d4d35e64`。未加本次改动时，679 份桌面文件哈希与线上基线相符。
- 冻结桌面源码检查了建单、合单收发、列表和相关接口，12 个 Vitest 文件共 453 项通过，类型检查和桌面生产构建通过。
- 新增一条外发兼容迁移，增加多色合单关联、合单收发记录和可空的明细预计回货日。已存在的外发单可继续按原单办理。正式迁移明确排除生产任务 AI 导入、权限分配和手机菜单更新。
- 迁移计划、镜像、静态资产清单、上线后只读业务验收与 Git 发布凭证以服务器 `/opt/haiqu-erp/deployment-logs/20261204-outsourcing-desktop/` 留档为准。
