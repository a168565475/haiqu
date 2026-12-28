# CLAUDE.md —— 获客模块开发规则

本仓库是 haiqu ERP。**项目通用规则以根目录 `AGENTS.md` 为准**（分层、迁移、权限、Session/CSRF、不改技术栈、不改 AGENTS.md 等），本文件只补充获客模块的规则。两者冲突时先停下来问。

## 0. 本机环境：都在主目录改，只看 8080，收尾必须做（所有模块、所有窗口都要遵守）

2026-12-28 用户定的：本机、`master`、正式站三处保持一致；用户只看一个网址，不用记端口、不用换来换去；做完的东西要合并，临时开的东西要删，不越积越多。

- 代码以 `master` 为准，和 GitHub、正式站一致；主目录平时就停在 `master` 上。做完以后 GitHub 上只留 `master`。
- 网址只有一个：`http://127.0.0.1:8080`。新界面在根目录，还没重做的旧页面在 `/old/` 下，和正式站一样。启动：`docker compose -f compose.mac.yml up -d`。
- 默认直接在主目录改，不开分支，不另放代码：几个窗口可以同时改，不用问，也不用互相等，用户在 8080 上马上都能看到。同一个文件不能两个窗口同时改（同一个模块放在同一个窗口），别人没提交的文件不动。
- 给用户看页面只用 8080，不许为此另开容器和端口。确实要临时容器的（比如考试要连外网调模型），不开给用户看的端口，跑完当场删。
- 提交：各自只提交自己改的文件，直接进 `master`。没做完的不提交；大功能要分几次提交的，放在关着的开关后面，免得半成品跟着别人的上线出去。
- 少数情况确实要开分支、另放代码的，做完必须收尾：① 合并到 `master`，不许只留在分支上；② 删掉自己开的分支（本机和 GitHub 都删）；③ 删掉自己开的临时容器、临时数据库、代码副本。
- 暂时做不完要放下的：告诉用户放在哪、还差什么，不许悄悄留着。
- 本机后端连不到外网（本机库是正式站的副本），调模型、发信、发企业微信在本机都不通，这是故意的。
- 旧界面（`src/frontend`）不再开发，但不能删：正式站的 `/old/` 和企业微信岗位卡还在用它。

## 1. 范围（北极星）

获客模块只做四件事，按顺序：
1. 管理获客线索：公司、联系人、证据、退订名单；
2. 用「甲方审定的五封模板 + AI 填空」生成开发信草稿；
3. 人工审核后安全发送（不重发、不发给退订/退信地址、遵守频率和时间窗口）；
4. 处理回复和退信。

不做（除非 `docs/outreach/DECISIONS.md` 有新决策）：询盘、报价、样品、订单、财务、社媒；不接入旧 CRM 的 129 份 Skill；不让 AI 自由撰写整封邮件；不使用 Codex CLI、浏览器插件或个人账号作为生产链路。

## 2. 代码边界

- 只在 `apps/outreach`、`apps/mailer`、`apps/ai_gateway` 内开发。
- **不依赖、不修改** ERP 的 `customers`、`inquiries`、`crm`、`email_accounts` 等模块（甲方不打算使用客户管理和询盘）。只依赖 `organizations`（员工）、`auth`、`access_control`、`audit`、`core`。
- 共用文件只做最小改动并在提交说明里列出：`config/settings.py`、`config/urls.py`、前端路由与菜单、`.env.example`。
- 不引入 Celery；后台任务用 `python manage.py run_outreach_worker --watch`（数据库租约模式；常驻时每种任务各开线程，`register_handler(..., threads=n)`）。
- 所有外部调用经过适配器：`ai_gateway/llm`、`ai_gateway/kb`、`mailer/transport`、`outreach/providers`；测试只用 fake。

## 3. 安全红线

- 非生产环境只能连接 `OUTREACH_DEV_SMTP_HOSTS`（Mailpit 等）；生产必须 `OUTREACH_ENVIRONMENT=production` 且 `OUTREACH_SEND_ENABLED=True` 才能外发。发送器一律从 `mailer.transport.registry.get_mail_sender()` 获取。
- 发送前必须检查退订名单；发送必须幂等。
- 不把密钥、邮箱密码、客户真实数据写进代码、测试、日志或提交记录。
- 不对共享开发库执行全量 `migrate`（共享库里有其他分支的迁移状态）。

## 4. 工作流程

开始：读 `docs/outreach/PROGRESS.md`、当前阶段任务卡、`DECISIONS.md`，复述本次任务编号和要改的文件。
结束：跑获客模块测试 → 更新 PROGRESS.md 与任务卡勾选 → 新的设计选择记入 DECISIONS.md（待确认）→ 以 `[M?-T?] 说明` 提交。
一次只做一个任务编号；任务卡之外的想法记入 PROGRESS.md 待办池。

## 5. 常用命令

```sh
# 启动本机唯一的一套环境（http://127.0.0.1:8080）
docker compose -f compose.mac.yml up -d
# 获客模块测试（独立测试库名，跑完自动删）
docker compose -f compose.mac.yml exec -T -e POSTGRES_TEST_DB=test_haiqu_outreach backend \
  python manage.py test apps.ai_gateway apps.mailer apps.outreach --noinput
```

原来单独的获客开发环境（8010、Mailpit）2026-12-28 已撤掉，见 `docs/outreach/dev-environment.md`。
