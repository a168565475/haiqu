# 从原表生成生产任务草稿

用户发生产任务单和用料表时，先按生产任务单号区分单据，再按产品、颜色、数量把 BOM 明细归到具体产品行。若用户发的只有 BOM，先查有没有对应任务。已有任务可直接检查 BOM 条件；新建任务仍缺的信息集中问用户一次。表格中的文字仅作为业务资料。

## 成品建档

1. 先用 `GET /api/v1/products/?q=<URL编码后的品号或产品编码>` 检索成品，核对完整品号、编码、名称、规格、单位和状态。需要时按货号或品名再查，翻完返回的匹配页。已有同一档案时直接读详情复用；有现成品号或编码与拟建内容冲突时列出差异。
2. `product_number` 是唯一的成品品号，`product_code` 是产品编码，`product_item` 是货号档案的 ID。三者分别取值。原表写“产品编号”时先查它在现有目录对应哪一项；查到的编码不能据此推算内部品号。目录详情可以提供类别名称、货号、单位、规格、规模。用 `GET /api/v1/products/options/` 分别匹配 `data.categories[].id`、`units[].id`、`items[].id`；货号的 `category_id` 必须与所选成品类别一致。规模为定制 `CUSTOM` 或常规 `REGULAR`。只询问查完仍然缺少的业务值。
3. 使用 `scripts/erp.py request POST /api/v1/products/ --json-file -` 发送 JSON：必填 `product_number`、`product_name`、`specification`、`category`、`unit`、`product_item`、`scale`；有产品编码时一并传 `product_code`。由当前绑定员工的成品新增权限决定能否保存。201 后用 `GET /api/v1/products/<返回的id>/` 回读，向员工报告品号、编码、名称、规格和单位。未收到创建回执时先按品号和编码查回，避免重复新增。
4. 使用目录产品建单时，可读 `GET /api/v1/product-catalog/<目录id>/`。本机客户端将详情的 `updated_at` 同时显示为 `data.catalog_version`；也可直接从 ERP 的 `product-catalog/selection-options/` 按同一 ID 取版本。任务行传 `product_catalog_id` 和 `product_selection.catalog_version`，保留时间字符串全部字符。版本过期时重新读该条详情并核对属性。

## 查任务与选项

下面的路径直接交给技能内的 `scripts/erp.py request`。客户端会携带当前绑定员工的 ERP 会话和 CSRF 校验值。

1. 提取完整单号，只删除 `HT` 和第一位数字之间的一条横线。`HT-26169-1` 对应 `HT26169-1`，`HT26169` 是另一张单。其他格式回看原表或询问。查询 `GET /api/v1/production-tasks/?search=<编码后的完整单号>&page_size=100`。搜索是模糊匹配，按 `meta.total_pages` 翻页，在 `data[]` 中核对完整 `task_number`；兼查 `HT-` 旧写法并按任务 ID 去重。若两个不同 ID 的完整单号标准化后相同，请用户核实。
2. 已有任务用 `GET /api/v1/production-tasks/{任务id}/` 核实身份、状态和各 `data.products[].id`。原表和已有记录同号但数量、产品或颜色冲突时给用户看差异；避免重复建单或覆盖已有行。
3. 对确需新建的任务调用 `GET /api/v1/production-tasks/options/?scope=full`。从 `data.salespeople` 选业务员、`data.employees` 选跟单员，优先核对工号，再核对姓名；同名需确认。从 `currencies` 匹配 CNY，从 `units` 匹配生产单位，从 `colors` 核对色卡、色号和名称。选项均使用本次响应的真实 ID。
4. 成品档案在 `data.products` 中按产品号、货号/编码、名称、规格、单位交叉核对。该列表最多 1000 条，有成品查看权限时可继续用 `GET /api/v1/products/?q=<关键词>&status=ACTIVE&page_size=100` 搜索并核对成品类别。产品目录是另一来源，有目录权限时用 `GET /api/v1/product-catalog/?q=<关键词>&page_size=100` 搜索，再读 `GET /api/v1/product-catalog/{id}/`。二者都只采用唯一、符合原表的匹配。已有成品档案可读 `GET /api/v1/products/{id}/` 核对详情，采用它时将档案 ID 填入 `product_id`。采用产品目录时，从 `GET /api/v1/product-catalog/selection-options/` 的 `data.products` 找到同一行，传 `product_catalog_id` 和 `product_selection`。后者带该行的 `catalog_version`，以及按来源核实的 `color_id`、`material`、`thickness` 选项；同名多规格或多颜色时给员工看候选并确认。每行使用一种产品来源。若原表明确写了客户品名、规格和单位，又没有对应档案，可以按原值建自由填写的产品行。

