# 获客模块部署说明（给负责部署的一方）

每个阶段合并进发布分支后，随 ERP 正常发布，并额外执行下面的步骤。

## M0（当前）

M0 没有数据表、没有页面、没有后台任务需要常驻，**随发布上线不需要任何额外操作**，也不会改变现有功能。

需要在服务器环境变量文件中显式写入（缺省值也安全，但建议写明）：

```
OUTREACH_ENVIRONMENT=production
OUTREACH_SEND_ENABLED=False
```

上线后执行 `python manage.py check`，预期会看到 `outreach.W002`（生产仍在使用假实现）——这是提醒，不影响运行，等 M2/M3 配置真实服务后消失。

## M2：发信通道与发送队列

1. 迁移（只针对获客模块）：`python manage.py migrate mailer`（新增发信设置表；发件记录加回复地址、收件人国家、退订令牌）。
2. 环境变量：
   ```
   OUTREACH_MAIL_TRANSPORT=smtp
   OUTREACH_PUBLIC_BASE_URL=https://<ERP 正式域名>    # 退订链接的前缀，收件人必须能打开
   OUTREACH_SEND_ENABLED=False                      # 仍保持关闭，试运行日期由开发负责人确认后再打开
   ```
3. 常驻 worker：在服务器 compose 中增加一个服务，镜像与 backend 相同，命令 `python manage.py run_outreach_worker --watch --interval 5`。外发开关关闭时它只会把信标记为「已拦截（SEND_DISABLED）」，不会发出去。
4. 反向代理：`/api/v1/outreach/unsubscribe/` 必须能从公网匿名访问（收件人点退订）；其他接口照旧需要登录。
5. 权限：新增 `mailer.view_sendsettings` / `change_sendsettings`（发信设置）、`mailer.change_outboundmessage`（取消排队中的信）、`mailer.add_mailbox`（新增发件邮箱）、`mailer.change_mailbox`（改邮箱设置和授权码、启停发件地址），按需分配给角色。
6. 上线后 `python manage.py check`：`OUTREACH_PUBLIC_BASE_URL` 不是 https 正式域名时会出现 `outreach.W003`。

## M3：开发信生成

- 迁移：`python manage.py migrate ai_gateway`（模型设置、多个 Key、调用记录；0003 会把旧的单个 Key 搬进 Key 表）；`python manage.py migrate outreach`（模板加「示例」标记和审定权限）。
- 权限：`outreach.view_templateset` / `add_templateset` / `change_templateset`（看、建、改模板），`outreach.approve_templateset`（审定、启用、停用，只给客户指定的审定人）。
- 正式环境不要导入示例模板；客户审定的原文在页面「获客 → 开发信模板」录入并审定、启用。
- 环境变量：`OUTREACH_MAILBOX_FERNET_KEYS`（必填，用来加密页面上保存的 API Key 和邮箱密码；生成后不要改，轮换时把新密钥放在最前面、旧的保留在后面）。
- Key（可多个）、型号、推理强度、单价由开发负责人在页面「获客 → AI 模型设置」里填，不需要写进服务器环境变量；也支持环境变量 `OUTREACH_LLM_PROVIDER=openai`、`OUTREACH_OPENAI_API_KEY`、`OUTREACH_OPENAI_MODEL`、`OUTREACH_OPENAI_BASE_URL`，页面上填了的项优先。
- 权限：`ai_gateway.view_aisettings`（看）、`ai_gateway.change_aisettings`（改 Key、测试连接），只给开发负责人或管理员。
- 可选环境变量 `OUTREACH_SENDER_COMPANY`（落款里的我方公司名，默认 Zhejiang Hitree Leisure Products Co., Ltd.，知识库对外规则要求用全称）。
- **服务器必须能访问 OpenAI 接口**（中国大陆服务器通常不能）。由客户方在上线前解决（海外节点、代理或 Azure），上线后用 `python manage.py check_llm_connection` 验证。

## M4：收信、退信、回复

- 迁移：`python manage.py migrate mailer`、`migrate outreach`。
- 环境变量：`OUTREACH_MAIL_TRANSPORT=smtp`（同时开启真实 IMAP 收信）；读信间隔在「发信设置」里由管理员调（默认 2 分钟）；可选 `OUTREACH_IMAP_FIRST_DAYS`（第一次只读最近几天，默认 7）。
- 每个发件邮箱在「获客 → 发信设置 → 设置」里打开收信、填 IMAP 地址。收信只读：不删信、不标已读。
- 权限：`outreach.view_inboundlink` / `change_inboundlink`（看、处理回信），`mailer.view_suppression` / `add_suppression`（禁止发送名单）。

