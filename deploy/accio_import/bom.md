# 从 Excel 建立 BOM 草稿

下面的路径由 `scripts/erp.py request` 通过 HTTPS 发送。客户端携带已绑定员工的会话和 CSRF 校验值。一次创建对应一个生产任务产品行，一张工作簿可能对应多行。以下参数中的尖括号表示运行时替换项。

## 从表中提取什么

先读全工作簿，包括隐藏行列、合并表头和公式结果。对每个产品记录完整生产任务单号、产品编码或客户货号、品名、规格、颜色、订单数量及其单位。单号 `HT-26169-1` 取 `HT26169-1`，保留数字后缀。对每条用料记录工作表、行号、所属产品、材料分区、编码、品名、规格、材质、颜色、单位及有明确口径的用量。区分单件用量、整单总量、损耗、采购量和包装数。对账时分开统计用料行、表头、说明及合计，避免把同一行计两次。空值保留为空；看不清的单位、产品归属或公式，用工作表名和单元格位置向员工提问。

## 原表逐行核对

保留每一条用料的来源工作表、行号、合并范围和原文。先标记所属类别，再匹配档案。员工只要求学习或预览时，到核对清单为止。

- **管材**。分开读单支切割长度（毫米）、每件成品用几支、每根原管切几支。在管材行里，原长旁连续的“切｜正整数｜支”也表示每根切割支数；读相邻单元格和公式验证含义，随表布局定位。结构化写入用 `length_value`、`unit_consumption` 和 `tube_cut_piece_count`。另列原管长度、采购根数和余量；原表带余量的采购公式可能有小数。把每根切割数逐行与预览和回读比较：凡原表有值而 ERP 对应字段为空或不一致，指出行号和原值，保留待处理；同时列出受影响的采购根数、米数等。管材清单内的塑粉按行上的面积/重量标签和单位另读。
- **五金、塑料、包材和辅料**。按行读取分类栏、该行所在的纵向合并块、品名和用途。“配件清单”或一个跨多类别的大标题只作定位。塑料件、包材的标签可能写在表头叫“材质”的列。类别明确时按该类查库存原料及分区候选。先用品名检索，再对照完整规格、材质、颜色、类别、单位、仓库和用途。组合关键词无结果时，缩短关键词复查；多格规格按表头拼全，例如铆钉的直径符号、直径、长度。包材仍区分箱型；同为塑料材质可以有不同用途。水洗标以当前表范围和档案为准。前座底下织带、魔术贴按已确认用途进辅料；魔术贴的勾面和毛面分别核对。在回执里明确区分“类别待确认”和“类别已定、档案待选”。零候选、多候选、属性冲突，给员工列出原值和差异再决定，保留全部原始行。
- **部位、裁片和来源料**。面辅料清单里，纵向合并的配件名称可表示椅面、扶手、外袋等部位。按该范围归属，用同一行的裁片名称拆出名称和裁剪规格（保留不规则尺寸、斜线、单位），另取裁片量。面料的规格、材质、门幅、色卡/色号、计量单位分别保留。例如 `300*300D／PE/1.5M门幅/永前色卡2026-F/23#灰` 表示规格 `300*300D`、材质 `PE`、门幅 `1.5 m` 和对应的色卡色号；原材料用量栏的 `M` 表示米。部位和裁片放“裁剪明细”，用 `SEWN_PART`、`CUT_PIECE`、`parent_part_id` 或 `parent_part_client_key` 关联；裁片保留自己的 `specification`，并指向同张 BOM 的来源面料或辅料行。只有数量口径明确时填每件成品有几个部位（`parts_per_product`）、每个部位有几片（`pieces_per_part`）。同区可混入织带、扣件等，保留使用部位和用量，按实际材料归类；仅凭裁片量一栏有数不能判成裁片。
- **合计和待问**。一个合并材料块可供多个裁片；只在该合并范围内共享原料信息，单采购量和总采购量每块各计一次。表尾汇总用于对账。缺裁片量、规格残缺、匹配冲突或 ERP 无法表达的用量，逐行列“位置、原表值、待核点”，有原值的先展示。比较原表与预览在每行的类别、关键量及关联，不能以行数相同或请求成功代替核对。

## 找到任务和产品行

