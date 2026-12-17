# 生产任务单

仅安装了生产任务工具的电脑可用。由本人在本机运行绑定程序，密码不进入对话。以下命令名用于 `python3 -B scripts/erp.py`，Windows 使用 `python`。

`task-draft` 会在 ERP 新建生产任务单。开启 PMC 审核时初始状态为草稿，关闭时为待核验。保存后按 ERP 查回的状态汇报。

- 先用 `whoami` 核对操作人。`find-task 完整单号` 按全号核对，`task 任务UUID` 查详情。只去掉 HT 与首位数字间的横线，保留数字后缀。同号有冲突先列差异，不重复建单。
- `task-options` 查业务员、跟单员、币种和单位。`find-product 文字 --page 1` 查成品并按返回结果翻完所有匹配页。`product 目录UUID` 查目录明细。多候选或信息有冲突时带原表格址问员工。新增主档、修改旧任务等操作由员工在 ERP 处理。
- 用户明确要求新建任务，且订单资料已核清后，才用 `reserve-number YYYY-MM-DD` 预留合同号，用实际下单日期。合同号和返回的 token 成对提交，不抄进聊天或共享文件。
- `task-draft --json-file -` 从标准输入读取新任务字段。需要图片时加 `--image 字段 文件`。只提交订单和产品行，不提交审核状态、BOM 内容或产品核对。取得新 ID 后立即用 `task 任务UUID` 回读产品行、交期和批次。未收到回执先查回。
- 需要继续导入 BOM 时，把已核对的任务号交给 BOM 专用 MCP。不要用任务工具写用料。

## 建单字段

保留原表的工作表名和单元格位置以便追问。跨合并格时确认覆盖的产品和颜色范围。同一数量不得把汇总行与明细行重复相加。

| 原表内容 | 创建任务的字段与处理 |
| --- | --- |
| 任务单号、客户订单号 | `task_number` 按上面的规则处理；有单独订单号才填 `order_number`，省略时 ERP 使用任务单号。手动任务不能绑定客户账户、公司或销售订单；如明确要求从已有销售订单生成，先走 ERP 的销售来源流程。 |
| 下单日期、交期、分批计划 | `order_date`、`delivery_date` 用 YYYY-MM-DD；交期不能早于下单日期。一次交货用 `delivery_method:"SINGLE"`，分批用 `"SPLIT"`，将各批数量、日期、备注填入 `delivery_batches[]` 的 `quantity`、`delivery_date`、`note`。分批数量合计应能和产品数量核对。 |
| 业务员、跟单员、返单、产前样、允许溢短装比例 | `salesperson_id`、非空数组 `follower_ids`、`is_repeat_order`、`preproduction_sample_required`、`order_tolerance_percent`。返单同步填 `order_source:"REPEAT"`，新单填 `"NEW"`。比例 3% 填 3，不确定是否返单或需要产前样时询问。 |
| 币种、含税、税率、运费、其他费用 | 普通手动建单接口接受人民币 CNY；任务和产品行用同一 `currency_id`、产品行 `exchange_rate:"1"`。外币原价不能直接填人民币单价。含税时 `includes_tax:true` 并填税率 `tax_rate`（3、5 或 7）；不含税用 `false` 和 `null`。运费 `freight_amount`、其他费用 `other_fee_amount`、行单价 `unit_price` 分别核对。原表空白时先找已确认口径，否则询问；不能借接口默认零代填。 |
| 每种产品／颜色、规格、下单数量、单位、单价 | 各填一个 `products[]`。生成不重复的行标识 `client_key`（如 p1）。数量 `quantity` 是正整数，单位 `unit_id` 使用 ERP 生产单位，关联成品/目录时须与其单位一致。价格是单价。自由填写行须有 `customer_product_name` 和 `customer_specification`。客户颜色可照写 `customer_color`；选 ERP 色卡时 `product_color_id` 和 `color_code` 要成对一致。 |
| 生产要求、包装要求、备注和勾选项 | 每条产品行至少有一项 `details[]`，每项必填 `detail_type`，按原表填写 `is_selected` 和 `description`。按 `data.detail_template` 映射时，用条目的 `type` 填 `detail_type`、`key` 填 `template_key`、`category` 填 `category_label`。每项的选用状态从原表勾选或明确要求得出。原表只有材料消耗、没有生产要求时，请用户补充。产品包装可写 `packaging_method`，原料/材质可写 `material`。 |