## M5：线索、核实、客户搜索

- 迁移：`python manage.py migrate outreach`。
- 知识库：把公司知识库（Obsidian 目录）**只读**挂进 backend 和 worker 容器，例如挂到 `/kb`，并设置：
  ```
  OUTREACH_KB_PROVIDER=obsidian
  OUTREACH_KB_DIR=/kb
  ```
  默认只读「已审核」页面；`OUTREACH_KB_INCLUDE_DRAFTS=true` 才会读草稿，正式环境不要开。
- 网页核实：`OUTREACH_PAGE_FETCHER=web`（服务器要能访问公网）；`OUTREACH_SEARCH_PROVIDER` 保持默认，客户搜索走「AI 模型设置」里的联网搜索。
- 可选限速：`OUTREACH_VERIFY_PER_MINUTE`（默认 10）、`OUTREACH_GENERATE_PER_MINUTE`（默认 4）。
- 权限：`outreach.view_leadcompany` / `add_leadcompany` / `change_leadcompany`（线索），`outreach.view_sequence` / `add_sequence` / `change_sequence`（开发信），`outreach.review_all_sequences`（审核所有人的开发信，只给主管），`outreach.view_searchsettings` / `change_searchsettings` / `add_searchrun`（客户搜索：看、改设置、发起搜索）。

## M6：上线与试运行

按顺序做，每一步做完再做下一步。

1. **迁移**：`python manage.py migrate mailer`（发件地址加「自动暂停」）。
2. **常驻 worker**：服务器 compose 加一个服务，镜像与 backend 相同，命令 `python manage.py run_outreach_worker --watch --interval 5`，知识库目录同样只读挂进去。
3. **环境变量**（完整清单）：
   ```
   OUTREACH_ENVIRONMENT=production
   OUTREACH_SEND_ENABLED=False                 # 试运行当天由开发负责人确认后再改 True
   OUTREACH_MAIL_TRANSPORT=smtp
   OUTREACH_PUBLIC_BASE_URL=https://<ERP 正式域名>
   OUTREACH_MAILBOX_FERNET_KEYS=<生成后不要改>
   OUTREACH_KB_PROVIDER=obsidian
   OUTREACH_KB_DIR=/kb
   OUTREACH_PAGE_FETCHER=web
   OUTREACH_LLM_PROVIDER=openai                # Key 在页面填
   # 可选：自动暂停阈值（默认最近 24 小时发满 20 封且硬退信率超过 5% 就暂停；收到投诉直接暂停）
   OUTREACH_PAUSE_MIN_SENT=20
   OUTREACH_PAUSE_BOUNCE_RATE=0.05
   ```
   `OUTREACH_DEV_REAL_SMTP_HOSTS`、`OUTREACH_DEV_REAL_IMAP_HOSTS`、`OUTREACH_TEST_RECIPIENTS` 只在开发机做真实邮箱测试时用，**正式环境不要设置**。
4. **反向代理**：`/api/v1/outreach/unsubscribe/` 公网匿名可访问。
5. **发信域名 DNS**（客户方在域名后台做）：SPF、DKIM、DMARC 三条都要有；DKIM 在邮箱服务商后台开启后会给出要加的记录。
6. **旧 CRM 名单**：从旧 CRM 服务器取最新的数据库文件，复制到 backend 容器能读到的位置，执行 `python manage.py import_legacy_blocklist --source <路径> --dry-run` 看数字，再去掉 `--dry-run` 正式导入。试运行开始当天、正式切换当天各导一次。只读打开旧库，可重复执行。
7. **上线检查**：`python manage.py outreach_preflight --dkim-selector <选择器>`。逐项输出「通过 / 提醒 / 不通过」，有「不通过」时退出码非 0。只读，不发信；会调用一次 AI（几分钱以内）。试运行期间每天开工前跑一次。
8. **试运行中**：每天看「获客 → 发信设置」最近 14 天统计。发件地址被自动暂停时，排队的信原样保留，人工查明原因后点「恢复」继续发。
9. **回退**：把 `OUTREACH_SEND_ENABLED` 改回 `False` 并重启 backend 和 worker，排队的信会被拦截、不会发出。

## M7：业务助手、工作台、多语言、评分

