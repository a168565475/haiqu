# 企业智能体：上线说明

> 状态：**1a、1b、2a 都已上线**，最近一次是中国时间 2026-12-25，版本 `20261225-assistant-cards-4ac4b843`。上线时新功能全部关着，用户当天自己都打开了。下面“第一次上线”的步骤已经做过，留作参考。动正式站前要用户同意。

上线后总开关是关的，员工看不到变化；管理员在「系统配置 → 企业智能体」打开后才能用。

> **先跑迁移，再换后端镜像。** 智能体有新迁移时（用新镜像跑 `python manage.py showmigrations assistant` 看），就算这次上线的是别的功能，也要先跑 `python manage.py migrate assistant`。状态接口每次打开页面都会读它的表，不管总开关开没开；表对不上就每次都报错。

## 以后每次更新

- `backend`、`notification-worker`、`assistant-worker` 要一起换，发布脚本会检查。
- **两个文件不能用主线的版本覆盖，只能补自己那几行：**
  - `config/settings.py`：线上有意少 `BOM_NESTING_ROOT` 几行。
  - `apps/core/urls.py`：线上有意少 `codex_connection` 那一行。
- 覆盖别的文件前，先核对线上那份和上次发布的一致，不一致就停下查清楚。
- 新加的功能默认关着，上线后由管理员在「系统配置 → 企业智能体」里打开。
- **菜单加了页面、改了地址或权限，或者页面能办的事变了，`assistant/menu_pages.py` 要跟着改**（包括那句“这页办什么”），不然智能体会带错路。页面上加了“教我……”入口，`assistant/page_guides.py` 也要登记。新前端的 `assistant-pages.spec.ts` 会逐项核对，漏了会报错。跑这个测试要带着后端目录（`src/backend` 和 `src/frontend-next` 在一起），找不到后端文件时它会跳过，等于没核对。
- **病毒扫描不启用**（用户 2026-12-24 定：工厂自己用，扫描太占内存）。正式站的扫描容器停着，`FILE_VIRUS_SCAN_ENABLED` 要保持关；开着时员工上传会报 503。

- **“帮着填表”**：新表 `assistant_draft`，迁移 `0005`。改到了采购单新建、生产领料单新建两个页面和共用的领料明细表，新旧前端都要重新构建。没有草稿编号时这两个页面和原来一样；关掉这个开关，已经备好的草稿也马上不能用。

- **“岗位知识”**：新表 `assistant_role_note`、`assistant_role_note_role`，设置表加一列，迁移 `0006`。开关默认关，关着时不带岗位内容，管理员可以先把内容写好。
- **发布前先把版本定住，四套题整套考一次，过了再发**（约 3.9 美元；动了带路再加带路题约 2 美元。用客户的 OpenAI 余额，要用户本人同意）。原因见 `eval.md` 最后一节。
- **要跟客户讲明：岗位约定是尽量照做，不保证每次都做到。** 考试里“低于 100 根写上快没了”这条就有时没写。必须每次都做到的规矩，要做进程序，不能只写成约定。
- **AI 模型按模块分开**：迁移 `ai_gateway 0008` 和 `assistant 0012`，两个应用都要跑。`ai_gateway` 改了，`outreach-worker` 要和后端一起换。上线后企业智能体默认“沿用获客的”，Key 和地址不变；型号、推理强度搬到了「系统配置 → AI 模型」。选“单独设置”后只用自己的 Key，不够用就停，不会去用获客的；最后一个在用的 Key 不让删、不让停。**要告诉用户：获客那块的“今天、30 天用量”以后不含企业智能体的调用，数字会比以前小，是分开算了，不是少记了。**
- **带路和操作引导**（说明版本 assistant-20，没有新迁移）：82 个页面都能带；说要办的事页面上有“教我……”的，打开后自动弹出选单窗口。上线时要知道：
  - 考试成绩：带路 182/186，97.8%，其中 40 句是没见过的新题；办事 30/30，普通 114/117，验收 20/20，越权 138/138。
  - **已知问题**：有时明明有权限，却说没有查看缺料的权限（“还有别的料没着落吗”这种问法，6 次错了 2 次），再问一次通常就对。要事先告诉用户，下一批先改。
  - 引导的要求 5 秒没有页面接就作废（`guide-request.ts` 的 `EXPIRES_AFTER`），是按本机的速度定的。正式站如果打开了页面却不弹窗口，先把它调长。
  - 18 项引导都在试用站点过。其中 6 项只看到弹出窗口，因为没有单可选，没往下走：成品出库、确认成品入库、确认半成品入库、给车间发料、检验供应商的货、报工。车间交半成品走到第 1 步，被“还没领料”拦住。
  - 上线后请用户说一句“我要采购入库”，看是不是到采购入库页并弹出收货窗口；再看「AI 模型」页两块都在、获客的 Key 没丢。
- **一次导入岗位说明**（2026-12-24 已导进正式站；七个岗位 26 条，内容在 `import_role_notes.py`）：默认只看不写，可以重复跑，同一岗位已有的同一句会跳过，管理员停用过的不会又打开，有一条不行就全部不写。线上还没有这个命令时从标准输入跑。写入前要用户看过岗位对应和预览，并亲口同意。
  ```sh
  F=src/backend/apps/assistant/management/commands/import_role_notes.py
  # 先看岗位代码（只读连接），再预览，最后加 --by 员工编号 --apply
  ssh 服务器 'docker exec -i -e PGOPTIONS="-c default_transaction_read_only=on" haiqu-erp-server-backend-1 python - --list-roles' < $F
  ssh 服务器 'docker exec -i -e PGOPTIONS="-c default_transaction_read_only=on" haiqu-erp-server-backend-1 python - --map 采购=岗位代码 --map 车间=代码,代码' < $F
  ```
