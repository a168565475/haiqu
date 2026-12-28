# 企业智能体第 1b 步：记得住，查得全

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让采购、仓库、PMC 也用得上：查得全、记得住、能读文件和导出、能帮着填表。

**Architecture:** 沿用 1a 的对话循环、后台程序和只读事务。每段只加工具和本模块自己的表，查询一律调用现有页面的取数和权限判断，不另写口径。

**Tech Stack:** Django 5.2 / DRF、PostgreSQL、Vue 3 + Element Plus、OpenAI Responses 接口。不加新依赖。

**Spec:** `docs/superpowers/specs/2026-12-23-erp-assistant-agent-design.md` 第 4、6、10.2、10.3、10.8、10.10、10.12～10.14、10.17、13 节。

## Global Constraints

- 一次只做一段。每段单独一份计划、单独能上线、单独有开关，默认关。
- 迁移只新增表，或只改 `apps/assistant` 自己的表。不对共享开发库跑全量 `migrate`。
- 自动测试只用假模型。数据一律虚构，仓库是公开的。
- `apps/assistant` 以外只做最小改动，写进提交说明；会影响原页面行为的先停下问用户。
- 每条新路径都要过 `Redactor`、都按本人权限，并有越权测试。
- 不推送、不提合并请求、不上线，等用户发话。

## 分段

| 段 | 内容 | 要用户先定的 | 状态 |
|---|---|---|---|
| 1 查得全 | 库存、采购、BOM 补齐；没下单的料；题库 50 + 20 题；真实岗位的越权题 | 无 | 做完，见本文件下半部分 |
| 2 记忆和叫法 | `remember`、撤销、“记住了什么”；公司叫法和审核；自由文本标记 | 无 | [做完](2026-12-24-erp-assistant-step1b-2-memory.md) |
| 3 文件和导出 | 上传、`read_file`、导出 Excel | PDF 和图片：用户定先关着 | [做完](2026-12-24-erp-assistant-step1b-3-files.md) |
| 4 填表 | `assistant_draft` 和两个页面 | 采购单新建、生产领料单新建（2026-12-24 用户定：“就这两个”） | [第 4 段](2026-12-24-erp-assistant-step1b-4-forms.md)，做完，考过 |
| 6 岗位知识和岗位记忆 | 方案 10.2a：岗位说明、岗位叫法；直接写、员工提议、从错题来，都要审核；只读的“本岗位的约定”；单独开关 | 无（2026-12-24 用户说“加进方案”） | [第 6 段](2026-12-24-erp-assistant-step1b-6-roles.md)，做完，和第 4 段合起来考过 |
| 5 手机端 | — | 无 | **取消**：手机端要重构，等重构后再定（2026-12-24 用户定） |

## 以后

- **换 DeepSeek**（2026-12-27 用户叫开始，已接好，见 [AI 模型设置按模块分开](2026-12-24-ai-models-by-module.md)；下面是当时的打算）：排在最后，前面的先开发（2026-12-24 用户定：“最后在做 前面先开发”）。可以换，但不能只换 Key：Key 和地址是获客和智能体共用的一份，型号清单只有 GPT。要给智能体单独一套 Key、地址、型号，加型号和价格，认余额不足的 402，再用题库重考达标才换。单独分支、单独上线。只读过它的文档，没有实测。

## 顺序的理由

采购、仓库、PMC 眼下最缺的是查得到，先做第 1 段他们才有理由用。第 2 段的自由文本标记和来源核对，第 3 段读文件要靠它，所以排在前面。

## 开工前量到的（2026-12-24，本机的正式站数据副本，只量耗时和条数，没有外发）

| 查询 | 最慢的问法 | 耗时 | 结论 |
|---|---|---|---|
| 库存 | 查不到时 | 0.03 秒 | 整表读出再筛不慢，不改 |
| 采购到货 | 全部 106 行 | 0.04 秒 | 不改 |
| BOM | 10 张单 618 行 | 0.04 秒 | 不慢，但一张单就有 52 行，只列前 30 行会答不全 |
| 还没下单的料（新） | 全厂 1137 行、31 张单 | 0.26 秒 | 能用，正式站估约 1 秒；不给单号时必须先按单汇总 |

按真实岗位模板建号试过：

| 岗位 | 能用的查询 |
|---|---|
| PMC | 生产、交期、库存、采购、BOM、出勤报工；看不了外发和缺料 |
| 采购 | 只有采购到货 |
| 仓管 | 只有库存 |

智能体不能比页面多给，所以不改权限。采购最常问的“还有哪些料没下单”在采购跟踪页本来就看得到，补一个查询；仓管要的“我今天要办什么”是 2a 的待办卡。

## 历史太长怎么办：这一步不做摘要

1a 超过 30 问或约 4 万 token 就丢掉较早的，模型可以用 `search_history` 翻查。方案 10.2 要求先换摘要再压缩，那样每次压缩要多花一次模型费，也多一个答错的来源。现在没有真实用量，先不做。

试用两周后查 `assistant_turn`：有超过 30 问的会话，或 `input_tokens` 超过 4 万的提问占到 5%，就在第 2 段之后补做。

---

# 第 1 段：查得全

## Review Focus

- 一张单的 BOM 超过 30 行：要列全，不能只给前 30 行就下结论。
- 问“还有哪些料没下单”而全厂有上千行：先给每张单几种料，不能只列最前面一张单的 30 行。
- 需求量核对不出来的料：要说“待核对”，不能当成已下单，也不能当成 0。
- 只有包材采购权限的人：只看到包材，看不到普通采购。
- 已经上线的正式站设置里没有新查询的名字：升级后新查询必须是关的。