1. `GET /api/v1/boms/options/?task_q=<完整任务单号>`。从 `data.production_task_products` 里按完整 `task_number` 精确核对，再核对产品、规格、颜色、`order_quantity` 和 `unit_name`。保存选项的 `id` 作为 `production_task_product_id`；它表示该任务的产品行。产品主档 ID、生产任务 ID 和这个 ID 各自不同。
2. 选项显示当前员工可见、符合建 BOM 条件且尚无 BOM 的产品行。选项为空时，到生产任务接口按完整单号查状态与产品行，并查已有 BOM。任务处于草稿 `DRAFT`、待校验 `PENDING_VALIDATION`、已接单 `READY` 或生产中 `IN_PRODUCTION` 时均可建立 BOM 草稿。刚从同一份表建好任务即继续准备 BOM，任务的 PMC 审批仍按原流程办理。
3. 以 `GET /api/v1/boms/?q=<完整任务单号>&page=1&page_size=100` 核对已存在的 BOM。搜索可能返回其他相近单号，按 `data[].production_task_number` 精确核对，必要时按 `meta.total_pages` 翻页。对候选 `GET /api/v1/boms/<BOM的id>/`，用 `data.production_task_product_id` 确认具体产品行。已有版本时，已有本次回执的就读回同一条；无法区分重发、更正或另建版本时，带上现有单号询问。服务端每次成功创建都会生成一个版本，同一份文件可重复创建。多人处理同一产品行时由一人提交。

## 在聊天里完成 ERP 的“核对产品信息”

模板导入、空白草稿和继续处理已有草稿都走这一步。拿到 BOM ID 后立即 `GET /api/v1/boms/<id>/`，记下 `etag`，逐项比较 Excel、当前任务产品行、BOM 的产品快照。

1. 看 `data.product_information_confirmed`。为 `true` 且与原表相符，沿用 ERP 的核对记录，继续处理材料。为 `false` 时，即使只查到一个候选，也将完整任务单号、BOM 单号、原表品名与货号、ERP 候选的类别、品名、货号、编码、规格、单位、颜色和材质发给员工。标清实际差异及拟手填的值，要求员工回复所选产品或更正项。多个产品按任务产品行编号，可一次确认。之前说的“导入”只触发建单，首次核对以员工看过具体产品后的回复为准。
2. 使用与产品核对弹窗相同的 `GET /api/v1/product-catalog/selection-options/`。按 `data.categories`、`names`、`products`、`units` 找真实关联。用具体产品的 `id`、`catalog_version`、`colors[].id/value`、`materials` 和 `thicknesses` 核对。也可先按货号、产品编码或名称查 `GET /api/v1/product-catalog/?q=<关键词>&page_size=100` 并翻页，再读 `GET /api/v1/product-catalog/<目录产品id>/`。看到同名多规格、单位不一致或客户货号指向多个产品时，列出能区分它们的字段让员工选。
3. 得到回复后按下表组装 JSON，用 `scripts/erp.py request POST /api/v1/boms/<id>/confirm-product/ --json-file <请求文件> --if-match <本张BOM的etag>` 保存本次产品核对。`--if-match` 实际参数须保留 ETag 自带的双引号，产品选项的 `catalog_version` 则按原字符串填在 JSON 中。

| 员工确认的产品来源 | 请求体中的字段 |
| --- | --- |
| 现有产品目录记录，所选属性已维护 | `{"product_catalog_id":"<目录产品id>","product_selection":{"catalog_version":"<选项版本>","color_id":"<本产品颜色id>","material":"<所选材质>","thickness":"<所选壁厚>"}}`。仅传适用选项；同一属性有多个候选时使用员工确认的值。 |
| 新产品，或现有目录产品要填新的颜色、材质等逐项信息 | 传 `product_catalog_id` 与 `product_selection.draft`。已有目录产品填其 ID，并在 `product_selection` 中带该行的 `catalog_version`；新产品填 `product_catalog_id: null`。草稿的八个文本字段是 `category_name`、`name`、`item_number`、`specification`、`product_code`、`unit_name`、`color_name`、`material`。`draft.sources` 用同样八个键逐项标记选自 ERP 的 `selected` 或照员工确认值手填的 `typed`。选中的类别、品名、单位、颜色分别带 `category_id`、`name_id`、`unit_id`、`color_id`，手填的对应 ID 留空。所选品名须属该类别，所选颜色须属该目录产品。新产品先补齐类别、品名、货号、规格、产品编码和单位。修改已有产品的货号、规格或编码会改变产品身份，先请员工选对档案或确认为新产品。新产品在最终确认 BOM 时由 ERP 按权限复用或建档。 |
| 已关联的旧成品档案及 ERP 色卡 | 查 `GET /api/v1/products/?q=<品号或名称>&status=ACTIVE` 及 `GET /api/v1/products/<成品id>/`，用 `GET /api/v1/production-tasks/options/?scope=full` 的 `data.colors` 按色卡、名称和色号核对。传 `{"product_id":"<旧成品id>","product_color_id":"<色卡颜色id>","color_code":"<该颜色的色号>"}`。需更新材质才传 `material`。目录产品的颜色 ID 与旧档的色卡颜色 ID 各有来源。 |

