# Muse 厂长接口 · 第一期

每个端点使用员工本人的 Bearer Token。读取简报需要 `assistant:factory:read` 和对应数据来源的读取权限。预览和建单还需要 `assistant:factory:act`，以及 ERP 的 `outsourcing.add_outsourcingorder` 或个人专用的 `assistant_api.create_powder_coating_plan`。后者只在 Muse 的管材喷塑总单预览和创建入口生效。每次请求重新检查员工、账号、绑定角色和操作的数据范围。

## 管材喷塑总单

与 ERP 的「新建管材喷塑外发」一致，确认只建委外总单。实际发货时才校验来源库区、整根换算、可发库存并占用数量。新单首次填写的加工单价可用于此次确认。接口不提供价格修改。

| 步骤 | 现有入口 | 校验 |
| --- | --- | --- |
| 定位产品和工艺 | `outsourcing.tube_selectors.visible_products / source_product` | 任务单号、有效排产、可见资源、喷塑工艺 |
| 预览 | `outsourcing.plan_services.preview_tube_plan` | 与建单共享部位、最新 BOM、工艺授权厂家、面积及重复总单检查，在编号、保存和通知之前返回 |
| 创建 | `outsourcing.plan_services.create_plan` | 原建单事务、请求锁、数据版本、幂等检查和 ERP 审计 |

## 连接与返回值

老板在本机使用 `http://127.0.0.1:8080/api/assistant/v1/`。厂长在 Muse 安全连接中填写正式接口前缀 `https://erp.cnhitree.com/api/assistant/v1/`，认证方式选 Bearer 并填写个人正式凭据。所有调用使用 `Authorization: Bearer <个人凭据>`。需要请求体时使用 `Content-Type: application/json`。

成功响应含 `generated_at`、`timezone`、`data`、`warnings` 和 `links`。时间按 ERP 时区解释，页面链接相对于 ERP 站点。不可读或无可靠来源的区块返回空值及原因。页面可将有权查询且无记录的空列表显示为零条。

| 方法与相对路径 | 入参 | data 中的结果 |
| --- | --- | --- |
| GET `/me` | 无 | 员工姓名、绑定角色、当前 ERP 角色、Token 权限及各业务动作的资源范围 |
| GET `/factory/daily-brief` | 无 | 总览、交付批次风险、缺料、到料和质检、外发、出勤与报工、待办、明日预告 |
| POST `/outsourcing/tube-powder-coating/preview` | 单张总单的计划内容，见下方示例 | 任务、产品、工艺、逐部位加工厂、支数、面积、喷塑颜色、计价单位、本次加工单价、日期、库存影响及有效 15 分钟的确认凭据 |
| POST `/outsourcing/tube-powder-coating` | `Idempotency-Key` 请求头，正文为原始 `order`、`confirmation`、`confirmed: true` | 首次创建返回 201，重复确认返回 200。回执包含总单号及 ERP 详情链接 |

每张总单提供任务单号。任务下有多个可加工产品时，增加 `schedule_product_id`。部位使用 `part_name` 或 `component_identity`，加工厂使用 `factory_name` 或 `factory_id`，同名时改用 ID。行数量为正整数支，单价精确到分，计价单位可选 `PIECE` 或 `SQUARE_METER`。平方米计价需要 BOM 中有有效的单支喷塑面积。允许逐行填 `expected_return_date` 和表头填 `remark`。总单确认后，发货、回货与撤销仍走 ERP 原有单据入口。

### 本机调用示例

以下 Python 3 示例读取个人凭据文件，按提示填本机真实任务和部位。先显示预览，输入“确认建单”后才提交。网络重试须重发相同正文及相同幂等键。请将凭据文件保存在本人私密目录。