1. **迁移**：`migrate outreach`（0007 业务助手对话、0008 线索公司评分两列）。
2. **权限**（在 ERP 角色里勾）：
   - `outreach.view_assistantthread` / `add_assistantthread`：用业务助手（看自己的对话、提问）。业务员和主管都给。
   - 今日工作台跟「线索公司」一样用 `outreach.view_leadcompany`；有 `outreach.review_all_sequences` 的人在工作台看全部人，其他人看自己的。
   - 模板「AI 翻译」用已有的 `outreach.change_templateset`；译好的语言要有 `outreach.approve_templateset` 的人审定、启用后才会用。
3. **worker**：业务助手的回答由 worker 后台生成（新增任务 `assistant`），worker 没在跑时页面会一直显示「排队中」。重启 worker 才会加载新任务。
4. **资料文件**：129 项方法和全球猎手资料随代码发布（`apps/outreach/assistant/assets/`，约 2.8 MB），启动时按校验码检查，不要手改。
5. **费用参考**（本机 gpt-6.2-sol 实测）：业务助手联网背调一次约 $0.25、80 秒左右；不联网的问题便宜很多。核验时的评分和分级是同一次调用，没有额外调用。
6. **评分**：只对重新核验过的公司有分。上线后可以对 A / B 客户批量「重新核验」补上分数。
7. **迁移** `migrate ai_gateway`（0007：调用记录加「命中缓存的输入 token」，按缓存价计费）。
8. **AI 型号**只能选 GPT-6.2 Astra / GPT-6.2 Sol / GPT-6.0 Astra，单价写在代码里（`apps/ai_gateway/services.py` 的 `MODELS`），OpenAI 调价时改这里。推理强度：低 / 中 / 高 / 很高 / 最高。
9. **全球猎手（原客户搜索）的渠道和搜索设置**只给管理员（`outreach.change_searchsettings`），业务员只给 `view_searchsettings` + `add_searchrun`：能搜、能看记录，看不到设置。手动搜到的新公司归发起搜索的人；自动搜索的归「自动搜索的负责人」。
10. **节假日**：对方国家公共假期和圣诞新年假期（12/24–1/1）不发，顺延到对方下一个工作日；收了欧美澳新日等 26 国的全国性假日（`apps/mailer/holidays.py`），其他国家只跳过周末。
11. **迁移** `migrate mailer`（0006：每个邮箱每天上限、读信间隔、打开追踪）。
12. **发信设置的分工**：管理员（`mailer.change_sendsettings`）定全系统上限、每个邮箱每天上限（默认 50，业务员给自己邮箱设的数不能超过它；已有邮箱超过的按上限发）、读信间隔（默认每 2 分钟，每个开了收信的邮箱各读一次）、打开追踪开关。业务员给 `view_sendsettings` + `change_mailbox`（+ 要自己加邮箱再给 `add_mailbox`）：只看得到、改得了自己的邮箱。环境变量 `OUTREACH_IMAP_INTERVAL_SECONDS` 不再使用。
13. **打开追踪默认关**。打开后信会多一个 HTML 版本和一张 1×1 小图（`/api/v1/outreach/o/<令牌>.gif`，对外公开，和退订链接同一个域名）。这个数不准：苹果邮件会预先加载图片（没看也算打开），很多公司邮箱默认不加载图片（看了也不算）；德国等欧盟国家对追踪像素有同意要求。只当参考，不要据此自动跟进。
14. **菜单**：「客户搜索」改名「全球猎手」；获客菜单顺序：今日工作台、全球猎手、开发信审核、发送记录、收到的邮件、业务助手，其余在后。
15. **迁移** `migrate outreach`（0009 查联系人记录、0010 业务助手上传的 PDF）。重启 worker（新增任务 `find_contacts`）。
16. **查联系人（Hunter.io / Snov.io）**：管理员在「全球猎手 → 渠道」里点 Hunter.io / Snov.io 的「设置」，填 API Key（Snov 是 Client ID + Client Secret），保存后自动启用，可点「测试」看剩余额度。密钥加密存库（同 `OUTREACH_MAILBOX_FERNET_KEYS`），不回显。业务员在线索公司详情「联系人」旁点「查联系人」，勾选后加进联系人；同一家公司 30 天内查过直接用上次结果，不再扣额度，「重新查」才会再扣。Hunter 一次查询扣 1 次搜索额度；Snov 找人 1 点、每查到一个邮箱再 1 点（每家最多查 5 个人的邮箱）。密钥错或额度用完会自动暂停渠道。服务器要能访问 `api.hunter.io`、`api.snov.io`。
17. **业务助手上传文件**：支持 PDF、Word（.docx）、Excel（.xlsx / .xls）、TXT、MD、CSV，最大 10 MB。Word / Excel / 文本转成文字放进资料框（最多 12000 字）；PDF 原样交给 AI 读（扫描件、表格也能读），同一段对话里追问会继续带上。PDF 按页数计入输入 token，几十页的报告一次约多花几美分。上传后一天没用上的 PDF 自动删除。老的 .doc 格式不支持，要先另存为 .docx。
18. **迁移** `migrate outreach`（0011：搜索记录加「找同类」）。重启 worker。
19. **找同类**：全球猎手「找同类」或线索公司详情「找同类」，选 1–5 家参考公司、要找的国家（不选就用参考公司所在国）、比较哪些方面（主营产品、企业类型、销售渠道、规模、价位定位）。AI 先看参考公司官网再找相似公司（本机实测：参考 1 家美国公司，约 3 分钟、20 次网页搜索、$0.50，找到 12 家）；找到的公司照常去重、核验、分级。找同类不占自动搜索「品类 × 市场」的轮换。
20. **搜索结果下载 Excel**：搜索记录和搜索结果弹窗里的「下载」，一家公司一行，带分级、核验、联系人（姓名、职位、邮箱、邮箱状态、领英）。权限同查看搜索记录。