4. 成功应为 HTTP 200 且 `data.product_information_confirmed=true`。检查返回的产品快照与员工所选一致，用返回的新 `etag` 做后续材料保存。不重复提交已核对的同一产品。即使显示已核对，也须把 BOM 快照及实际关联档案的完整编码、品名与原表及员工明确的产品编码逐项比对。任务行还没有档案关联时，直接用 BOM 的 `product_catalog_id` 或 `product_master_id` 查回档案核实。若不一致，列出“当前 BOM 编码／品名”和“本次目标编码／品名”，按产品行请员工选；只写着“已核对”不能算匹配。员工明确更正可编辑的 `PENDING_CONFIRMATION` 草稿后，重读同一 BOM 的版本，按第 3 步传入新选择，再 GET 同一 BOM，对照档案 ID、`product_code_snapshot` 和 `product_name_snapshot`，全部符合后再继续材料。已正式确认的 `VERIFIED` 单据只回报状态，另行确认变更要求。
5. 员工晚些回复、请求超时、收到 412（BOM 已变化）或 428（缺少版本）时，先重读原 BOM；若已按所选产品保存就继续。如当前产品、材料或候选已改变，先核对差异再续办。接口提示目录版本变化或选项失效时重新取选项。403 表示需该账号具备对应 ERP 权限。回执分别说明“产品已核对”“材料草稿已保存”。最终“确认 BOM”涉及正式建档及依来源首次回写，留给原有业务确认流程。

## ERP 支持的 Excel 模板

原件预览后先按上节核对。遇到混排被折叠成大类、裁片未分部位、或原表关键值未进入业务字段时，向员工展示差异。已明确的行可按下文结构化准备；待确认行保留在本次清单，员工决定后再提交涉及的 BOM。已有 BOM 复用其 ID；采用全量明细更新时带回需保留的已有行。换用结构化路径时在回执说明原文件的留存位置。

1. `POST /api/v1/boms/preview-import/`，用 `multipart/form-data` 发送 `production_task_product_id` 及 `workbook`（Excel 文件的原始字节和原文件名）。此步可先试模板兼容性。解析器需要至少两个工作表，优先读第二张，再找其他可识别的表；表头需有生产单号、产品编号、产品名称及产品数量或订单数量。既有模板的型材、配件或面料分区标题后面有“序号”表头。
2. 核对返回的 `data.sheet_name`、`metadata`、`line_count`、`sections`、`identity_errors`、`identity_warnings`、`quantity`。逐个核对来源编号和完整数字后缀。预览可能只返回一部分明细，`has_more_preview_rows` 为真时须结合原表行清单和写后详情核对。若跳过了其他产品的工作表或用料行，按下面的结构化路径处理对应产品。若 `identity_errors` 非空或数量存在矛盾，先厘清。原表与任务产品仅名称不同时，`identity_warnings` 给出原表名和所选任务产品名。如任务内有多个可能的产品行，列出规格、颜色、编号和行号，让员工指明对应行后再创建。产品行已明确时保留原件，带着名称差异在聊天里核对产品。需要数量差异说明时使用员工明确给出的原因。
3. `POST /api/v1/boms/`，沿用上一步的同一产品行和同一文件，再加表单字段 `creation_method=IMPORT`，有具体原因时加 `quantity_difference_reason`。收到 HTTP 201 后读取 `data.id`、`data.bom_number`、`data.status` 和响应的 `ETag`。ERP 已将原文件及解析出的材料明细存入该 BOM。名称差异保存在 `data.source_metadata.product_name_warning`，据此把原表品名和 ERP 品名列到回执。立即按“核对产品信息”处理同一张单，再逐行读回材料身份和用量。等待员工选产品时说明“已存草稿，产品待核对”。

## 不同排版的 Excel

先在 Accio 中提取和匹配，建立空白草稿后先核对产品，再向同一条 BOM 保存材料。

### 查已有原料