```python
import json
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

base = "http://127.0.0.1:8080/api/assistant/v1"
secret = Path(input("个人凭据文件路径：")).expanduser().read_text().strip()
headers = {"Authorization": "Bearer " + secret, "Content-Type": "application/json"}

def call(path, body=None, **extra):
    payload = None if body is None else json.dumps(body).encode()
    req = Request(base + path, data=payload, headers={**headers, **extra})
    with urlopen(req, timeout=45) as response:
        return json.load(response)

print(call("/me")["data"]["employee"])
print(call("/factory/daily-brief")["data"]["overview"])
order = {
    "task_number": input("生产任务单号："),
    "planned_dispatch_date": input("计划发出日期 YYYY-MM-DD："),
    "expected_return_date": input("预计回货日期 YYYY-MM-DD："),
    "lines": [{
        "part_name": input("BOM 部位名称："),
        "factory_name": input("加工厂全名："),
        "quantity": int(input("计划外发多少支：")),
        "price_unit": "PIECE",
        "unit_price": input("本次每支加工单价："),
    }],
}
product = input("排产产品 ID（仅有一个可办理产品时可留空）：").strip()
if product:
    order["schedule_product_id"] = product
path = "/outsourcing/tube-powder-coating"
preview = call(path + "/preview", order)["data"]
proof = preview.pop("confirmation")
print(json.dumps(preview, ensure_ascii=False, indent=2))
if input("核实后输入“确认建单”：") == "确认建单":
    key = str(uuid.uuid4())
    receipt = call(path, {"order": order, "confirmation": proof, "confirmed": True},
                   **{"Idempotency-Key": key})
    print(receipt["data"], receipt["links"])
```

### 简报口径

- 今日计划按排产产品的成品计划入库日汇总，完成量按生产成品已确认入库统计。按单位分别计算完成率。
- 一次交货使用任务交期，按产品核对完工量。分批交货使用各批次日期与累计需交量，对照同单位成品入库量及交期前排产量，列出已到期未完成、可见排产不足的批次。混用不同单位或缺少交付批次时会提示。
- 缺料按有效来源的需求减厂内已领和委外已领。到料沿用采购跟踪的普通采购和包材来源。工厂账号只看到各模块实际授权的范围。
- 报工取车间报工台账。考勤取本企业的同步快照，按员工的企微绑定和车间范围与当日报工核对。`present_without_report` 是已打卡却没有报工的人员，`reported_with_zero_punches` 是已报工、考勤日报明确为零次打卡的人员。缺少当日考勤数据时，这两项和出勤数返回 `null`，原因见 `warnings`。待办只统计本人有权处理的事项。

### 错误与审计

| HTTP | 客户端处理 |
| --- | --- |
| 400 | 按 `error.field_errors` 或 `error.message` 补正单价、部位、加工厂、日期、幂等键或确认参数 |
| 401 | 检查凭据是否已吊销、绑定员工与角色是否仍生效 |
| 403 | 核对 Token 的操作权限、本人 ERP 动作权限及车间或工艺范围 |
| 404 | 来源资源不可见或原 ERP 建单入口尚未启用 |
| 409、412 | 资料、版本或预览状态已改变，重新预览。相同幂等键只用于原请求 |
| 429 | 按 `Retry-After` 稍后重试 |

访问日志记录端点、时间、员工、方法、状态和请求号。每笔创建有 ERP 原业务审计和一次 `ASSISTANT_PLAN_CREATED` 审计，可按单据 ID 核查确认人、前后值与来源。读取和预览只记访问日志。

### 管理员运维

在 backend 管理环境运行 `python manage.py assistant_token issue 员工编码 --can-act --output 私密新文件` 向在岗厂长签发。老板使用其实际角色附加 `--owner --role 岗位编码`，只读凭据省略 `--can-act`。文件只允许所有者读写。换发需显式加 `--rotate`，吊销使用 `python manage.py assistant_token revoke 员工编码`。范围和业务操作继续跟随 ERP 本人权限。

环境配置 `ASSISTANT_DELIVERY_RISK_DAYS` 默认 7，`ASSISTANT_SHOW_CUSTOMER_NAME` 默认 false，`ASSISTANT_RATE` 默认每分钟 60 次。限流使用共享配置缓存。第一期由 Muse 主动取简报。

简报中的物料缺口提供全量行数、涉及任务数和按任务交期排序的前 20 行。预计到货日按采购行与 BOM 来源行的实际关联取得。缺少可靠关联时留空。出勤对账只把企微明确返回零次打卡、同时已有报工的人员列为待核对。

`ASSISTANT_BRIEF_MORNING`、`ASSISTANT_BRIEF_EVENING` 与 `ASSISTANT_UNREPORTED_AFTER` 接受 ERP 时区的 HH:MM。未定时保持空白。Muse 从简报的 `reminder_policy` 读取这些参数。