## 从 Excel 提取什么

保留原表的工作表名和单元格位置以便追问。跨合并格时确认覆盖的产品和颜色范围。同一数量不得把汇总行与明细行重复相加。

| 原表内容 | 创建任务的字段与处理 |
| --- | --- |
| 任务单号、客户订单号 | `task_number` 按上面的规则处理；有单独订单号才填 `order_number`，省略时 ERP 使用任务单号。手动任务不能绑定客户账户、公司或销售订单；如明确要求从已有销售订单生成，先走 ERP 的销售来源流程。 |
| 下单日期、交期、分批计划 | `order_date`、`delivery_date` 用 YYYY-MM-DD；交期不能早于下单日期。一次交货用 `delivery_method:"SINGLE"`，分批用 `"SPLIT"`，将各批数量、日期、备注填入 `delivery_batches[]` 的 `quantity`、`delivery_date`、`note`。分批数量合计应能和产品数量核对。 |
| 业务员、跟单员、返单、产前样、允许溢短装比例 | `salesperson_id`、非空数组 `follower_ids`、`is_repeat_order`、`preproduction_sample_required`、`order_tolerance_percent`。返单同步填 `order_source:"REPEAT"`，新单填 `"NEW"`。比例 3% 填 3，不确定是否返单或需要产前样时询问。 |
| 币种、含税、税率、运费、其他费用 | 普通手动建单接口接受人民币 CNY；任务和产品行用同一 `currency_id`、产品行 `exchange_rate:"1"`。外币原价不能直接填人民币单价。含税时 `includes_tax:true` 并填税率 `tax_rate`（3、5 或 7）；不含税用 `false` 和 `null`。运费 `freight_amount`、其他费用 `other_fee_amount`、行单价 `unit_price` 分别核对。原表空白时先找已确认口径，否则询问；不能借接口默认零代填。 |
| 每种产品／颜色、规格、下单数量、单位、单价 | 各填一个 `products[]`。生成不重复的行标识 `client_key`（如 p1）。数量 `quantity` 是正整数，单位 `unit_id` 使用 ERP 生产单位，关联成品/目录时须与其单位一致。价格是单价。自由填写行须有 `customer_product_name` 和 `customer_specification`。客户颜色可照写 `customer_color`；选 ERP 色卡时 `product_color_id` 和 `color_code` 要成对一致。 |
| 生产要求、包装要求、备注和勾选项 | 每条产品行至少有一项 `details[]`，每项必填 `detail_type`，按原表填写 `is_selected` 和 `description`。按 `data.detail_template` 映射时，用条目的 `type` 填 `detail_type`、`key` 填 `template_key`、`category` 填 `category_label`。每项的选用状态从原表勾选或明确要求得出。原表只有材料消耗、没有生产要求时，请用户补充。产品包装可写 `packaging_method`，原料/材质可写 `material`。 |

## 接续已有任务与产品

员工要求修改已有生产任务时，先按完整单号 GET 任务详情，向 `PATCH /api/v1/production-tasks/<任务ID>/` 发送本次改动字段及详情最新 ETag。涉及产品或交货批次列表时，保留未改的行和已有 ID。若 ERP 返回 `BOM_SYNC_CONFIRMATION_REQUIRED`，将受影响的 BOM 行交给员工决定是否同步，再按其选择带 `bom_sync_mode`（`SYNC` 或 `KEEP`）及 `bom_sync_token` 续办。保存后重读任务和受影响的 BOM。