- 库存物料档案用 `GET /api/v1/raw-materials/?item_type=MATERIAL&q=<原料名称或规格关键词>&page_size=100` 搜索，按 `meta.total_pages` 翻页。用实际返回的 `material_name`、`category_name`、`specification`、`material`、`color_name`、`unit_name` 和 `warehouse_name` 核对。采用这条库存档案作为 BOM 用料来源时，将其 `id` 传入 `source_inventory_material_id`。档案里的仓库是归属信息，实际库存余额需以库存业务查询为准。

- 管材、五金、塑料、面料、包材、裁剪也可分别从 `GET /api/v1/boms/{pipe-materials|hardware-materials|plastic-materials|fabric-materials|packaging-materials|semi-finished-materials}/?q=<名称或规格关键词>` 查询分区候选；花括号内每次选一个入口。单独查库存半成品时，按名称或规格检索，核对类别、规格、材质、颜色、单位和仓库。如需核对辅料，可用 `GET /api/v1/boms/editor-reference-options/` 读取 `data.auxiliary_products` 的品名与所关联的规格、颜色、材质选项。对库存原料，根据原表核对类别、名称、完整规格、材质、颜色、单位和归属仓库；候选未带齐时，读原料详情再引用。
- 为每个产品准备完整七个分区，空分区的 `lines` 留空。明细必填 `part_name`。通用字段包括 `specification`、`material`、`unit`、`unit_consumption`（单件用量）、`total_consumption`（整单用量）、`notes`。库存物料可用 `source_inventory_material_id`。各分区字段不同，五金颜色字段为 `hardware_color`。裁剪行的用量、套数和关联面料有单独的计算规则，按本单实际结构填写；不把裁剪行的派生单耗、总耗写成普通材料字段。分区专用字段先查[网页录入与接口对照](source.md)及同类 BOM 的详情，沿用网页实际发送的请求，按写接口的字段错误修正。当前正式账号查询通用 OPTIONS 元数据会返回 403；判断能否录入，以相应业务接口的权限和回执为准。
- 原件追溯有区别。下面的 `BLANK` 加结构化明细路径不会把非标 Excel 自动存为 BOM 原件。保留员工提交的原文件，并在聊天回执写明文件名、工作表、采用行范围和对应 BOM；如用户要求 ERP 内归档，不把聊天里的附件当作已归档。

### 库存档案建档

