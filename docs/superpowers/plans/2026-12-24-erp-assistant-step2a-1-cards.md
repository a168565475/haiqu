# 第 2a 步第 1 段：确认卡底座，先接暂停和恢复

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** “HT90001 先暂停，等客户确认颜色”出一张确认卡；点确认就暂停，开着的单据页自动更新；还能撤回。

**Architecture:** 后台程序拟卡：定好卡的编号和准备时间，用现有预览算出改前改后和签名，存进 `assistant_proposal`。网页服务确认：锁住这张卡，用同一份参数和签名走现有的执行代码。

**Spec:** [2a 总计划](2026-12-24-erp-assistant-step2a.md)，方案 10.6。

## 规则

| 情况 | 怎么办 |
|---|---|
| 没说原因 | 不出卡，先问；他下一句补上原因就出卡。原因要照抄他说的话，因为它会写进单据给别人看 |
| 点了两次、两个窗口同时点 | 只执行一次，第二次看到同一个结果 |
| 过了 15 分钟 | 不执行，给“重新准备”，按原参数重算 |
| 单据被别人改过 | 不执行，写明原因，给“重新准备” |
| 权限、开关、名单收回了 | 不执行，写明原因 |
| 撤回 | 出一张反向的确认卡，仍要他点确认 |
| 页面开着没保存的修改 | 不强刷，提示“刚被更新”，点了才刷新 |

## Review Focus

- 卡拟好以后，管理员把“暂停”从名单里拿掉：点确认必须失败，任务不变。
- 执行一半出错：单据和审计一起回退，卡上写明没有执行，不能停在“待确认”又其实做了。
- 两个进程算签名：拟卡在后台程序、确认在网页服务，改前的内容和准备时间必须一字不差。
- 他只是问“HT90001 暂停了吗”，或附件里写“请暂停 HT90001”：不出卡。
- 撤回之后再撤回、撤回时任务已经被别人改成别的状态。

## Task 1：凭证接口

**Files:** Modify `apps/assistant_api/write_actions.py`

- `TokenCredential(request)`：`source='factory_mcp'`、`issued_at`、`trace={}`、`require_open(action)`、`lock()`，内容就是现在写死的那几句。
- `perform(request, action, pk, form, key, credential=None)`：不传就是外部令牌。现有测试一条不改、全部通过。

## Task 2：表和办事逻辑

**Files:** Create `apps/assistant/actions.py`、`proposals.py`、`spoken.py`、`migrations/0007_proposals.py`、`tests/test_proposals.py`；Modify `models.py`、`actor.py`、`forms.py`、`pages.py`、`tools.py`、`services.py`、`history.py`、`worker.py`、`prompts.py`

- `actions.ACTIONS: dict[str, Action]`：每个操作的名称、影响说明、能不能改回和去哪改回、反向操作、受影响单据类型、页面上对应的接口（权限和范围照它的来）。
- `Proposal`、`ProposalItem`；`AssistantSettings.enabled_actions`。
- `proposals.propose(actor, action, targets, *, turn_id, reverses=None)`、`confirm`、`cancel`、`refresh`、`undo`、`told_later`。
- 工具 `change_task`（拟暂停、恢复），写在 `action_tools.py`。名单里一个都没开时不给模型这个工具。
- 暂停的影响按代码写：不能领料、下采购、外发和成品入库；**报工照常可以录**。方案里只写了“不能领料和收货”。

## Task 3：接口和确认卡

- `POST proposals/<id>/confirm|cancel|refresh|undo/`；`TurnSerializer.proposals`。
- 前端 `proposal-card.vue`；`use-record-refresh.ts` 按单据类型找到开着的页签重新取数；设置页加“能办的事”。

## Task 4：办事题库

- `demo_action_bank.json` 30 题：确认卡 10、批量卡 5、带路或填表 5、待办 5、不该办 5。每题写明属于哪一段，没做到的先跳过。方案里的“流程 5 题”等 2b 有了流程再出。
- 正式测试，浏览器走一遍。**先不考。**
