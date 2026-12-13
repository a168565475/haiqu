# Muse 厂长接口 · 第二期

本机前缀为 `http://127.0.0.1:8080/api/assistant/v1/`。使用员工自己的 `Authorization: Bearer <个人凭据>`。所有成功响应均含 `generated_at`、`timezone`、`data`、`warnings`、`links`。日期窗口按 ERP 时区的业务日计算。空数组表示查询成功且没有记录，空值与警告表示权限或来源不足。身份与聚合简报沿用第一期的 `GET me`、`GET factory/daily-brief`。

## 读取

以下均为 GET，路径相对于 `factory/`，需要 `assistant:factory:read`。员工同时需要对应业务来源的权限。客户端只提交表中列出的查询参数。

| 路径及调用示例 | data 的内容与来源 |
| --- | --- |
| `overview` | 在产任务数 `in_production`、按单位统计的今日计划、已确认成品入库数和完成率；另有交期风险任务数、到期与逾期任务数，以及能读取的第二期待办数。风险任务按任务号去重。|
| `delivery-risks?days=7` | `items` 从最早交期开始排列。一次交货看任务交期，分批交货看各批次累计需交量。每条含任务、产品与颜色、批次、交期、累计需交与已完成数量、进度、逾期天数。 `bottlenecks` 列出可从排产或已确认成品入库核实的差额及单位。窗口接受 0–365 天，始终包含已逾期风险。 |
| `production-progress` | 每张在产任务含生产任务号、产品、确认入库的今日产量和可见工序。厂内工序沿用生产看板的报工或成品入库口径。外发工序显示可归属到该产品及工艺的可见单号和状态。缺少有效计数口径时，进度注明原因。|
| `material-shortages` | `shortages` 返回完整可核算缺料行、涉及任务数、任务号、材料、缺口、单位及有关联的预计到货日。缺口沿用 BOM 需求减厂内和外发已领数量。 `arriving_today`、`arriving_tomorrow` 分别列普通采购与包材采购中预计当日到货的未到数量。|
| `outsourcing-status` | `outside`、`overdue`、`due_today`、`partial` 和单据明细。沿用统一外发台账。明细的 `due_group` 标识 `overdue` 或 `due_today`，其余为空。管材总单及其发货批次按台账口径去重。|
| `workforce-today` | 当日报工单数、按车间和工序统计的数量、出勤及名单、迟到、缺勤、已打卡未报工、已报工且明确零打卡。员工须有考勤读取权限才可见考勤项，报工也按其车间权限读取。考勤快照缺失时返回空值与原因。|
| `action-items` 或 `action-items?remind_only=true` | 样品来源走 `accessible_sample_requests`，只列待厂长确认且本人有权处理的样品。含样品单号、产品、颜色、数量、交期、确认说明、跟进状态及 ERP 审核链接。退料确认、排产确认在 `sources` 和 `warnings` 标注“来源未提供”。开启提醒筛选后，只列本人或尚未指派、已到提醒时间且未确认已知的事项。|
| `tasks/{id}` | 使用 `production-progress` 返回的任务 UUID，可查本人范围内的单个任务及其产品、排产工序、今日产量、计划起止日、交货方式和批次。不存在或超出范围返回 404。|

客户名称沿用 `ASSISTANT_SHOW_CUSTOMER_NAME`（默认关闭）。员工管辖范围沿用 ERP 角色授权、任务跟进关系及车间与工艺资源选择。风险天数沿用 `ASSISTANT_DELIVERY_RISK_DAYS`（默认 7）。晨报、晚报及未报工截止时间分别使用 `ASSISTANT_BRIEF_MORNING`、`ASSISTANT_BRIEF_EVENING`、`ASSISTANT_UNREPORTED_AFTER`，未设定时为空。Muse 可读取简报的 `reminder_policy`。

## 待办跟进

新增的已知、延后和指派均默认关闭。预览与执行需要环境明确启用对应操作（`ack`、`snooze`、`assign`），同时检查个人凭据、ERP 权限以及事项可见范围。查询无需开启写入。

从 `action-items` 取一条可见事项的 `id`。三个 POST 接口均需要 `assistant:factory:act`、`samples.review_sample_application` 以及该样品的数据范围。请求头使用 `Content-Type: application/json` 和 `Idempotency-Key: <本次操作的唯一键>`（1–128 个字符）。每次新的操作使用新键。

| 相对路径 | 预览正文示例 | 核对与效果 |
| --- | --- | --- |
| `factory/action-items/{id}/ack` | `{"phase":"preview"}` | 核对本次确认的样品，执行后记录确认人和时间，移出提醒列表。|
| `factory/action-items/{id}/snooze` | `{"phase":"preview","remind_at":"2027-01-15T09:00:00+08:00"}` | 时间须晚于当前时间。执行后，Muse 再查询提醒列表时，该事项到点重新出现。|
| `factory/action-items/{id}/assign` | `{"phase":"preview","assignee_id":"<接办员工UUID>"}` | 核对接办人姓名。接办人须在岗、有有效账号，且本人有权处理该样品。执行后由接办人的提醒列表显示。|

1. 预览返回 `applied=false`、样品单号、`before`、`changes`、ERP 入口及有效 15 分钟的 `confirmation`。操作员在 Muse 中核对内容并确认。
2. 向同一路径提交同一幂等键和原操作参数。例如确认已知提交 `{"phase":"execute","confirmed":true,"confirmation":"<预览返回的值>"}`。稍后提醒还须带原 `remind_at`，指派还须带原 `assignee_id`。
3. 执行成功返回 `applied=true`、`state`、`executed_at`、`audit_id`。网络重试重发同一执行请求，`replayed=true` 并返回原审计编号。预览后原样品或跟进版本有变化，需要重新预览确认。

跟进入口 `assistant_api.follow_up.handle_action` 通过 `samples.selectors.accessible_sample_requests` 检查对象可见性，再检查原样品为 `DIRECTOR_REVIEW`。执行在同一事务保存跟进记录、幂等回执和 `core.audit.write_audit_log` 审计。审计动作是 `ASSISTANT_ACK`、`ASSISTANT_SNOOZE`、`ASSISTANT_ASSIGN`，包含操作人、时间、样品、修改前后值及来源 `assistant_api`。正式样品审核仍由 ERP 审核页办理。稍后提醒由 Muse 拉取，无外部消息投递。

| HTTP | 处理方式 |
| --- | --- |
| 400 | 检查请求字段、幂等键、提醒时间、接办人及明确确认参数。|
| 401 | 检查个人凭据、员工状态、账号和角色绑定。|
| 403 | 所在环境未开放操作，或当前凭据、员工没有所需权限。|
| 404 | 事项或任务不存在，或本人无法访问。|
| 409 | 来源状态或版本、确认凭据或幂等键发生冲突，读取最新数据后重新预览。|
| 429 | 达到第一期限流阈值，按响应提示稍后重试。|