1. 清单记录来源工作表和行号、名称、完整规格、材质、颜色、类别、计量单位及仓库。用简短品名或规格关键词查现有档案，按类型传 `item_type=MATERIAL` 或 `item_type=SEMI_FINISHED`，可传 `category_id` 及 `page_size` 并按 `meta.total_pages` 翻页。查询值按 URL 编码。多种颜色、箱型、面料门幅或魔术贴毛面/勾面要分别核实。完整信息唯一吻合时复用该 ID。有多个候选或关键属性不足时，用原表行号列出候选和差异，请员工确认。管材行的零件名称和每件切长属于 BOM 用料信息；按原管本身核实是否可复用同一原料。
2. 用 `GET /api/v1/raw-materials/options/` 取 `data.categories[]` 中与当前档案类型一致的类别 ID、`units[].id`、适用的 `colors[].id` 和 `warehouses[]`。颜色可按色卡、色号和色名核对；需要指定却找不到对应颜色时，保留原表文字向员工核对。仓库号和仓库名从同一个有效选项成对取值。
3. 得到员工的建档要求后，用 `scripts/erp.py request POST /api/v1/raw-materials/ --json-file -` 每次提交一条 JSON。提交 `item_type`（原料为 `MATERIAL`，库存半成品为 `SEMI_FINISHED`）、`category`、`material_name`、`specification`、`unit`、`warehouse_number` 和 `warehouse_name`。类别和单位传上一步的 UUID。已知材质填 `material`，颜色填 `color` UUID。包材可另填 `is_packaging_auxiliary` 和选项中的 `box_shape`。完整规格保留外径、壁厚、门幅、尺寸等区别，并按[原料规格写入](#原料规格写入)同步填写适用的结构化属性。两种档案均省略品号，以返回的档案 ID 续办。
4. 创建成功返回 201，取 ERP 返回的 UUID（`data.id`），立即 `GET /api/v1/raw-materials/<id>/`，按同一条记录核对名称、类别、完整规格、材质、颜色、单位和仓库。正式权限由 ERP 检查（新增需要 `products.add_rawmaterialinformation`，查询需要相应查看权限）。400 按具体错误字段处理。创建请求中断时，已知 ID 就读回该档案，否则按第 1 步查回并核对属性。结果仍不确定时请员工确认，避免重建。多条清单记录每行对应的已有、新建或待补档案及 ID，接续只处理剩余行。
5. 员工同时要求保存 BOM 时，把核实后的 `id` 填在对应库存原料行的 `source_inventory_material_id`，按下节用当前 BOM 的 ETag 预览、保存并回读。库存类别须符合 BOM 的目标分区（管材、五金、塑料件、辅料、面料、包材）。裁片与车缝部位仍引用同一 BOM 的原料行及部位关系。逐条建库存原料与保存一张 BOM 是独立操作，某步失败时按原表行号回报已核实的档案 ID 和待处理行。

### 原料规格写入

1. 先用原表行号、材料类别、完整规格和单位核对候选。管材传 `diameter`（圆管外径或方矩管截面，毫米）、`thickness`（壁厚，毫米）、`length`（整支原管长度，毫米）；面料及适用的面辅料传 `width`（门幅，米）、`gram_weight_gsm`（克重，g/m²）。保留原表写法；圆管列的 Φ10、Ø10、Ф10、o10 或 O10 在单位已确定为毫米时写 `"diameter":"10"`。150 厘米门幅换算为 `"1.5"`，6 米原管传 `"6000mm"`。原表有整支原管长时，在 BOM 管材行另传 `source_raw_bar_length_m`（米，如 6），切长传 `length_value`（毫米），每支原管的切割支数传 `tube_cut_piece_count`。这三个数各自从原表或员工答复中取值。规格中的 300D 是纱线规格。只把明确的面料平方米克重写入 `gram_weight_gsm`；`weight_kg` 表示单重。单位无法确定时先收值。
2. 按[补问资料](SKILL.md#补问资料)集中收集同一材料缺少或有冲突的值，标明单位。

   原表值、单位、目标档案都明确时可直接采用。共享档案已有不同值时，先展示目标档案 ID、原值和拟写值，请员工判断应改当前档案还是另选规格。用户给出修改决定后续写。跳过、取消或答复为空的项保留待核，保留原值。
3. 新档案通过 `POST /api/v1/raw-materials/` 随建档资料提交规格。补已有档案先 `GET /api/v1/raw-materials/<档案ID>/`，再 `PATCH` 同一地址，带该详情最新 `ETag` 到 `--if-match`，JSON 只含本次补的属性。管材示例 `{"diameter":"19","thickness":"0.7","length":"6000mm"}`；面料示例 `{"width":"1.5","gram_weight_gsm":180}`。每次写完 GET 同一 ID，逐个核对写入值；历史档案在非适用字段可能返回 `"/"`，把它视为无值；本次请求省略这些无关字段。412 时重新读取和比对并发更改。
4. 在对应 BOM 分区写 `source_inventory_material_id`，预览、保存后 GET BOM 明细，核对该行的档案 ID、`inventory_specification_attributes` 和用量。续存已经有规格快照的旧行时，若本次确需采用刚确认的新规格，保留 BOM 行 `id` 和原库存档案 ID，预览与 PATCH 都给该行加 `refresh_inventory_specification:true`。其余行沿用原快照。
5. 如果 BOM 行采用材料目录 `material_catalog_id + material_selection`，先 `GET /api/v1/material-catalog/?category=<类别键>&q=<品名>` 和对应的 `GET /api/v1/material-catalog/<品名ID>/`。模板见 `GET /api/v1/material-catalog/options/`，公共选项见 `GET /api/v1/material-catalog/public-options/?category_key=...&template_key=...&scope=BASE`。若整个品名缺失且员工已要求新增品名，按选项确认类别和模板，`POST /api/v1/material-catalog/` 提交 `name`、`category_key`、`template_key`，取回新 ID 和 ETag。原目录规格已有在用候选而本单需要另一种，新增本单规格候选可保留其余单据的原选项。仅在员工要给此品名补候选时，带品名详情的最新 ETag，向 `POST /api/v1/material-catalog/<品名ID>/values/` 传 `{"scope":"BASE","field_key":"width","value":"1.5"}` 等具体值。多个属性每次沿用写入回执的最新 ETag。管材目录的直径/截面键是 `section_size`，须用当前品名形状值的 `parent_id`；壁厚和原管长用 `thickness`、`length`。面料目录用 `width`、`gram_weight`。目录可用单位需要补充时，同样带 ETag 向 `.../units/` 传 `scope` 和已核实的 `unit_id`。BOM 行的 `part_name` 取所选品名，按实际用量传 `unit_consumption`。读回品名详情，按选定属性组装 `material_selection`，带 `catalog_version`（详情的 `updated_at`）、`scope:"BASE"`、`processing_state:"RAW"`、选定的 `attributes` 及 `unit_id`。库存档案的属性写入口用步骤 3；正常库存建档和选档无需写共享品名目录。

### 同款面料有多个颜色

用“品名→规格”选择目录面料时，读取该品名详情的 `data.values[]`，按 `scope=BASE`、`field_key=color` 和可选状态匹配当前原表行。**一行一份颜色选择**。把所选项的 `value` 写入 `material_selection.attributes.color`，把同一项的 `product_color_id`、`color_card`、`color_code`、`color_name` 放在该行的 `material_selection` 中。目录选项自身的 `id` 与 `product_color_id` 用途不同。旧文字色项没有公共色卡 ID 时按返回值处理；空色号或原有的 `/` 按原值保留。库存档案选料沿用该库存档案 ID 及其颜色。

预览或保存返回颜色不符时，将 ERP 指出的「面料类第 N 行」对应到本次提交顺序和原表坐标，重新读取该品名的候选，只更正出错行，再带最新 ETag 提交完整草稿。如果 ERP 只返回颜色字段，按提交的各行色卡组合排查。成功后核对每一行的 `material_selection_snapshot` 以及颜色与原表的对应关系。

确需维护共享色卡时才更新对应字典。普通产品色卡用 `/api/v1/reference-data/product-colors/`（色卡 `color_card`、色号 `color_code`、颜色名 `color_name`）；辅料色用 `accessory-colors/`（`product_name` 为该辅料品名 UUID，可从 BOM 编辑选项的 `data.auxiliary_products` 核实，另传 `color_name`）；喷塑色用 `tube-coating-colors/`（`color_name`）。三者均在 `/api/v1/reference-data/` 下，先 GET 查重，新增 POST 集合，改一条时 GET 详情并用其 ETag PATCH 同一详情。若公共色卡已有、该面料品名还缺这个选项，员工确认要增加后，用该品名详情的 ETag 调用 `POST /api/v1/material-catalog/<品名ID>/values/`。传 `scope:"BASE"`、`field_key:"color"`、对应的 `value` 及同一公共色卡的 ID（`product_color_id`）、色卡、色号、颜色名。随后重读品名详情，以新版本和返回的候选选色。

### 管材与铆钉单重

先核实原表行、规格、单位和重量对应的实物。查已选库存档案的 `unit_name`、`weight_kg`，用已知的对应重量；原表和档案值冲突时说明两者并请员工选用。单重可来自实测、已选档案或 ERP 计算。对员工说明采用哪一种。

| 重量对应的实物 | 写入和回读 |
| --- | --- |
| 库存档案一个计量单位 | 员工要建档或更新档案时，`POST /api/v1/raw-materials/` 或用详情最新 ETag `PATCH /api/v1/raw-materials/<id>/`，传 `weight_kg`（公斤，正数，最多 8 位小数），再 GET 核对。档案按根时是 kg/整根，按个时是 kg/个。按公斤计量的档案不能提供每颗或每根重量。单次 BOM 的理论值只存该 BOM。 |
| 管材切下的一段 | 本 BOM 的 `purchase_unit_weight_kg`（kg/切段），读回同时核对 `tube_unit_weight_kg`。 |
| 整根原管 | 本 BOM 的 `long_material_unit_weight_kg`（kg/整根），整单长料总重由 ERP 根据建议采购根数计算。 |
| 铆钉一颗 | 本 BOM 五金行的 `unit_material_weight_kg`（kg/颗）。原表或称量是 g/颗时除以 1000，如 4.8 g/颗写 `"0.0048"`。自动预览返回的公斤数保留到 8 位小数；五金 BOM 手填校验有效数字，保留原表换算精度，库存档案另限 8 位。布料的 `gram_weight_gsm` 另按 g/m² 录入。 |

五金用料随 BOM 建新档时，核实过的档案单重也可传在行内 `pending_raw_material.weight_kg`，在保存预览的 `new_materials` 中核对。已有同规格档案单重不一致时，向员工展示两个值；员工确认修改共享档案后才用其详情 ETag 更新并重新预览。档案原来填有单重时，省略 `weight_kg` 会保留原值；显式空字符串会清掉它。

**管材。** 规格齐全且当前形状和用料适用 ERP 配置的公式时，向 `POST /api/v1/boms/tube-calculation-preview/` 传 `tube_shape`、`tube_diameter`（外径或截面，mm）、`tube_thickness`（mm）、`length_value`（切长，mm），并带原表已知的 `tube_cut_piece_count`（每根切几段）、`source_raw_bar_length_m`（原管长，m）。用返回的喷塑面积、切段单重、整根单重核对原表。自动模式在该管材行提交 `recalculate_tube_metrics:true`、`expected_tube_formula_version` 取同次预览的 `formula_version`。公式版本冲突时重新预览和核对。

有实测值时可用 `manual_tube_metrics:true`：必须同时提交 `coating_unit_area_sqm`（平方米/切段）和 `purchase_unit_weight_kg`；整根实测值写 `long_material_unit_weight_kg`。这三个 BOM 手填值最多 4 位小数。原表精度更高时保留原文，用十进制四舍五入到 4 位后提交，并在回执列出原值和 ERP 实际保存值。若正重量舍入后成为 0，先询问员工如何处理。仅有整根实测且规格齐全时，用同次 ERP 预览提供面积和切段重量，整根采用实测，在回执分别注明来源。同理，可用实测切段重量替换对应字段。若没能算出必需值，向员工集中询问缺项，保留已知的整根值；员工要求维护库存档案时可以先单独保存。勿用 0 代替未知值。

**接续草稿时更改原管长。** `source_raw_bar_length_m` 是员工指定的整根米数（最多 3 位小数），`raw_bar_length_m` 是 ERP 最终采用的米数。沿用已有手填值可省略输入；员工明确要求恢复自动时传 `source_raw_bar_length_m:""`，按切长和每根切割支数重新预览，读回最终原长和整根重量。其余条件相同，切段重量和喷塑面积继续沿用；如果原先手填了整根重量，换长度时清除旧的 `long_material_unit_weight_kg` 或填写新原长对应的实测值。

**铆钉。** 原表有实测值，或同规格、按个计量的已选档案有可靠的 `weight_kg` 时，传 `hardware_weight_mode:"MANUAL"` 和每颗公斤数 `unit_material_weight_kg`。无现成值但已确定是 GB/T 873 钢制扁圆头半空心铆钉时，向 `POST /api/v1/boms/hardware-weight-preview/` 传 `{"kind":"RIVET_GB873_STEEL","material":"铁","specification":"Φ5×30"}`（替换为本行真实材质和规格）。读 `unit_weight_g`、`unit_material_weight_kg` 和 `calculation_snapshot.method`。`STANDARD_TABLE` 是查标准表，`RIVET_GEOMETRY_ESTIMATE` 是几何估算；在回执标出。五金行传 `hardware_weight_mode:"AUTO"`，将同一输入作为 `hardware_weight_input`。从五金选择接口取所选档案的 `flow_unit`，在 BOM 行沿用为 `hardware_flow_unit`。按公斤流转（`KG`）时仍填每颗公斤数。普通平垫片另可用 `PLAIN_WASHER` 和真实内径、外径、厚度。铆钉类型、材质不明或预览不适用时，再向员工问规格标准或实测每颗重量。

走下面的材料保存预览和 PATCH，随后 GET 同一张 BOM。逐行用原表规格、部位及材料 ID 核对，读回管材的面积、切段和整根重量，五金的模式、每颗公斤数及 `hardware_weight_snapshot.method`。回执按“kg/整根、kg/切段、g/颗”标明计量对象。

### 部位与裁片

在“裁剪明细”中，椅面、扶手、外袋等部位使用 `component_kind=SEWN_PART`。所属裁片使用 `component_kind=CUT_PIECE`，填写裁片自己的名称、规格、单位、每部位片数。部位的每成品数量与裁片的每部位片数分别取自原表。单位可从 `GET /api/v1/boms/editor-reference-options/` 的 `data.component_units` 核对。结构化裁片保存不要求库存半成品档案，部位和裁片行都省略 `source_inventory_material_id` 和 `source_cutting_material_id`。

**部位归属面布与裁片来源分开选。** 例如椅面归属灰布，内层裁片用珍珠棉，两行可以关联不同的来源料。分别按本 BOM 内来源行的品名、规格、材质、颜色/色号、门幅匹配；同规格多色时，仅凭规格无法选定。部位按原表保留成形尺寸，裁片保留自己的裁剪规格。明确归属时，部位和裁片各自填写已有来源行的 `fabric_source_line_id`，或同次新建来源行的 `fabric_source_client_key`。裁片另填所属部位。原表未说明部位面布时可留空。保存后分别读取部位与裁片的 `fabric_source_line_id`、`specification`，并回到对应的来源行核对属性。

下面是一组关联示例。把 `source` 放入实际的“面料类”或“辅料类”，把 `sewn_part` 和 `cut_piece` 放入“裁剪明细”的 `lines`。同一次新增时，每个被引用的行生成一个唯一 UUID 作为 `client_key`；裁片的两个关联字段分别复用所属部位和来源面辅料行的键。已有行则传真实的 `parent_part_id`、`fabric_source_line_id`。同一条来源料供多片使用时，各裁片引用同一料行。

```json
{
  "source": {"client_key":"<本次来源行UUID>", "source_inventory_material_id":"<来源面辅料的库存档案UUID>", "part_name":"珍珠棉", "specification":"1.2米门幅/4mm厚", "unit":"米", "unit_consumption":"0.56"},
  "sewn_part": {"client_key":"<本次部位行UUID>", "component_kind":"SEWN_PART", "part_name":"椅面", "parts_per_product":1, "unit":"个"},
  "cut_piece": {"parent_part_client_key":"<同一部位行UUID>", "fabric_source_client_key":"<同一来源行UUID>", "component_kind":"CUT_PIECE", "part_name":"椅面背大片", "specification":"111*62/58CM", "pieces_per_part":1, "unit":"片"}
}
```

预览提示“裁剪明细请先通过选择数据添加半成品资料”时，先逐行检查 `component_kind` 有没有省略。按原表补齐部位、裁片和来源行，重新预览同一草稿。保存后读回，按原表逐片核对数量、规格、所属部位 ID、来源料行 ID。继续旧草稿前一并核对已保存行数和产品确认状态；只在聊天里整理过的行仍需提交。

### 创建、预览与保存

1. `POST /api/v1/boms/`，JSON 请求体为 `{"production_task_product_id":"<实际产品行UUID>","creation_method":"BLANK"}`。收到 201 立刻记录 BOM 的 `id`、`bom_number`，并读取 `ETag`，保留其引号。若确认响应丢失，先按任务和产品行找回草稿。不要重发创建。
2. 按“核对产品信息”取得这条 BOM 的已核对快照和最新 `etag`。从本次回执或 `GET /api/v1/boms/<id>/` 读取 `data.sections`。初建空白 BOM 已有“管材类”分区，下方示例中的该分区 ID 必须取自回执。原有分区、原有行都使用自己的 ID。更新接口一次提交完整明细，漏掉现有行可能将其删除。自动导入只续写有本次明确回执且内容核对一致的草稿。
3. 下面是一行五金件的完整请求体示意。应把示意值改为当前 Excel 及 ERP 中核实的实际值，其他六个分区的材料也按实填写。先向 `POST /api/v1/boms/<id>/material-save-preview/` 提交 JSON，带 `If-Match: <最新响应的ETag>`。

```json
{
  "intent": "draft",
  "sections": [
    {"id":"<创建回执中的管材类分区UUID>","section_type":"PROFILE","title":"管材类","lines":[]},
    {"section_type":"ACCESSORY","title":"五金件","lines":[
      {"source_inventory_material_id":"<已核实的五金原料UUID>","part_name":"螺母","specification":"M6","unit":"个","unit_consumption":"2"}
    ]},
    {"section_type":"ACCESSORY","title":"塑料件类","lines":[]},
    {"section_type":"FABRIC","title":"辅料类","lines":[]},
    {"section_type":"FABRIC","title":"面料类","lines":[]},
    {"section_type":"ACCESSORY","title":"包材类","lines":[]},
    {"section_type":"FABRIC","title":"裁剪明细","lines":[]}
  ]
}
```

4. 核实预览返回的 `data.new_materials`。为空时，以相同 JSON 和 `If-Match` 调用 `PATCH /api/v1/boms/<id>/` 保存。出现新增原料时，把拟新增的类别、名称、规格、单位列给员工。员工明确同意建立这些主档后，在相同请求体增加本次预览返回的 `confirmation_token` 并提交，收到 409 时重新预览。
5. 预览或 PATCH 失败，保留已建 BOM ID、错误字段和原始提取结果。428 表示缺少版本标识，412 表示记录已变化；重新 GET，核对差异再续写同一条。请求超时先读回该 ID，核对每一分区、每行物料与用量。仅在数量与明细都吻合后交付。多产品分别写明已成功、等待选产品、等待补充或保存失败的产品。

草稿成功状态为 `PENDING_CONFIRMATION`。返回生产任务单号、产品/颜色、BOM 单号、已录行数和可点击链接 `https://erp.cnhitree.com/boms/<实际BOM的id>/edit`。草稿创建与业务确认是两个步骤。
