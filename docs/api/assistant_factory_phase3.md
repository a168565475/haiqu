# Muse 厂长第三期 · 业务操作

## ERP 服务与验收边界

| 业务 | 原服务及校验点 |
| --- | --- |
| 管材喷塑总单 | outsourcing.plan_services 的 dispatch_plan、receive_plan、update_plan_quantity。发货复用 create_tube_order、confirm_tube_action，核对当前 BOM、厂家工艺、来源及整根换算。回货用 plan_receipt_preview 预览，每批实收登记在总单下，达到目标数量后自动完成。 |
| 打卡报工 | workshop_reporting.punch_reports 的 confirm_punch_group、confirm_punch_row，核对待核行、整组版本、可确认车间及原报工服务。|
| 生产任务 | production_tasks.services 的 submit_production_task、decide_production_order_by_pmc、start_production_order、set_production_task_paused、close_production_task、complete_production_order。沿用任务范围、PMC 开关、有效排产、最新已确认 BOM、订金放行原因及批次规则。|
| 排产 | production_scheduling.services 的 create_schedule、update_schedule、void_schedule，以及 completion 的 schedule_completion_preview、complete_schedule。校验来源、数量、工艺范围、版本和四项完成度。|
| 工价 | workshop_reporting.services 的 create_scheme、submit_scheme、approve_scheme。只允许新方案首次填写申报工价，核对工项、车间、自批和生效范围。|
| 派工 | workshop_reporting.employee_assignment_services 的 require_assignment_access、adjust_employee_assignments。单个员工、当前可派工工序、车间和版本。|
| 样品审核 | samples.application_services.review_application，核对样品来源范围、有效申请、待厂长确认状态及审核决定。|

业务操作使用独立测试库和测试凭据验证。正式站不自动启用新增写入。

## 调用方式

本机入口为 `http://127.0.0.1:8080/api/assistant/v1/`。以下 21 项都用 `POST factory/operations/{操作名}/{目标 UUID}`。请求头需要本人的 `Authorization: Bearer <token>`、`Content-Type: application/json` 和 `Idempotency-Key`（1–128 个字符）。预览和执行沿用同一个键。读权限、执行 scope 和 ERP 业务授权分别检查。

以暂停一张正在生产的任务为例。先向 `factory/operations/task-pause/{任务 UUID}` 提交以下 JSON。

```json
{"phase":"preview","parameters":{"reason":"设备检修"}}
```

响应包含 `generated_at`、`timezone`、`data`、`warnings` 和 `links`。`data.before` 显示原单，`parameters` 显示本次输入，`after` 和 `effect` 显示拟发生的变化，`applied` 为 false。此时业务数据、编号、执行审计及回执的写入数均为零。把预览展示给操作人，等本人确认后在同一路径提交第二次请求。

```json
{"phase":"execute","parameters":{"reason":"设备检修"},"confirmed":true,"confirmation":"<预览返回的 confirmation>"}
```

成功返回 HTTP 200。`data.applied` 为 true，`data.result` 给出本次实际状态或生成的单据 ID、编号，`audit_id` 指向操作审计，`executed_at` 为执行时间。丢失响应时原样重试，`replayed` 为 true，返回首次的回执和审计 ID。确认绑定员工、Token 签发批次、操作、对象、参数、幂等键及业务版本，首次执行期限为 15 分钟。原 ERP 的版本和库存校验在执行事务内再次运行。

## 操作与参数

下表中工艺、员工、库区、部位和单据行使用 UUID。日期为 `YYYY-MM-DD`。相同目标下的一组报工行、产品行或外发部位属于同一业务单据。

