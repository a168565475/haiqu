# 获客模块上线清单（给负责部署的一方）

按顺序做，一步做完再做下一步。每一步的详细说明见 [deploy-notes.md](deploy-notes.md)。
服务器部署方式沿用 [deploy/server/README.md](../../deploy/server/README.md)：本地构建镜像、服务器 `docker load`、`up -d --no-build`。

分两个阶段：**第一阶段上线但不发信**（搜索、核验、写信、审核、业务助手都能用，一封信都不会发出去）；**第二阶段试发**，日期由甲方确认。

## 上线前要先解决的（甲方 / 部署方）

| 事项 | 为什么 | 怎么确认 |
|---|---|---|
| 服务器能访问 OpenAI（`api.openai.com`），走获客代理 | 搜索、核验、写信、AI 检查、业务助手、每周简报都靠它；大陆服务器通常访问不了 | 上线后 `python manage.py check_llm_connection` |
| 服务器能访问 `api.hunter.io`、`api.snov.io`，走获客代理 | 查联系人 | 页面「全球猎手 → 渠道」点「测试」 |
| 获客代理只给 OpenAI、Hunter、Snov | 畅邮、XFindly、读客户官网、上线自检在代码里固定直连，不读 `HTTP(S)_PROXY`；畅邮白名单要看到服务器自己的 IP | `apps/outreach/net.py` |
| 服务器能直连公网网页 | 官网核验要读客户官网（直连，不走代理） | 页面里对一家公司「重新核验」 |
| 公司知识库（Obsidian 目录）放一份到服务器 | 写信、AI 检查、回信草稿要读 | 见第 3 步 |
| 退订链接公网能打开 | 收件人点退订 | 外层 Nginx 放行 `/api/v1/outreach/unsubscribe/`（内层已代理整个 `/api`） |

## 第一阶段：上线，不发信

1. **合并代码**：`feature/outreach` 合并进 `master`，照常构建、加载镜像。
2. **备份**：照 ERP 惯例保留数据库备份和旧镜像。
3. **知识库**：把 Obsidian 知识库目录复制到服务器，例如 `/srv/haiqu-erp/kb`，只读给容器。以后知识库改了，重新复制一份覆盖即可（不需要重启）。
4. **环境变量**：在 `/etc/haiqu-erp/server.env` 加：
   ```
   OUTREACH_ENVIRONMENT=production
   OUTREACH_SEND_ENABLED=False
   OUTREACH_MAIL_TRANSPORT=smtp
   OUTREACH_PUBLIC_BASE_URL=https://erp.cnhitree.com
   OUTREACH_MAILBOX_FERNET_KEYS=<新生成，见下>
   OUTREACH_KB_PROVIDER=obsidian
   OUTREACH_KB_DIR=/kb
   OUTREACH_PAGE_FETCHER=web
   OUTREACH_LLM_PROVIDER=openai
   ```
   - 生成密钥：`docker compose ... run --rm backend python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`。**生成后不要改、不要丢**：页面上存的 API Key 和邮箱授权码都用它加密，丢了就全部解不开。
   - 不要设置 `OUTREACH_DEV_*`、`OUTREACH_TEST_RECIPIENTS`、`OUTREACH_KB_INCLUDE_DRAFTS`（只给开发机用）。
5. **compose**：`deploy/server/compose.yml` 里
   - `backend` 的 `volumes` 加知识库：
     ```yaml
       - type: bind
         source: /srv/haiqu-erp/kb
         target: /kb
         read_only: true
     ```
   - 加一个常驻 worker（镜像、环境、挂载和 backend 一样，只是命令不同，不对外开端口）：
     ```yaml
     outreach-worker:
       image: haiqu-erp-server-backend:${RELEASE_TAG:?RELEASE_TAG is required}
       restart: unless-stopped
       init: true
       command: ["python", "manage.py", "run_outreach_worker", "--watch", "--interval", "5"]
       env_file:
         - ${ERP_ENV_FILE:-/etc/haiqu-erp/server.env}
       environment:
         DJANGO_SETTINGS_MODULE: config.settings_server
         POSTGRES_HOST: postgres
         POSTGRES_PORT: "5432"
         REDIS_URL: redis://redis:6379/0
         CLAMAV_HOST: clamav
         CLAMAV_PORT: "3310"
       volumes:
         - type: bind
           source: /srv/haiqu-erp/media
           target: /app/media
           bind:
             create_host_path: false
         - type: bind
           source: /srv/haiqu-erp/kb
           target: /kb
           read_only: true
       depends_on:
         backend:
           condition: service_healthy
       mem_limit: 600m
       cpus: 1.0
       networks: [erp]
       logging: *logging
     ```