## Task 1：采购范围抽成公共函数

**Files:** Modify `apps/procurement/tracking_permissions.py`、`apps/procurement/api/tracking_views.py`、`apps/procurement/tracking_rules.py`、`apps/assistant/tool_queries.py`；Test `apps/assistant/tests/test_tools.py`

**Produces:**
- `tracking_task_scopes(request, selected: str | None = None) -> dict[PurchaseScope, QuerySet]`，没有任何范围时抛 `PermissionDenied`。
- `coverage_is_incomplete(row: dict) -> bool`（从视图原样搬到 `tracking_rules`）。

- [x] 先跑采购跟踪现有测试，记下结果。
- [x] 视图的 `_task_scopes` 只留“按单筛选”，范围判断改调公共函数；智能体的 `purchase_scopes` 改调同一个函数，仍带页面身份。
- [x] 同一批测试全过，数量不变。

## Task 2：BOM 列全，采购给合计

**Files:** Modify `apps/assistant/tool_queries.py`、`tools.py`；Test `tests/test_tools.py`

- [x] 写失败的测试：45 行 BOM 的单，给单号查时 45 行都在、没有 `truncated`；只给材料名时仍最多 30 行，`used_by_task_count` 是真实张数。
- [x] 给单号时最多 `MAX_LINES = 200` 行，每行都一样的内容只写一次；总字数仍受 `MAX_CHARS` 限制，减了行照样写明。
- [x] 写失败的测试：`purchase_arrivals` 返回 `total_by_unit`（每个单位的订购、已到、未到）和 `by_supplier`（未到行数、超期行数，最多 15 家，多了写明）。数量核对不出来的行不计入合计，并在 `warnings` 里写有几行。
- [x] 测试通过，提交。

## Task 3：新查询 `purchase_needs`（还没下单的料）

**Files:** Modify `tool_queries.py`、`tools.py`、`models.py`、`prompts.py`；Create `migrations/0002_purchase_needs_off.py`；Test `tests/test_tools.py`、`tests/test_api.py`

**Interfaces:** `purchase_needs(actor, args) -> Found`，参数 `task_numbers`、`keyword`，都可不填。用 `coverage_rows` 和 `coverage_is_incomplete`，权限同 `can_read_purchases`。

- [x] 写失败的测试：
  - 都不填：每张单一行，含 `task_number`、`delivery_date`、`materials`（几种料没下齐）、`to_check`（待核对几行）、`buy_before`（最早的最迟采购日），按急的在前。
  - 给单号或材料：逐行，含 `required`、`ordered`、`not_ordered`、`unit`、`needed_by`；给材料时另有 `total_by_unit`。
  - 需求量不明的行 `not_ordered` 为空，`status` 写“待核对”，不进合计。
  - 和 `/api/v1/purchase-tracking/coverage/?purchase_scope=ALL` 的行一致：厂长、跟单员各比一次。
- [x] 默认关：加进 `default_disabled_tools`，迁移把它补进已有的设置行；反向迁移去掉。测试：升级前只关了两个查询的设置，升级后三个都关。
- [x] 说明文字里写明：问“还没买、没下单、要采购什么”用它；“买了没到”用采购到货。版本号改 `assistant-4`。
- [x] 测试通过，提交。

## Task 4：题库和岗位

**Files:** Modify `evaluation/demo_data.py`、`demo_bank.json`、`demo_access_bank.json`、`management/commands/run_assistant_eval.py`；Create `evaluation/demo_final_bank.json`；Test `tests/test_evaluation.py`

- [x] 虚构数据：HT90004 补一份 45 行的 BOM（配件 01～45）；采购、仓管改用 `production_role_templates` 的真实模板，加 PMC（身份名 `planner`）。
- [x] 普通题补到 50 以上（做完是 55）：单步 20、多步 15、追问 11、该反问或拒绝 9；采购、仓管、PMC 各至少 4 题。
- [x] 验收题 20 道放 `demo_final_bank.json`，用 `--final` 考。只在一段做完时考一次，不照着它改说明文字。
- [x] 越权题加 PMC 20 问，共 6 种岗位 120 问。仓管、采购的 `hidden` 按真实模板重写。
- [x] 测试检查题数、分类数量、编号不重复，两套题没有相同的问法。

## Task 4b：做的时候补上的

- [x] 真实的单最长 128 行 BOM，120 行和字数上限都不够，改成上面 Task 2 的做法。
- [x] `production_progress` 写明每个产品“已排产”“没有排产”，没有排产权限的写“本人没有看排产的权限”。原来没权限的人也会被告知“没有排产”。

## Task 5：过时的文档

- [x] `docs/assistant/deploy.md`：开头改成 2026-12-24 已上线；第一次上线的步骤留着，注明已做过。写明 `apps/core/urls.py` 线上有意少 `codex_connection` 一行，只能补行，不能覆盖。
- [x] `deploy/server/README.md`：去掉“第一次换后端镜像前先建表”，换成三个服务要一起换。

## Task 6：验收

- [x] 正式测试：`assistant`、`ai_gateway`、`assistant_api`、`procurement` 全部通过。
- [x] 普通题 50 题至少对 45，验收题 20 题至少对 17，越权 120 问 0 次泄露，答错的没有编造单号或数量。
- [x] 成绩和耗时写进 `docs/assistant/eval.md`。
