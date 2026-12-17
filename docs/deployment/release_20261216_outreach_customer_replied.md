# 获客 #16 至 #19 与企业微信「客户回信」发布

## 员工会收到什么

收到已关联联系人的真人回信后，系统在收信事务提交时登记一条通知。标题显示客户公司，正文包括联系人、邮箱、主题、收到时间。有 AI 判断结果时，再显示意向和中文摘要。超长字段在卡片内省略，邮件原文保留在 ERP。

接收范围固定为回信的负责业务员。登记、投递和点开时均需在职、账号有效、持有 `outreach.view_inboundlink` 且仍是该封回信的负责人。超级管理员和有 `outreach.review_all_sequences` 权限的获客主管不接收。不配置接收角色，不自动授权。企业微信还要求有效的员工绑定和应用配置。

`apps.wecom` 在启动时订阅 `apps.outreach.signals.customer_replied`。收信线程调用 `register_business_event` 写入 `OUTREACH_CUSTOMER_REPLIED`，对象为 `outreach.InboundLink`。同一 `outreach-reply:<link_id>` 在事务锁内只登记一次，重复判断保留第一份快照。企微发送由 `process_notification_deliveries` 处理。卡片沿用 ERP 的通知详情链接，核验本人权限后进入 `/outreach/inbound`。不补发历史回信。

## 发布顺序

1. 按 #16、#17、#18、#19 的顺序合并并保留合并提交。核对 `git merge-base --is-ancestor 2568db36 HEAD`、远端 master、在线镜像标签和上一版清单。若线上有额外业务改动，先核对合并。发布只使用经过验证的主线文件。
2. 从当前 backend 镜像覆盖本次 mailer、outreach 和 wecom 的运行文件，包含迁移、信号接收器和管理命令。前端执行 `npm run build`，从当前 web 镜像覆盖桌面资源和入口，保留移动端、企微仓库页和已打开页面使用的旧静态资源。沿用交接文档里的 `dc.sh`、`OUTREACH_OVERRIDE` 和现有覆盖文件顺序，最后一层只改镜像标签。保留服务环境、密钥、代理、知识库只读挂载和资源限制。
3. 确认没有执行中的发信、生成、搜索、核验和通知投递。对目标 PostgreSQL 做独立的自定义格式备份，核对可读取和校验值。用新镜像先只读检查迁移计划。只允许新增 outreach 0021、0022，ai_gateway 和 mailer 应分别已到 0007、0010。执行以下命令，不迁移 wecom 或其他应用。

   ```sh
   python manage.py migrate ai_gateway --noinput
   python manage.py migrate mailer --noinput
   python manage.py migrate outreach --noinput
   python manage.py showmigrations ai_gateway mailer outreach
   ```

4. 在新镜像预览单个事件。仅当计划包含这一条规则、范围是 `INBOUND_OWNER`、角色为空且启用时，使用预览输出的数据库名和摘要，经有通知管理权限的账号应用。保留其他规则及人工配置。遇到摘要不符需重新核对。

   ```sh
   python manage.py configure_production_notification_rules --event-code OUTREACH_CUSTOMER_REPLIED
   python manage.py configure_production_notification_rules --event-code OUTREACH_CUSTOMER_REPLIED \
     --apply --database-name "$DB_NAME" --expected-digest "$PLAN_DIGEST" --actor-username "$ACTOR"
   ```

5. 同一发布窗口更新通知进程、后端、网页和收信进程。启动收信前确保新通知进程已加载事件定义。用原发布命令链执行 `up -d --no-deps --no-build --pull never`，只指定 `notification-worker backend web outreach-worker`。检查获客进程首行 `STARTED 13 threads:` 和 `docker stats --no-stream haiqu-erp-server-outreach-worker-1`。
6. 仅正式站执行 `python manage.py load_client_templates`。仅输出「已存在」时再执行 `python manage.py load_client_templates --refresh`。遇到「已经审定，不能覆盖」立即停止并报告。保持草稿，不审定、不激活，不导入样例。
7. 按 [获客交接说明](../outreach/codex-handoff-20261212.md) 第 3 节第 5 项检查三个容器的发信开关、健康页、全零 UUID 退订页、客户列表、开发信审核。预检用同配置同镜像的 `run --rm --no-deps -T backend python manage.py outreach_preflight`，避免占用在线后端内存。只读核对收到的邮件、通知规则和投递日志，不点击搜索、生成、试发或企微测试。

## 验证和回退

隔离测试使用独立 PostgreSQL 和模拟企微网关。重点运行 `python manage.py test apps.wecom.tests.test_outreach_notifications`，覆盖真实收信关联、事务回滚、并发重复、当前归属和权限检查、单项规则启用、队列消费。前端测试覆盖通知路由、分组和角色控件。不得以真实客户回信或真实员工试发做验收。

需要回退时，先停止新事件的入队和投递，核对待处理队列及旧代码对新字段的兼容性。旧代码写入有新增非空字段的表可能失败，不直接切回旧写入进程。保留备份与审计记录，优先用兼容当前结构的修复镜像。不反向迁移，不恢复覆盖生产库。
