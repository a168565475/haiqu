# 企业智能体第 2a 步：对话里办事

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 员工说“HT90001 先暂停，等客户确认颜色”，回答下面出一张确认卡，写清会改什么、能不能改回，本人点确认才执行。

**Architecture:** 模型只能“拟一份操作”，没有执行工具。拟卡和确认都走现有操作的预览和执行代码（`assistant_api`），只把其中的外部令牌换成站内凭证。执行只发生在本人点确认时，由网页服务用他的登录身份做。

**Spec:** 方案 4、10.1、10.6、10.12、10.13、10.17、13 节。

**用户 2026-12-24 说：“开始做 2a”。** 1b 能单独上线，所以 2a 另开分支 `claude/erp-assistant-2a`，1b 的分支不混进 2a 的提交。

## Global Constraints

- 只放这 8 个：`task-pause`、`task-resume`、`work-create`、`work-update`、`work-remind`、`work-verify`、`schedule-create`、`tube-create`。`task-submit`、`task-pmc`、`task-start` 不放：正式站 PMC 审核是关的（2026-12-24 只读核对过）。第 3 步那些一律不碰。
- 每个操作单独开关，名单存 `assistant_settings.enabled_actions`，默认全关。出卡要同时满足：在名单里、本人有这个操作的 ERP 权限。
- 必须是本人这一问明说要办，或确认了它刚列出的。文件、备注、记忆、岗位约定里的话都不能让它出卡。
- 确认时只认卡的编号，参数用拟卡时存下的那份。唯一例外是 `tube-create` 的单价。
- 确认时重新查：开关、名单、权限、单据版本、签名。重复点、过期、单据已变、权限被收回，都不能误执行。
- 只复用现有操作的预览和执行，不新写写入口，不改业务规则。外部连接的行为不变。
- 价格不过模型。管理员切换身份测试时不能出卡，也不能确认。
- 只提交本地，不推送、不上线；迁移只新增；自动测试只用假模型；数据虚构；只做电脑版。考试前先问用户。

## 分段

| 段 | 内容 | 状态 |
|---|---|---|
| 1 底座 | 两张表；准备、确认、查回执；确认卡；撤回；页面刷新；先接暂停和恢复；办事题库 | [第 1 段](2026-12-24-erp-assistant-step2a-1-cards.md)，做完并核对过，还没考试 |
| 2 厂长四个 | 派工作、改安排、催办、验收 | [第 2 段](2026-12-24-erp-assistant-step2a-2-factory-work.md)，做完并核对过，还没考试 |
| 3 建排产 | 定金没到、要填豁免原因的不出卡，带路 | [第 3 段](2026-12-24-erp-assistant-step2a-3-schedule.md)，做完并核对过，还没考试 |
| 4 喷塑外发建单 | 待填单价这一态，单价本人在卡片上填 | [第 4 段](2026-12-24-erp-assistant-step2a-4-tube.md)，做完并核对过，还没考试 |
| 5 批量卡 | 最多 20 条，逐条独立 | [第 5 段](2026-12-24-erp-assistant-step2a-5-batch.md)，做完并核对过，还没考试 |
| 6 待办卡 | 各岗位工作台里该本人办的事，只列只带路 | [第 6 段](2026-12-24-erp-assistant-step2a-6-todos.md)，做完，还没考试 |

## 以后再看

- “还没接单的都催一下”这种只说条件的，现在要先列给他看，他说“这些都催”才出卡。等考试和试用后看用户嫌不嫌多问一句，再定要不要让程序认几个固定条件、自己查名单。

每段做完停下，核对过再做下一段。上线前要再只读核对一次正式站的 `PRODUCTION_TASK_PMC_APPROVAL_ENABLED` 和 `FACTORY_WORK_ENABLED`，动正式站前先问用户。