- **打开“岗位知识”之前，提醒用户备份的事。** 记忆、叫法和岗位知识只存在 ERP 数据库里，库现在没有自动备份（用户以前定过先不做）。

- **“能办的事”（第 2a 步）**：新表 `assistant_proposal`、`assistant_proposal_item`，设置表加一列，迁移 `0007` 到 `0011`。每个操作单独开关，默认一个都不开。`backend` 和 `assistant-worker` 必须是同一个镜像版本：拟卡和确认在两个进程里算签名，版本不同会对不上，点确认时报“请重新准备”。
- 上线前只读核对正式站的 `PRODUCTION_TASK_PMC_APPROVAL_ENABLED` 和 `FACTORY_WORK_ENABLED`，动正式站前先问用户。
- **查我的待办** 默认关（迁移 `0011` 给已有的设置补上），在“开放的功能”里打开。条数直接用菜单角标的计算；以后 `core/menu_todos.py` 加了新角标，`assistant/todos.py` 也要登记一条，不然测试会报错。
- **建喷塑外发单** 的单价由本人在卡片上填，只存在 `assistant_proposal_item.prices`，不发给模型，也不写进对话和日志。以后给这张表加字段或加给模型看的内容时，不要把这一列带出去。
- **派工作、改安排、催办、验收** 靠现有的“我的工作”模块：`FACTORY_WORK_ENABLED` 没开时，设置页里看不到这四项。只有“厂长”岗位（`FACTORY_MANAGER`）能用，老板的账号没有这个岗位也用不了。`FACTORY_WORK_WECOM_ENABLED` 开着时，通知还会发到员工的企业微信。

## 启用前要让客户知道

- **会发给 OpenAI 的**：单号、数量、日期、产品、材料，还有**供应商名、加工厂名、员工姓名，都是原样发出**。
- **换成代号再发的**：客户名。手机号、邮箱、证件号会遮掉。打错的客户名、写在句子里的一个字中文名和纯数字名认不出来，会原样发出。
- **不发的**：价格、金额、工资。
- **员工上传的文件**：读到的内容会发出，客户名、电话、邮箱同样处理；但文件里自己写的价格、金额不会去掉，因为分不清哪些是价格。PDF 和图片没法处理，默认不让传；打开后原样发出，每次要本人同意。

## 第一次上线：先核对

1. **服务器还放不放得下。** 新增一个常驻容器，内存上限 600 MB、1 个处理器。只读查看：
   ```sh
   free -m && nproc && docker stats --no-stream
   ```
   剩余内存不足 1 GB 就先停下，商量减少同时回答的人数（`--threads`）或加配置。
2. **OpenAI 能不能用。** 后台程序和获客 worker 用同一个代理网络和同一批 Key，在后端容器里跑 `python manage.py check_llm_connection`。
3. **`release.py` 要先更新到本次版本。** 旧版不认识 `assistant-worker`，加进去会拒绝执行。先备份服务器上的 `/opt/haiqu-erp/release.py`，再换上，跑一次 `status` 确认正常。
4. **避开上班时间。** 后端、通知进程要一起换，约一分钟内页面可能报错。

## 第一次上线：步骤

1. 按 [发布步骤](../../deploy/server/README.md) 构建并载入 `backend` 和 `web` 镜像，上传清单。
2. 只跑本功能的迁移，全部是新增表：
   ```sh
   python manage.py migrate assistant
   ```
   先用新镜像跑 `python manage.py showmigrations assistant` 和 `sqlmigrate assistant 0001` 核对。
3. 生成计划。输出里 `add` 应该是 `["assistant-worker"]`，其他服务不变：
   ```sh
   python3 -B /opt/haiqu-erp/release.py plan "$RID" --base "$BASE" --services backend notification-worker assistant-worker web
   ```
4. 核对后用同样的参数 `publish`，加上 `--confirm`。
5. 发布后看三处：
   - `release.py status` 健康。
   - `docker logs haiqu-erp-server-assistant-worker-1` 有 `STARTED 6 threads`，没有反复重启。
   - 管理员打开总开关，问一句“现在有几张单在生产”，能答，且和生产总览页一致。
6. 在角色设置里给老板和厂长勾上「企业智能体：使用」。其他人先不给。

## 出问题怎么办

- **第一次加入时发布失败**：发布器会恢复配置文件，但新容器可能已经建出来，之后 `status` 和 `plan` 都会报“线上服务集合有变化”。先核实其他服务都还是上一版且健康，再只删这一个新容器：`docker rm -f haiqu-erp-server-assistant-worker-1`，然后重跑 `status`。它没有自己的数据，删了不丢东西。
- **先关总开关**：「系统配置 → 企业智能体」关掉，入口、接口和后台程序同时停，不用发布。
- **只停后台程序**：`docker stop haiqu-erp-server-assistant-worker-1`。ERP 照常，员工再问会直接提示“后台程序没有在运行”，已经在排队的一分钟后也会提示。停着的时候 `release.py status` 会报未就绪，恢复后再发布。
- **退回上一个版本**：上一版没有 `assistant-worker`，脚本不能直接减少服务，要按 [回退说明](../../deploy/server/README.md) 单独核对。新表留着不影响旧代码，不用删。

## 平时留意

- 花费在「系统配置 → 企业智能体 → 用量」；到上限会自动停并提示。
- 每周看一次「错题」。
- 对话保留 180 天，查询结果原文保留 30 天，后台程序每 6 小时清理一次。