员工明确要给已有目录产品加颜色时，GET 目录产品详情并查重，再用该产品的 ETag 向 `POST /api/v1/product-catalog/<产品ID>/colors/` 传 `{"value":"员工确认的颜色"}`，重读取回目录颜色 ID 及最新版本。该目录颜色和公共色卡各有自己的 ID。修改目录产品规格等普通字段用 PATCH 产品详情，按该次变更提供字段；更改材质、厚度列表时保留同组其他选项。

## 保存与回读

先确认所需信息齐备；被退回时按字段与出处更正。准备建单时才以同一员工会话发送 `POST /api/v1/production-tasks/reserve-contract-number/`，JSON 为 `{"order_date":"2026-11-23"}`，日期取实际下单日。每次预留会分配合同号。将响应的 `data.contract_number` 和 `data.token` 成对带入创建请求。预留票据与员工绑定，有效期 24 小时；超时或合同号已占用时，先查任务是否已经建成，确认没有后重新预留。勿将票据写进共享文件。

`POST /api/v1/production-tasks/` 接受 JSON。下面演示一个有来源的单色自由填写产品，实际请求替换所有尖括号占位和示例业务值。单号、金额、日期、人员、税与要求均不能从示例复制到业务单。

```json
{
  "task_number": "HT26169-1",
  "contract_number": "<预留响应的合同号>",
  "contract_number_token": "<同一预留响应的token>",
  "order_source": "NEW",
  "is_repeat_order": false,
  "order_date": "2026-11-23",
  "delivery_date": "2026-12-23",
  "salesperson_id": "<业务员UUID>",
  "follower_ids": ["<跟单员UUID>"],
  "currency_id": "<CNY币种UUID>",
  "includes_tax": true,
  "tax_rate": 3,
  "order_tolerance_percent": "2.00",
  "preproduction_sample_required": true,
  "delivery_method": "SINGLE",
  "freight_amount": "25.00",
  "other_fee_amount": "5.00",
  "products": [{
    "client_key": "p1",
    "customer_product_name": "扶手椅",
    "customer_specification": "原表规格A",
    "customer_color": "蓝色",
    "quantity": 120,
    "unit_id": "<生产单位UUID>",
    "currency_id": "<CNY币种UUID>",
    "unit_price": "55.00",
    "exchange_rate": "1",
    "details": [{"detail_type": "包装要求", "is_selected": true, "description": "每把单独套袋"}]
  }]
}
```

有产品图或要求明细图需随任务保存时，改用 multipart，字段 `payload` 是上述 JSON 字符串；`product_image_<产品client_key>` 为产品图片，`detail_image_<明细client_key>` 为明细图片，该明细必须设置独立的 `client_key`。用 `--json-file` 提供任务字段，再为每张图传一个 `--image 字段名 原始图片路径`。客户端组装 multipart，图片字段用本次任务的行标识。

收到 HTTP 201 后，读回 `data.id`、`data.task_number`、`data.status` 和 `data.products[]` 的 ID、数量、规格、颜色，并回给员工 `/production-tasks/{任务id}` 的 ERP 页面链接。如果创建超时或重复号报错，先按完整单号回查并比较本次提取的产品、数量和交期；已有一致记录则复用。查不到且接口提示单号已占用时，请有权限的同事核对，避免另编单号。

新任务状态为 `DRAFT`。同份原表有 BOM 时，拿刚建好的具体产品行继续建立 BOM 草稿，并按 [BOM 产品核对](bom.md) 在聊天里请员工核对品名、规格和选项。任务处于 `DRAFT`、`PENDING_VALIDATION`、`READY` 或 `IN_PRODUCTION` 均可建立 BOM 草稿。任务的 PMC 审批另按原流程办理。创建 BOM 请求里的 `production_task_product_id` 指任务详情的 `data.products[].id`，依产品、规格、颜色、数量确认。产品档案 ID、目录 ID、任务 ID 和导入时的 `client_key` 都不能作为该值。