21. **从旧 CRM 搬发件邮箱和授权码**（D26，业务员不用再填）：在旧 CRM 所在的 Linux 服务器上（或把下面两个文件复制到 ERP 服务器，用完删掉）：
    - 旧库 `旧CRM目录/data/company_crm.db`（旧 CRM 的 `DATABASE_URL` 如果不是 SQLite，要先告诉开发负责人）；
    - 旧 CRM 的邮箱密钥文件 `旧CRM目录/data/.mail_credentials.key`（旧 CRM 环境变量 `CRM_CREDENTIAL_KEY_FILE` 改过路径就以它为准）。
    步骤：① `python manage.py import_legacy_mailboxes --source <旧库> --key-file <密钥文件> --check-login` 只出对照表（邮箱 → 归哪个员工 → 能不能导入、能不能登录），授权码不会显示；② 对不上员工的用 `--map 邮箱=员工编号` 指定；③ 确认后加 `--apply` 写入。导进来的邮箱发信、收信都关着、每天上限 20；旧 CRM 停掉这个邮箱自动发信的那天，在「发信设置」里打开。新系统里已有的邮箱不动，可以重复执行。


22. **回信草稿**（迁移 mailer 0007、outreach 0012）：客户回信被 AI 判为「有兴趣」「提问」时自动写一份回信草稿（要先开「AI 读客户回信」），收到的邮件详情里可以改了直接发。回信用收到这封信的邮箱、接在对方来信后面、马上发，不加退订尾巴；方括号占位没填完不让发；一封来信只能回一次。每份草稿约 $0.015。回信不能带附件，要发目录就放链接。

23. **AI 找关键人**（迁移 outreach 0013）：线索公司「查联系人」多了「AI 找关键人」（用 OpenAI 联网搜索渠道，不扣 Hunter / Snov），找到名字、职位、领英；没有邮箱的人点「查邮箱」用 Hunter 按名字查，查到才扣 1 次。每次约 $0.16。只收模型真的打开过的网页上的人。

24. **发信前 AI 检查**：开发信审核页「AI 检查」，对着知识库查这组信里填进去的部分（事实、对方公司、垃圾邮件风险）；批量生成时自动查一次。模板固定文字不查。只提醒不拦。每次约 $0.02。

25. **每周简报**（迁移 outreach 0014）：每周一 8 点后后台自动生成上周的，今日工作台右侧「每周简报」看；主管可「重新生成」。每份约 $0.01。

26. **公司社媒主页**（迁移 outreach 0015）：官网核验时从官网链接里存领英 / Facebook / Instagram；「AI 找关键人」顺带找到的标「待核对」。线索公司详情的官网一栏显示。

27. **改完代码要重启 worker**：`run_outreach_worker` 是常驻进程，上线这批功能后重启一次。

28. **搬已配好的设置**：`export_outreach_config`（开发机）/ `import_outreach_config`（服务器），搬 AI 设置和 Key、渠道密钥、搜索和发信设置、发件邮箱授权码。搬家密钥一次性，两个文件分开传、用完删；全程不打印密钥。见上线清单第 10 步。

## 通用

- **迁移只针对获客模块**：`python manage.py migrate ai_gateway`、`migrate mailer`、`migrate outreach`，不要借机执行其他模块未审核的迁移。
- **外发开关**：`OUTREACH_SEND_ENABLED=True` 只在甲方确认切换日期后打开。
