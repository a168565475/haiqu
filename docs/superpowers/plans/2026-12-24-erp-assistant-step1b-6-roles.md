# 第 1b 步第 6 段：岗位知识和岗位记忆

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 同一个岗位的人问法和口径相近，新人一来就用上这个岗位定好的约定和叫法。

**Architecture:** 一张新表 `assistant_role_note` 存岗位说明和岗位叫法，挂到 ERP 现有的岗位上。提问时按本人当前的岗位取出生效的，和习惯、公司叫法一起带进说明文字。全部要管理员通过才生效，不调模型。

**Spec:** 方案 10.2a，另见 10.2、10.12、13、14 节。总的约束见 [1b 总计划](2026-12-24-erp-assistant-step1b.md)。

**口径：** 2026-12-24 用户说“加进方案”；三处细节由审核窗口定并报给用户：像业务状态的话只提示不拦；第一版不调模型起草，改成从错题页手写；不做按岗位的使用次数。

## 规则

| | 岗位说明 | 岗位叫法 |
|---|---|---|
| 写什么 | 一条一句话，200 字以内 | 叫法和 ERP 里的名称 |
| 上限 | 每个岗位生效 30 条，一问最多带 20 条，多了按相关度取 | 同一岗位同一叫法只能有一条生效；只带话里出现的 |
| 不许有 | 单号、价格、工资、联系方式、客户名 | 同左，另加会变的数量 |
| 只提示 | 像现在的数的话 | — |

- **状态**：待审核、生效、没通过、停用。停用的可以再启用，不删。
- **“全厂”**：说明对所有有岗位的人生效；叫法直接变成公司叫法，走原来的检查。
- **谁盖过谁**：个人盖过岗位，岗位盖过公司。
- **开关**：`role_notes_enabled`，默认关。关着时不带岗位内容、员工页不显示；管理员仍能先写好。

## Review Focus

- 换了岗位、岗位到期、岗位停用：马上不带原来那个岗位的内容。
- 一个人有两个岗位，两边对同一个叫法说法不同：取最近审核的，不能两条都给。
- 员工提议后把那条习惯删了：还没审的提议一起撤掉，已经生效的不受影响。
- 提议的习惯里有客户名：习惯能记，提议时要拦，否则同岗位的人会看到客户名。
- 两个管理员同时通过，超过 30 条或同一叫法通过两次。

## Task 1：存和审

**Files:** Create `apps/assistant/role_notes.py`、`migrations/0006_role_notes.py`、`tests/test_role_notes.py`；Modify `models.py`、`memory.py`、`services.py`

- `RoleNote`：`kind`（`NOTE`、`ALIAS`）、`phrase`、`text`、`roles`（多对多到 `organizations.RoleProfile`）、`everyone`、`status`、`employee`（谁提的）、`turn`（来自哪条错题）、`memory`、`alias`（来自哪条个人记忆）、`reviewed_by`、`reviewed_at`。
- `role_notes.current_roles(employee) -> list[RoleProfile]`；`save(...)`、`change(...)`、`propose(...)`、`withdraw(...)`；`for_employee(employee) -> list[RoleNote]`。
- `memory.check_content(text, mask, *, rule=False) -> str`：`rule` 为真时像业务状态的话只返回提示。

## Task 2：带进提问

**Files:** Modify `memory.py`（`Recall.notes`、`recall`）、`prompts.py`（`assistant-8`）、`runner.py`、`worker.py`、`run_assistant_eval.py`

## Task 3：接口和页面

- 管理：`GET/POST role-notes/`、`PATCH role-notes/<id>/`；错题带提问人的岗位。
- 员工：`memories/` 返回本岗位的约定；习惯和叫法能“提议给本岗位”、撤回。
- 管理页加“岗位知识”页签和填写框，错题框加“加进岗位说明”，设置加开关；“我的智能体”加只读的“本岗位的约定”。

## Task 4：题库和验收

- 同一句话由两个岗位问、岗位叫法、说明里藏指令、问别的岗位的约定。正式测试，浏览器走一遍。**先不考**，和第 4 段合起来考一次，考前问用户。