6. **迁移**（只跑获客模块）：
   ```
   docker compose ... run --rm backend python manage.py migrate ai_gateway --noinput
   docker compose ... run --rm backend python manage.py migrate mailer --noinput
   docker compose ... run --rm backend python manage.py migrate outreach --noinput
   ```
7. **启动**：`docker compose ... up -d --no-build`，`ps` 看 `outreach-worker` 在跑。以后每次更新代码都要连 worker 一起换新镜像。
8. **检查**：`docker compose ... run --rm backend python manage.py check`，再 `python manage.py check_llm_connection`。
9. **权限**（ERP 角色里勾）：
   | 角色 | 权限 |
   |---|---|
   | 业务员 | `outreach.view_leadcompany` / `add_leadcompany` / `change_leadcompany`；`outreach.view_sequence` / `add_sequence` / `change_sequence`；`outreach.view_inboundlink` / `change_inboundlink`；`outreach.view_assistantthread` / `add_assistantthread`；`outreach.view_searchsettings` / `add_searchrun`；`mailer.view_sendsettings` / `change_mailbox`（要自己加邮箱再给 `add_mailbox`）；`mailer.view_suppression` |
   | 主管 | 业务员的全部 + `outreach.review_all_sequences`（看、审核所有人的开发信，重新生成每周简报）+ `mailer.add_suppression` / `mailer.change_outboundmessage` |
   | 模板审定人（甲方指定） | `outreach.view_templateset` / `add_templateset` / `change_templateset` / `approve_templateset` |
   | 管理员 / 开发负责人 | 以上全部 + `ai_gateway.view_aisettings` / `change_aisettings`、`outreach.change_searchsettings`、`mailer.change_sendsettings` |
10. **搬开发机上已配好的设置**（不用在页面重填）：AI 模型设置和全部 OpenAI Key、全球猎手渠道（含 Hunter / Snov 密钥）和搜索设置、发信设置、发件邮箱（含授权码）。
    - 开发机上已导出两个文件：`outreach-config.json`（设置，密钥已用一次性搬家密钥加密）和 `outreach-transfer.key`（搬家密钥）。**两个文件分开传**到服务器，权限 600，放在 backend 容器能读到的位置（例如临时挂进去或 `docker compose cp`）。
    - 预览：`python manage.py import_outreach_config --input <设置文件> --key-file <搬家密钥>`，逐项列出要覆盖 / 新建什么，不显示任何密钥。
    - 邮箱负责人按员工编号对，对不上的加 `--map 邮箱=员工编号`。
    - 确认后加 `--apply` 写入。密钥会用服务器自己的 `OUTREACH_MAILBOX_FERNET_KEYS` 重新加密，所以第 4 步要先做。
    - 导入的邮箱发信、收信先关着；服务器上已有的邮箱不动。**导入后立刻删掉两个文件**（服务器上和传输途中的副本）。
    - 导入后在「系统配置 → AI 模型」点一次测试。
11. **旧 CRM 禁止发送名单**：在旧 CRM 服务器取最新数据库，`python manage.py import_legacy_blocklist --source <旧库> --dry-run` 看数字，没问题去掉 `--dry-run` 导入。
12. **旧 CRM 发件邮箱**：在旧 CRM 服务器上，`python manage.py import_legacy_mailboxes --source <旧库> --key-file <密钥文件> --check-login` 出对照表；对不上员工的加 `--map 邮箱=员工编号`；确认后加 `--apply`。导进来的邮箱发信、收信都关着。
13. **上线检查**：`python manage.py outreach_preflight`（只读、不发信）。这时「发信开关」「DNS」显示不通过是正常的，第二阶段再处理。

做到这里，业务员就可以：全球猎手找客户、核验分级、查联系人、生成开发信、审核、用业务助手、看今日工作台。**通过审核的信会排进队列，但外发开关关着，worker 会把它们标为「已拦截」，不会发出去。**

## 第二阶段：试发（甲方确认日期后）

14. **模板审定**：审定人在「获客 → 开发信模板」看过五封信、审定并启用（待甲方答复的两处：折叠桌是否自产、"除金工外每道工序全检"能否对外）。
15. **发信域名 DNS**：在域名后台加 SPF、DKIM、DMARC；`python manage.py outreach_preflight --dkim-selector <选择器>` 通过。
16. **打开邮箱**：每个要用的邮箱在「发信设置」里打开发信和收信，第一周每天上限 20。**旧 CRM 停掉这个邮箱自动发信的当天再开**，避免两边同时发。试运行开始当天再导一次禁止发送名单（第 11 步）。
17. **打开外发**：`OUTREACH_SEND_ENABLED=True`，重启 backend 和 outreach-worker。
18. **试运行中**：每天开工前跑一次 `outreach_preflight`；看「发信设置」最近 14 天统计。退信率高或收到投诉，邮箱会自动暂停，排队的信保留，查明原因后点「恢复」。
19. **回退**：`OUTREACH_SEND_ENABLED=False`，重启 backend 和 outreach-worker。排队的信会被拦截，不会发出。