| 操作名 | 路径中的目标 | parameters | 执行结果及限制 |
| --- | --- | --- | --- |
| `tube-dispatch` | 喷塑总单 | `source_kind`、`actual_dispatch_date`、`lines[{component_identity,factory_id,quantity}]`，库存来源另填 `zone_id`，可填 `remark` | 每次产生一张发货批次。支持 `METAL`、`RAW_PIPE`、`PUBLIC_SEMI`。预览返回部位、数量、厂名、来源版本及库存换算。原料按整根换算，沿用总单加工单价。 |
| `tube-receive` | 喷塑总单 | `receipt_date`、`warehouse_id`、`lines[{order_line_id,received_quantity,zone_id}]`，可填 `remark` | 返回入库凭证 ID、编号和总单状态。累积实收逐个部位达到原 BOM 需求，总单自动完成。 |
| `tube-quantity` | 喷塑总单 | `lines[{order_line_id,quantity}]` | 需完整列出原部位。逐部位校验正整数及已发下限。只调整计划数量，可再次预览调整。 |
| `punch-group` | 生产任务 | `date`、`row_ids`，可填 `confirm_plan_completion` | 核对任务、日期及完整待核组。生成报工记录并关联原打卡行，返回报工清单。 |
| `punch-row` | 待核打卡行 | `{}` 或 `confirm_plan_completion` | 该日该任务有其他待核行时，ERP 要求改走整组确认。正数产生报工，零数只确认打卡。 |
| `task-submit` | 生产任务 | `{}` | 返回状态。在直接排产模式中，已待校验的任务按 ERP 原规则保持待校验。 |
| `task-pmc` | 生产任务 | `follower_ids`，至少一个在岗跟单员 | 按原审批规则确认并进入已接单。直接排产模式下返回 409。 |
| `task-start` | 生产任务 | 可填 `waiver_reason` | 已接单、已有有效排产、各产品最新 BOM 均为 VERIFIED。要求订金且未到账时必须给出放行原因。 |
| `task-pause`、`task-resume` | 生产任务 | `reason` | 暂停后可用恢复操作回到原状态。 |
| `task-finish` | 生产任务 | 普通任务填 `reason`；关联销售订单的任务按 ERP 填 `actual_quantity`、`actual_good_quantity`，异常完结须有原因 | 校验已排产覆盖、生产批次和实绩后完结。 |
| `task-cancel` | 生产任务 | `reason` | 按任务状态机取消，保留原单。 |
| `schedule-create` | 生产任务 | `items`，可填 `planned_start_date`、`planned_end_date`、`waiver_reason` | 创建一张排产并按 ERP 规则使任务进入生产中。同样校验整单 BOM 和订金放行。 |
| `schedule-update` | 排产单 | `items`，可填起止日期 | 保存整张排产，预览对照原产品行和拟保存明细。 |
| `schedule-void` | 排产单 | `reason` | 作废排产，按原排产审计恢复适用的任务状态。 |
| `schedule-complete` | 排产单 | `reason` | 物料、金工、车缝、装配的四项进度均达 100% 才能完结生产任务。 |
| `wage-create` | 任务产品行 | `workshop_id`、`craft_ids`、`lines`，按原工艺填写 `schedule_product_id`、`operation_product_name`，可填 `remark` | 建一份单产品新工价草稿，首次填写申报工价。返回新方案 ID 和编号。 |
| `wage-submit` | 单份新工价方案 | 可填 `comment` | 送审，保存提交人及状态。 |
| `wage-approve` | 单份新工价方案 | 可填 `effective_from`、`effective_to`、`comment` | 创建人和本次送审人均不得自批。生效日默认采用 ERP 的业务日。调整已有价格的变更版本留在 ERP 原流程。 |
| `assignment-adjust` | 受派员工 | `category` 和 `add` 或 `remove`。一项含 `schedule_product_id`、`work_item_id`，装配新增另填 `production_line` | 按授权车间及在岗员工核验，只调整当前可派的一道工序。可按同一流程再次调整。 |
| `sample-review` | 样品申请 | `decision` 为 `approve` 或 `return`，`note` 为审核意见 | 仅处理待厂长确认的可见申请。退回必须填意见。 |

排产的每个 `items` 元素填写 `product_line_id`、`planned_quantity`、`craft_ids`、`material_inbound_date`、`metal_return_date`、`sewing_return_date`、`finished_inbound_date`。遗漏既有产品行会影响整单，调用前应核对预览中的原明细。

工价的每行填写 `craft_id`、`operation_id`、`display_name`、`declared_price`。原工艺使用 BOM 时填写 `bom_line_id` 或 `bom_line_ids`，可按工项填写 `counting_mode`、`production_description`、`status`、`note`。既有工价、外发加工价格、客户报价及财务金额都没有修改入口。

## 错误与开放范围

| HTTP 状态 | 处理方式 |
| --- | --- |
| 400 | 查看 `error.message` 和 `error.field_errors`，补充或更正业务输入后另行预览。 |
| 401 | 缺少有效本人凭据，或 Token、员工或角色绑定已经失效。 |
| 403 | 缺执行 scope、环境开关、ERP 动作或车间授权，或本人试图批准自己的工价。 |
| 404 | 单据不存在、对象类型不适用，或对象在可见范围外。 |
| 409、412 | 状态不允许、版本冲突、确认超时、幂等键已使用或依据变化。刷新单据后重新预览确认。 |
| 429 | 已达限流阈值，按 `Retry-After` 等待后重试。 |

`ASSISTANT_FACTORY_WRITE_OPERATIONS` 接受以逗号分隔的操作名，省略或留空时所有环境均关闭新增操作，预览和执行均受限制。`*` 包含本期的 21 项及二期的三项跟进操作。开关始终叠加本人 ERP 权限。审计事件 `MUSE_FACTORY_OPERATION` 可按员工、目标、操作或回执的 `audit_id` 查询。
