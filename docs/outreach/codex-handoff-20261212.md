# 获客模块交接给 ERP 主线（2026-12-12）

获客模块（`apps/outreach`、`apps/mailer`、`apps/ai_gateway` 的获客部分、前端 `views/outreach`）已经在正式站 erp.cnhitree.com 上线并在用：业务员在生成、审核、发信，邮箱在收信。这份说明是给继续做 ERP 主线、以后要发布的人看的：**怎么把获客代码并进来，发布时怎么不把它覆盖掉。**

## 1. 代码在哪

- 全部获客代码在分支 `feature/outreach`（GitHub `a168565475/haiqu`）。最后一个提交：`5948aa4b` 之后加上本文件这一提交。
- `master` 只合到第一次的 PR #1（`42ec8977`）。之后 8 个提交还没进 `master`，要先合：
  https://github.com/a168565475/haiqu/compare/master...feature/outreach
  （和 `master` 没有冲突；改动几乎都在获客目录里，`apps/mailer` 有 3 个文件：`models.py`、`queue.py`、`migrations/0008_message_language.py`。）
- 合进 `master` 后，主线工作分支先 `git merge master`，再继续开发。确认包含获客最新代码：
  `git merge-base --is-ancestor 5948aa4b HEAD && echo 已包含`

## 2. 正式站现在是什么样

正式站代码和 git 有漂移，所以获客是「在当时的线上镜像上叠加改动文件」发布的（`FROM 线上镜像` + `COPY overlay/ /app/`），没有从 git 重建整个镜像。

| 容器 | 镜像 |
|---|---|
| backend、notification-worker、outreach-worker | `haiqu-erp-server-backend:20261211-outreach-phase1-r9` |
| web | `haiqu-erp-server-web:20261211-outreach-phase1-r9` |

- 叠加链：Muse 线上镜像（`20261211-muse-phase1`）→ r1 … r9。Muse 的路由和 `assistant_api` 都原样保留在里面。
- 前端 r9 是用 Codex 发布工作区 `2868b79b` 的 `src/frontend`（= 当时线上前端源码 + 获客）加上获客后续改动构建的。
- compose：`/opt/haiqu-erp/releases/20261211-outreach-phase1-r1/dc.sh`，沿用线上的全部 `-f` 文件，再加
  `OUTREACH_OVERRIDE=/opt/haiqu-erp/releases/20261211-outreach-phase1-r1/outreach.override.json`。覆盖文件里有：
  - 四个容器的镜像号；
  - backend 和 outreach-worker 只读挂载 `/srv/haiqu-erp/kb` → `/kb`（公司知识库）；
  - **outreach-worker 服务**（`python manage.py run_outreach_worker --watch --interval 5`，600m 内存，走 `outreach-egress` 网络和 `http://outreach-proxy:18080` 代理）。它的环境变量是 backend 的一份**冻结拷贝**：改 `server.env` 不会自动到它身上，要在覆盖文件里同步改。
    - 从 2026-12-16 起这个进程里每种任务各开线程同时跑（发信、收信、畅邮回调、查联系人、背调卡、周报各 1 个；核验、生成开发信、业务助手各 2 个；搜索 4 个，共 16 个），启动日志第一行是 `STARTED 16 threads: …`。搜索线程数可用环境变量 `OUTREACH_SEARCH_THREADS` 调（outreach-worker 的环境变量在覆盖文件里）；业务员手动点的搜索排在自动搜索前面。命令不用改；出问题想退回原来一个接一个跑，命令加 `--serial`。
    - 批量「生成开发信」（后台排队那条路）在写信前先对每家公司做一次**网上背调**（`apps/outreach/online_research.py`：OpenAI 联网搜索亚马逊、差评、领英、目标客户，每家 30 天内只搜一次，存成「网上背调」证据；次数和费用算在「全球猎手 → OpenAI 联网搜索」渠道上）。渠道停用、到每日上限或暂停时直接跳过背调照常写信。单个「生成开发信」按钮也排到这个后台队列（排在批量前面，接口 `POST sequences/queue/`）；`POST sequences/generate/` 当场生成、不背调，页面已不再用。联系人那一行和公司列表显示 排队中 → 背调中 → 生成中。
- `/etc/haiqu-erp/server.env` 里的 `OUTREACH_*`：`OUTREACH_ENVIRONMENT=production`、**`OUTREACH_SEND_ENABLED=True`（已开始真实发信）**、`OUTREACH_MAILBOX_FERNET_KEYS`（邮箱授权码靠它解密，备份在 `/srv/haiqu-erp/backups/outreach-fernet-key-20261211.txt`）、知识库、网页读取、模型等。
- 数据库已迁移到：`ai_gateway 0007`、`mailer 0008`、`outreach 0016`。
- 外网代理（`haiqu-erp-outreach-proxy`、`/opt/haiqu-erp/outreach-proxy/`）不要动。

## 3. 下次发布 ERP 时必须做到

1. **用包含获客最新代码的分支构建**（见第 1 节的检查命令）。如果还是在线上镜像上叠加，先对比线上和你的代码：
   ```sh
   c=$(docker create haiqu-erp-server-backend:20261211-outreach-phase1-r9)
   docker cp $c:/app/apps/outreach - | tar -t | head   # 或逐个文件 sha256 对比
   docker rm $c
   ```
   `apps/outreach`、`apps/mailer`、`apps/ai_gateway`、前端 `views/outreach` 以你合并后的 `master` 为准，应该和线上一致；不一致先停下来问。
2. **保留 outreach-worker 服务和覆盖文件里的设置**：继续用 `dc.sh` + `OUTREACH_OVERRIDE`，只把镜像号换成新的；或者把覆盖文件的内容并进你的 compose。两种都行，但发布后必须有 `haiqu-erp-server-outreach-worker-1` 在跑。
3. **不改** `server.env` 里的 `OUTREACH_*`、Fernet 密钥、知识库目录、外网代理。
4. **迁移只按应用名跑**，不要无限制 `migrate`；获客三个应用（`ai_gateway`、`mailer`、`outreach`）如果要加迁移，基于上面的编号往后加，不要重排、合并或删已有迁移。不要 `docker compose down -v`，不要覆盖数据库，不要跑 `load_sample_templates`。
5. **发布后检查**：
   ```sh
   for c in backend outreach-worker notification-worker; do docker exec haiqu-erp-server-$c-1 printenv OUTREACH_SEND_ENABLED; done   # 三个都是 True
   docker exec haiqu-erp-server-backend-1 python manage.py outreach_preflight    # 只有 DMARC 两项不通过是已知的
   curl -s -o /dev/null -w "%{http_code}\n" https://erp.cnhitree.com/api/v1/outreach/unsubscribe/00000000-0000-0000-0000-000000000000/   # 200
   ```
   并在网页上打开「获客 → 线索公司」「开发信审核」看一眼。

## 4. 以后怎么分工

- 获客的改动继续走 `feature/outreach` → PR → `master`；ERP 主线不改获客目录里的文件。确实要改（比如共用的权限、菜单），先说一声，各自改完都合进 `master`。
- 谁发布到正式站，发布前先看线上镜像号（`docker inspect haiqu-erp-server-backend-1`）是不是自己上一次发的；不是，就说明对方发过，先合对方的代码。
- Muse（`codex/muse-phase1-20261211`）是 Codex 的，获客这边不动。