## 畅邮云投（甲方已买）

开发信可以走畅邮发，回信（业务员 / AI 回客户）仍走邮箱本身的 SMTP。客户回信回到业务员邮箱，照常用 IMAP 收。

20. **上线代码**：mailer 迁移 `0009_changyou`；重启 backend、outreach-worker，前端重新构建。
21. **白名单 IP**：在畅邮后台把**服务器出网 IP**加进白名单（在宿主机上 `curl -s https://ifconfig.me` 查）。ERP 调畅邮是直连，不走获客代理，所以填宿主机的 IP，不填代理出口的 IP。不加或填错，「测试连接」会报 `42001：Sorry, IP black listing.`
22. **填密钥**：管理员在「获客 → 发信设置 → 畅邮云投」填 Token ID、Token Key，保存后点「测试连接」，能看到余额就通了。**Key 只存加密后的值，页面只显示后 4 位。**建议上线前在畅邮后台重置一次 Key。
23. **回调地址**：同一块里有 5 个回调地址，逐个复制到畅邮后台对应的格子，点「测试」（必须先完成第 20 步，否则测试不会返回 200）。
24. **切换邮箱**：在「发信设置」的邮箱表里，把要走畅邮的邮箱「发信方式」改成「畅邮云投」。只有管理员能改。
25. **外发开关**：和第 17 步是同一个开关，`OUTREACH_SEND_ENABLED=True` 才会真的发出。

发出后，「发送记录」里有「畅邮回执」一列：已送达、退信原因、对方退订等。地址不存在、退订、投诉会自动进禁止发送名单。

## XFindly 找关键人

26. **上线代码**：outreach 迁移 `0019_xfindly_accounts`（新建「XFindly 找关键人」渠道，默认关着；原来的「XFindly」导入渠道不动）；重启 backend、outreach-worker，前端重新构建。服务器要能访问 `https://api.51wheatsearch.com`。
27. **连接账号**：管理员在「全球猎手 → 渠道 → XFindly 找关键人 → 设置」点「连接 XFindly 账号」，在 XFindly 页面登录并同意，跳回 ERP 后列表里出现这个账号和今天剩余额度，渠道自动启用。ERP 第一次连接时会在 XFindly 自动登记自己，回调地址是 `OUTREACH_PUBLIC_BASE_URL` + `/api/v1/outreach/xfindly/callback/`。**令牌只存加密后的值，页面和接口都不显示。**
28. **多个账号**：每个账号单独点一次「连接」（连之前先在浏览器里退出 XFindly 上一个账号）。「给谁用」选了业务员的账号他优先用，「公用」的大家用；额度用完或要重新授权的自动跳过。
29. **用法**：客户详情 →「查联系人」→ 选「XFindly 找关键人」。一家公司扣 1 家额度，带回联系人（含电话）、展会记录、海关进口摘要；展会和海关写进客户资料，开发信会用到。30 天内再看不重复扣。
30. **断开**：在同一个列表点「断开」，会在 XFindly 那边作废令牌；查过的结果保留。
31. **核验后自动查**：outreach 迁移 `0020_xfindly_auto`。在「XFindly 找关键人 → 设置 → 核验后自动查（A、B 级）」给每个业务员填每天最多几家（默认 0 = 不自动查）。之后核验出 A、B 级、有负责人、有官网的公司，按负责人当天的数量自动查一次 XFindly，查到的人（有邮箱的、只有电话的）直接加进联系人；数量用完、额度用完或账号要重连时先排着，能查了再查。设数量之前核验过的公司不会补查，要查就重新核验。
32. **开发信每家一组**：批量生成开发信时每家公司只挑一个人（决策人优先、邮箱验证过的优先、info@ 这类通用邮箱排后）；同一家的其他人要发，在客户详情里单独点「生成开发信」。

## 费用参考（OpenAI，按本机实测）

| 动作 | 大约花费 |
|---|---|
| 全球猎手搜索一次 | $0.10–0.50 |
| 官网核验一家 | 几美分 |
| 生成一组开发信（含 AI 检查） | 约 $0.05 |
| 回信草稿 | 约 $0.015 |
| AI 找关键人 | 约 $0.16 |
| 每周简报 | 约 $0.01 |
| 业务助手联网背调 | 约 $0.25 |

每天、每月上限在「系统配置 → AI 模型」和「全球猎手 → 渠道」里设。
