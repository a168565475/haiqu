# BOM 导入旧表评测、计划检查、草稿保存与 MCP · P0 至 P5

在 ERP 项目根目录运行。默认的 P0 复算只需 Python 3.9 及以上的标准库。只有 `python3` 的电脑用第二条。

```sh
python deploy/bom_import_eval/run.py
python3 deploy/bom_import_eval/run.py
```

默认把 2026 年 12 月 4 日的五份封存预测和重建答案逐行比较，另列当天的历史统计。整个过程只读本机文件，不登录 ERP，不启动模型，不保存草稿。

## 这批数能说明什么

五份旧表曾参与建库。原件和恢复的 1,156 条预测均与当时的 SHA-256 相符。原始封存清单已遗失，本机清单按当时的指纹重制。32 份历史草稿的逐字段快照已经缺失，**本次重建答案只用于旧表回归**。它不能证明当前 WorkBuddy 的新单准确率，也不能用作经办人批准的采购依据。

| 字段 | 按重建答案复算 | 12 月 4 日按已确认规则统计 |
| --- | ---: | ---: |
| 分区 | 882 / 1,746 | 882 / 1,746 |
| 品名 | 785 / 1,746 | 781 / 1,746 |
| 规格 | 574 / 1,561 | 576 / 1,561 |
| 颜色 | 564 / 1,369 | 539 / 1,369 |
| 门幅 | 139 / 174 | 139 / 174 |
| 单位 | 830 / 1,746 | 830 / 1,746 |
| 数量 | 319 / 1,720 | 319 / 1,720 |
| 裁片关联 | 267 / 453 | 268 / 453 |
| 合计 | **4,360 / 10,515（41.46%）** | **4,334 / 10,515（41.22%）** |

两套统计的有效项总数相同，正确项净差 26。无法从汇总数确定原来的逐格答案。相同重建输入分别交给知识库原评分函数和当前评分函数，八项统计一致。后续比较请使用同一份重建答案。

917 个原表行都在预测中出现。按款及角色展开后有 1,483 条标准明细，匹配 893 条，额外 263 条。漏掉的 590 条中，共用料未分款 543 条，任务号不同 36 条，角色或其他归属差异 11 条。各表的原行数、匹配、漏行和额外行均与历史记录一致。

## 文件与依据

- `cases/manifest.json` 固定资料相对目录和指纹。`cases/expected.csv` 用匿名款号、原行、角色和分字段代号保存逐行期望。代号仅在同一字段内有意义。空格位表示标准为空，问号表示标准缺失。重复的原行和角色以文件顺序为准。
- `cases/history.json` 来自当日的逐字段计数、逐表回执和漏行分类。草稿口径有 4,320 个正确项，已确认的最大宽及外供零值分别增加 13 项和 1 项。此文件只用于历史汇总和范围核验，逐行算分不使用历史正确数。
- `data/bom_import_eval/` 是 Git 忽略的本机资料目录。`bindings.json` 保存原件路径、指纹、款色及字段代号对应值。`predictions/` 保存恢复的预测。`重建行索引.json` 按 CSV 顺序记录原表写法指纹和相关问题编号。不要提交或外发这些文件。原始 Excel 留在原位置。
- 重建采用知识库单据页、原表分段与合并格、物料写法索引、本单问题及修订记录、当时的拆分和计量逻辑，并按本机审计记录核对每款行数。历史记录含演练暂用值。已脱敏的字段、相同原文的不同拆法和本单特殊处理无法保证逐项还原。不得根据预测正确数调整答案。
- 盲测 F、G、H 经任务号和文件指纹与 47 份建库来源比对，分别含同页多段用料、两张 BOM 页、隐藏 BOM 页。原件入口和人工确认栏见本机 `盲测待确认.md`。`blind.json` 仅登记范围，三份均未参与评分。

## 复跑与比较

```sh
python3 deploy/bom_import_eval/run.py --json
python3 deploy/bom_import_eval/run.py --check-blind
python3 deploy/bom_import_eval/run.py --history
python3 deploy/bom_import_eval/run.py --predictions <本机候选预测目录>
python3 -B -m unittest deploy.bom_import_eval.test_eval
```

默认逐份校验原件、预测、脱敏答案及本机映射。缺文件或指纹不符会中止，退出 2。缺少本机资料时，只有显式指定 `--history` 才单独展示历史汇总。`--check-blind` 只核验盲测指纹。评分退出 0 表示运算完成，与业务合格无关。

候选目录应含同一批五份 JSON，沿用封存预测文件名或 A.json 至 E.json。每份的 `case` 必须对应本机清单的原表标识，`rows` 按识别顺序排列。不要向识别者提供答案映射。候选和封存预测分别用同一套答案计分，历史计数不会替代候选分数。

- 每条含 `task`、`sheet`、`variant`、`source_row`、`cell`、`role`。角色为 `MATERIAL`、`SEWN_PART` 或 `CUT_PIECE`。多款无法唯一定位时不自动扩行。
- 八项为 `category`、`name`、`specification`、`color`、`width`、`unit`、`quantity`、`links`。数量对象包含 `per_unit`、`net_total`、`purchase_total`、`purchase_per_unit`。关联对象使用 `parent_part_row` 和 `fabric_source_row`，目标必须在同一款命中并符合角色。
- 同一复合字段的适用子项要全部正确才得分。显式零与空值分开。双方均空不计分，漏行和额外行按适用字段扣分，`unknown_fields` 中列出的预测待核项不计正确。总分按有效字段总数计算。

## 脚本边界

| 脚本 | 保留内容 |
| --- | --- |
| `score_stage5.py` | 定位、规范化、复合字段比对、漏行归因、逐项计数 |
| `bom_rule_eval.py` | 规则条件求值、显式空与未读取的区分。只读随附的 `cases/rules.json` |
| `bom_completeness.py` | 从本机结构化明细取证，涵盖 R15 至 R22。选料字段约定取自项目已有检查脚本 |
| `check_bom.py` | 只读检查入口，按规则汇总通过、违规、资料不足、不适用和未取证项 |

`python3 deploy/bom_import_eval/check_bom.py <本机取证文件.json>` 接受 `contexts` 数组，每项包含 `rule` 和 `context`。也可提供以单据为键的 `bills` 与含 `bom`、`line_id`、`source`、`live` 的 `items`，生成完整性取证。R01 至 R14 需提供已有的原格、数量或公式上下文。检查退出 0 表示所给证据覆盖所有规则、存在通过项且无违规或缺资料，1 表示发现差异或证据不足，2 表示执行出错。

未迁入旧版的 ERP 在线读取、个人技能脚本执行、原件自动取证、容器公式调用、私有历史网页和写报告流程。它们依赖业务环境或已经缺失的私有文件。P0 没有做正式站复测、后端改造、MCP 接入或业务写入。

## P1 分款与制造用量复算

在当前项目已有的本地 `backend` 容器运行时执行下列命令。脚本通过标准输入传递匿名款号、行号、数量和范围，调用后端纯计算函数。没有启动新容器、创建数据库或上传原表的步骤。

```sh
python3 -B deploy/bom_import_eval/run.py --p1
```

五份封存识别结果和评分标准不变。`plan_eval.py` 按原预测中的任务、工作表和款色分组，优先采用明确的款量。只有旧表缺少款量时，才核对多行单耗和总耗反算的件数是否唯一，并核对共用范围的整批件数。同色分多种装箱方式时以任务页原格和每箱件数定位。空白款色、明确标记适用性待核、只有估算合计都不能单独作为共用依据。未定位的行原样送评。

旧记录缺少统一的供料标记，所以这一轮只比较分款和制造用量。整单采购量无可靠逐款拆法时，逐款采购字段按待核计分，不重复填整单数。单位换算、单重、采购和余量另用后端算例验证。评测器只在计算完成后使用标准答案核对，未把答案或历史分数发给分款函数。

| 旧表回归 | P0 同口径 | P1 分款后 |
| --- | ---: | ---: |
| 匹配 / 漏行 / 额外行 | 893 / 590 / 263 | 1,401 / 82 / 131 |
| 共用料未分款 / 任务号不同 / 其他归属 | 543 / 36 / 11 | 35 / 36 / 11 |
| 数量复合字段 | 319 / 1,720（18.55%） | 319 / 1,598（19.96%） |
| 八项合计 | 4,360 / 10,515（41.46%） | 6,454 / 9,876（65.35%） |

139 个多款候选原行中，132 行有明确依据，展开成 508 条新增匹配明细，原匹配未丢失。7 个未定位的原行包括 4 行辅料整批预算及 3 行适用性待核的包材，共涉及 35 条漏行。新增匹配中有标准值的单耗相符 496/496，总耗相符 117/119。两处总耗差异来自同一笔整批估算，没有逐款分配依据。数量复合字段的正确项未增加，百分比变化来自分母减少。新单准确率仍需另做盲测。

## P1 后端调用

入口是 `apps.boms.import_plan.build_import_plan(extraction)`。一次提交一个任务，产品按实际款序排列。以下为虚构的结构示例。

```python
from apps.boms.import_plan import build_import_plan

plan = build_import_plan({
    "task": "示例任务",
    "products": [{"id": "A", "variant": "青色", "quantity": 30},
                 {"id": "B", "variant": "白色", "quantity": 70}],
    "rows": [{"sheet": "用料", "cell": "D8", "source_text": "两款共用配件",
              "category": "五金件", "name": "配件", "unit": "件", "supply": "自购",
              "scope": "ALL", "quantity": {"per_unit": 2, "net_total": 200, "purchase_total": 205}}],
})
```

两条 `lines` 分别制造 60 件和 140 件，`purchases` 只列一笔 205 件。通过从 0 开始的 `source_index` 或 `source_indices` 回到 `sources` 中的原格、原文和原数。`questions` 记录需要经办人核对的格址、原因或产品编号。格式错误由 Serializer 拒绝，计划不会创建草稿或采购单。

- 应用于所有款时写 `scope="ALL"`，仅部分款时写 `applies_to=["A", "B"]`。同款中只有部分数量适用时另给 `product_quantities={"A": 10, "B": 20}`。范围不明写 `scope="UNKNOWN"`。可传 `delivery_batches`，每批含 `id`、`quantity`、明确的 `product_id` 或可定位颜色的 `note`。批次未分清或合计不符时不生成批次用量。
- 数量用整数或十进制字符串，字段为 `per_unit`、`net_total`、`purchase_per_unit`、`purchase_total`。空白与零分开。外供、客供、库存和部位或裁片不进采购，供料未标明时待核。一个格子内多个独立用料用 `item_key` 区分，多个部位共用一个采购数量时指定同一个 `purchase_cell`。同格物料或数量冲突时暂停该笔采购。
- 码转米乘 0.9144。件与套互转需 `target_unit` 和 `pieces_per_set`。管材用 `unit="支"` 或 `"根"`，制造字段是切段数，采购字段是长料支数。`pipe` 中可给 `source_raw_bar_length_m`、`cutting_length_mm`、`pieces_per_bar`，或附原表 `headers`、`raw_values` 和 `source_formulas` 供核对。长料采购按整批向上取整一次再换米，已给支数时不叠加自动余量。
- 自动余量按已确认的库存原料编号 `source_inventory_material_id` 或原管目录和选料快照识别。按各款基础根数合计选档，扣除已有余量，只把建议补量记到该管最后实际使用款。`requires_confirmation` 的建议须经人工确认。五金可传 `hardware_weight_input`，保留 ERP 返回的标准表或估算方法。

后端测试在现有容器用标准库 unittest 调用 SimpleTestCase，不经 Django 建库流程。

```sh
docker compose exec -T -e DJANGO_SETTINGS_MODULE=config.settings backend python -B -c 'import django, unittest; django.setup(); unittest.main(module=None, argv=["unittest", "apps.boms.tests.test_import_plan"])'
python3 -B -m unittest deploy.bom_import_eval.test_eval
```

## P2 只读检查接口

`POST /api/v1/boms/import-plans/check/` 只接收 JSON。沿用 ERP 员工 Session 和 CSRF。员工需要新增 BOM、查看生产任务的权限，并能在两个权限范围内访问同一张任务。选了原料目录时还需原料目录查看权限。检查不保存草稿、不改产品资料，也不核准产品。

请求的 `production_task_id` 是任务 UUID，`extraction` 是 P1 的结构化输入。后端重新展开原格，不接收客户端指定的规则结论。以下用虚构编号说明结构，实际调用需使用当前任务和目录返回的编号。

```json
{
  "production_task_id": "00000000-0000-4000-8000-000000000001",
  "extraction": {
    "task": "EXAMPLE",
    "products": [{
      "id": "00000000-0000-4000-8000-000000000002",
      "product_catalog_id": "00000000-0000-4000-8000-000000000003",
      "material": "钢", "quantity": 30, "sheet": "产品", "cell": "B5"
    }],
    "rows": [{
      "sheet": "用料", "cell": "D8", "source_text": "连接片 小号",
      "name": "连接片", "category": "五金件", "specification": "小号",
      "unit": "件", "supply": "自购", "scope": "ALL",
      "quantity": {"per_unit": 2, "purchase_total": 60}, "purchase_cell": "N8",
      "material_catalog_id": "00000000-0000-4000-8000-000000000004",
      "material_selection": {
        "unit_id": "00000000-0000-4000-8000-000000000005",
        "attributes": {"specification": "小号"}
      }
    }]
  }
}
```

- 产品 `id` 取任务产品行 UUID，`material` 和 `product_catalog_id` 表示拟写入的成品材质和档案。省略待比对字段会提示资料不足，明确空值按已读到空值处理。产品原格可同时提供 `sheet`、`cell`。使用 `scope="ALL"` 需列全任务款色。
- 用料的 `source_text` 保留原文。相邻列混排时用 `source_material` 单列原材料文字。用途 `use` 可为粉料、面料来源、成品包装防护或其他。涂层填 `finish`，业务备注填 `remark`。裁片用 `links.fabric_source_row` 和 `links.parent_part_row` 指向同款、同工作表的原行号。
- 面料用 `purchase_cell` 定位唯一采购格。码转米时，`conversion_receipt` 包含 `sheet`、`cell`、展示原文 `quote`、`factor` 和按原数量字段命名的 `presented_quantities`。校验原格、原码数、换算因子和展示的米数，保留实际展示的小数位。只有换算式而无展示凭据时，R09 仍为资料不足。检查只核对提交的文字和数字，无法证明经办人实际看过或签字。
- 管材提供 `pipe`、选料属性、`tube_coating_color`。在 `tube_weights.cut` 和 `tube_weights.bar` 分别传切段和整根的 `unit_weight_kg`。有实测时传 `measurement_text` 和对应 `cell`，原文需能辨别称重对象、单支数值和单位。无实测时按本次请求的 ERP 公式版本复算，资料不足不猜密度。P1 标注待确认的余量建议会生成 `PIPE_CONFIRMATION` 问题，即使 22 条规则都未发现违规，仍返回 1。

响应的 `data.items` 逐条返回 `rule`、`status`、`sheet`、`cell`、`source_index`、`product_id`、`field`、`expected`、`actual` 和 `reason`。产品级项目没有原格时留空。跨款采购按原格只列一次。仅核对提交的结构化原格，未提供完整工作簿时不证明未漏行。

| 返回 | 处理方式 |
| --- | --- |
| HTTP 200，`data.exit_code=0` | 本次取证有通过项，无违规、资料不足或未决问题 |
| HTTP 200，`data.exit_code=1` | 查看 `counts` 的违规、资料不足以及 `questions`。不适用项不计通过 |
| HTTP 400，`error.meta.exit_code=2` | 输入格式、任务编号或款色范围有误，本次检查未完成 |
| HTTP 500，`data.exit_code=2` | 规则执行错误，丢弃部分结果 |
| HTTP 401 / 403 / 404 / 415 | 身份、权限、可见范围或请求格式被拒绝，没有可引用的检查结论 |

在已运行的本地容器用以下命令跑 P1 和 P2 的匿名测试。使用标准库 unittest，不创建测试库。

```sh
docker compose exec -T -e DJANGO_SETTINGS_MODULE=config.settings -e 'PGOPTIONS=-c default_transaction_read_only=on' backend python -B -c 'import django, unittest; django.setup(); unittest.main(module=None, argv=["unittest", "apps.boms.tests.test_import_plan", "apps.boms.tests.test_import_plan_checks"])'
```

### 12 月 5 日的六份抽查

原统计为 183 项通过、47 项违规、28 项资料不足。正式站按旧 ID 只读查询六份详情均为 404，按单号查询也未命中。原任务和产品行可定位，但没有返回对应的当前 BOM。无法据此确定历史单据的去向。

4 份历史回读按原款色范围复算得 100 项通过、4 项违规，另有 264 项不适用。相同取证下新旧检查器逐项一致。改用现在的空关联会使 4 项面料采购从通过变成资料不足。另 2 份只核对了旧报告列出的 43 项违规和 28 项资料不足，83 项通过和 694 项不适用缺逐项实存依据，未计作本次验证。详见本机忽略目录 `data/bom_import_eval/P2逐项复核.md`。

本轮五份旧表按同一标准复算仍为 6,454 / 9,876（65.35%），漏 82 行。此分数衡量 P1 对旧预测的展开结果，不衡量检查器通过率。

## P3 生成计划和保存草稿

这两个 JSON 接口沿用 ERP 的员工身份、会话、CSRF、BOM 新建权限和任务可见范围。选择原料目录时还需要原料目录查看权限。每个选中的任务产品行新建一个待确认版本，保留已有版本。不会确认 BOM、执行或复用产品核对、修改共享档案或调整其他草稿的管材余量。

1. 向 `POST /api/v1/boms/import-plans/build/` 提交与 P2 检查接口相同的 `production_task_id` 和 `extraction`。生成计划时不建单。读取 `data.plan`、`data.checks`、`data.plan_token` 和响应头 `ETag`。检查结果以 `data.checks.exit_code` 为准。
2. 核对原格、款色、采购量和问题清单。修改内容后重新生成计划。已有品名传 `material_catalog_id` 和该目录允许的 `material_selection`（含单位 ID 和属性）。待新建品名保留 `name` 并明确传布尔值 `pending_new: true`，省略目录 ID 和选料。此标记留在草稿里供员工处理，不创建公共品名。
3. 向 `POST /api/v1/boms/import-plans/save-draft/` 原样提交第一步的两个字段，另加顶层 `plan_token`。请求头 `If-Match` 照抄 ETag（含引号），`Idempotency-Key` 使用本次保存的唯一键（推荐随机 UUID，允许 1 至 128 个可见 ASCII 字符）。重试保持原请求和两个请求头不变。服务端核对签名、员工、任务、选料和版本后重新计算，不接收客户端自填的展开明细、检查结论或确认状态。

| 结果 | 处理 |
| --- | --- |
| 201 首次保存，200 重放 | 读取 `data.drafts` 中的单号、版本、ETag、待新建数和核对状态。重放时 `Idempotency-Replayed` 为 `true`，返回原回执 |
| 400 | 纯文本品名、选料不符、原格被改动、缺幂等键或存在阻止保存的用量及归属问题。修正后重新生成计划 |
| 403 / 404 | 检查员工身份、CSRF、权限和任务可见范围 |
| 428 | 缺少 `If-Match` |
| 409 | 版本变化、同一员工用旧键提交另一份计划或原回执所指草稿已变更。先核对现有版本和回执，避免换键盲重试 |
| 409 且有 `error.meta.readback_diff` | 回读发现差异，本次所有款色、创建审计和幂等回执已一起回滚，按返回的款色、工作表、格址与字段排查 |

保存后在同一事务内重新查库，对照草稿表头、分区、明细、原格、采购开关、选料和裁片关联。`data.readback_diff` 含 `matched`、`checked_boms`、`checked_lines` 和 `differences`。回读一致仅说明实存与计划相符。仍须核对 `data.check_exit_code` 和 `data.check_counts`，待新建、缺少证据等情况可能返回 1。未解决的用料归属、管材余量建议等会阻止保存。

共用料逐款保存制造量。非管材同一采购格只在首个适用款的首个来源行记录整批采购量，其他行保留原格、用量和采购归属。管材按款记录基础根数，已明确的多余根数归该管最后实际使用款。外供和客供关闭采购。

### P3 改动和验收范围

- `src/backend/apps/boms/` 下的 `api/views.py`、`services.py`、`models.py` 和 `migrations/0022_import_draft_receipt.py` 接入接口、创建服务及幂等回执表。保存前需要应用该前向迁移。
- `import_plan/` 下的 `check_serializers.py`、`selectors.py` 和 `plan_evidence.py` 共用输入校验、取数和检查逻辑。`draft_serializers.py`、`drafts.py`、`draft_lines.py` 处理签名、版本、幂等、逐款保存和回读。
- `tests/test_import_plan_drafts.py` 包含真实事务和并发提交，须在获准的专用测试库运行。事务测试会清空测试表，不能直接对业务库运行。本次在本机专用 PostgreSQL 临时库完成迁移，用虚构数据验证 17 项新测试、33 项 P1/P2 测试及 5 项原有流程测试。另验了同一销售订单行已有产品核对记录时，新接口仍保留待核对状态。
- 五份旧表按原口径复算仍为 6,454 / 9,876（65.35%），漏 82 行，额外 131 行。未用真实订单做保存验收，未部署，也未切换 WorkBuddy 调用方式。

## P4 员工专用 MCP

见[员工操作、连接配置和部署条件](../codex_im/bom_import/MCP.md)。实际调用只开放 8 个工具。没有通用请求、确认 BOM、保存产品核对、更改共享档案和新建品名操作。

### 主要文件

- `src/backend/apps/boms/mcp/`、`templates/boms/import_mcp.html`、`tests/test_bom_mcp.py` 负责员工入口、工具及回读验证。复用 `import_plan/drafts.py` 和 `import_plan/selectors.py`。工作簿读取共用 `apps/production_task_imports/workbook.py`，目录查询沿用 `apps/material_catalog/selectors.py`。
- `apps/assistant_api/models.py`、`apps/boms/models.py` 和两份前向迁移增加专用令牌用途与持久回读依据。`src/backend/config/{settings,urls}.py` 与 `deploy/server/web.conf` 配置缓存、路由和代理。
- `deploy/codex_im/bom_import/` 中的 `mcp_client.py`、`wecom_mcp.py`、`import_service.py`、`model_worker.py`、`wire.py`、`workbook_mcp.py`、`workbook_tools.py`、`compose.bom.yml` 和 `test_wecom_mcp.py` 提供企微接入及边界测试。
- `deploy/workbuddy_import/` 的 `SKILL.md`、`package.py`、`task-commands.md`、`scripts/task_commands.py`、`scripts/task_routes.py` 和 `tests/test_material_requests.py` 用于新技能包。日常安装的旧包没有被替换。

### 本机验收

在专用临时 PostgreSQL、进程内缓存和回环 HTTP 服务上，使用两名虚构员工和两份合成 XLSX。Codex 通过本机 app-server 调用工具。WorkBuddy 使用安装包内的 CodeBuddy CLI，测试进程内部通信经临时 Unix 套接字，MCP 仍走同一 HTTP 服务。两端均用固定步骤核对实际返回值，每端调用 11 次，覆盖全部 8 个工具。没有使用云端模型或取用日常账号。

| 临时任务 | 订单量 | 实存用量 | 预算量 | 检查退出码 | 回读 | 产品核对 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| P4-CODEX | 10 | 20 | 21 | 0 | 1 张待确认草稿，1 行相符 | 未触发 |
| P4-WORKBUDDY | 12 | 24 | 25 | 0 | 1 张待确认草稿，1 行相符 | 未触发 |

- 数据库单独核对了两张单、两行用料和两份回执。无 BOM 权限的有效令牌收到 403。浏览器验证本人领取、遮盖、换发、上传和撤销，旧令牌撤销后收到 401。核对了桌面和 375 像素宽的页面。
- 后端计划、检查、保存、并发和 MCP 共 61 项不同测试通过，Django 系统检查和迁移一致性检查通过。WorkBuddy 40 项、企微导入及通用查询共 21 项测试通过。另用真实本机接口验证企微程序的识别提交、预览和既有回执，核对了绑定员工不符、令牌撤销、附件越界和漏行拦截。企微会话与模型调度使用受控输入，未发真实消息。
- `python3 -B deploy/bom_import_eval/run.py --p1` 复算五份旧预测仍为 6,454 / 9,876（65.35%），漏 82 行，额外 131 行。数量项仍为 319 / 1,598（19.96%）。这次连接验收无法证明新表识别准确率或采购结果。
- 未部署、未迁移业务库、未使用真实订单导入，未验证真实模型自主读表、日常桌面会话、生产 Redis、正式病毒扫描及企微在线往返。
- 验收结束后已删除专用库及两处临时目录。只读复查未发现该库或活动连接，回环端口已释放，本地业务库未执行 P3、P4 迁移。

## P5 提示词与回执

### 本轮改动

- [WorkBuddy 技能](../workbuddy_import/SKILL.md)只保留五步操作与回执要求。默认包只含技能说明，保留可选的生产任务单工具。打包检查见 `deploy/workbuddy_import/tests/test_material_requests.py`。
- [ERP 的 MCP 服务](../../src/backend/apps/boms/mcp/)中，`report.py`、`plans.py`、`verification.py`、`transport.py`、`tools.py` 统一检查与回读的八项回执。保存时在现有回读依据中记录问题摘要，无新迁移。完整检查清单仍按页提供，退出码与是否允许保存分开判断。
- 同目录的 `knowledge.py`、`queries.py`、`workbooks.py` 只向新流程提供 11 个同分区检索提示和 7 类版式样例。样例按同一行表头匹配，别名不会自动选料。原始知识库、历史单据和已安装的客户端设置保留原样。
- [企微导入](../codex_im/bom_import/)的 `model_worker.py`、`import_service.py`、`wecom_mcp.py`、`mcp_client.py` 限定 BOM 模型只看本单资料，直接展示 ERP 回执。生产任务单仍走原录入器。操作说明见该目录的 `README.md` 与 [MCP.md](../codex_im/bom_import/MCP.md#如何看回执)。

### 本机验证结果

使用虚构员工、任务、合成工作簿和本机临时 PostgreSQL，通过 Django 实际请求入口测试。未开监听端口。后端 68 项、WorkBuddy 40 项、企微 20 项不同测试通过。其中回执用例见 `src/backend/apps/boms/tests/test_bom_mcp.py` 和 `deploy/codex_im/bom_import/test_wecom_mcp.py`。技能格式、Django 系统检查和两项相关应用的迁移一致性检查通过。

| 情况 | 实测结果 |
| --- | --- |
| 两款用同一行原料 | 预览显示未保存、0 行。确认后两张 V1 草稿各 1 行，清空临时缓存仍能回读，退出码 0 |
| 供料方式未定 | 有编号和格址的问题，退出码 1，不能保存。即使违规和资料不足均为 0，问题仍保留 |
| 原表写外供，抽取却为待核 | 资料不足中定位至 R15 和原格。6 项问题分多页时总数不变，逐一列出 6 个问题 |
| 明确标记待新建品名 | 存 1 行草稿，回读相符，仍列出 R20 和退出码 1。相同保存键重放未重复建单，未触发产品核对 |
| 回读变化或缺失 | 明细被修改时报告不符。检查执行错误返回 2，找不到回执时结果标未核实 |

另用真实的企微预览和回读代码在进程内调用本机 ERP 接口，验证阻止保存、待新建品名、重放及明细变化。企微会话和模型输出由受控输入代替，未发送真实消息。验收后删除了专用临时库及容器、Mac 两处临时目录，复查该库和连接均为 0，目录不存在。

五份旧预测按 `python3 -B deploy/bom_import_eval/run.py --p1` 复算，与 P4 相同。八项合计 6,454 / 9,876（65.35%），数量项 319 / 1,598（19.96%），漏 82 行，额外 131 行。未让模型重新识别旧表，未做三份新表盲测，不能据此判断新提示词对识别准确率的影响。本轮未部署、未写业务库，未切换日常客户端。

## P6　三份新表的盲测

三份新表沿用 P0 的登记和顺序。原件指纹与 47 份建库来源无重合。另提供的 49 份 Excel 有 47 份与建库原件指纹相同，另外两份留作候选，没有临时换题。先封存预测，之后才查历史 BOM 和经办人意见。

| 编号 | 原件预检 | 可见页候选明细 | 隐藏页候选明细 |
| --- | --- | ---: | ---: |
| F | 解析成功 | 153 | 0 |
| G | 超过 25 MiB，原件被拒 | 127 | 0 |
| H | 解析成功 | 140 | 68 |

这次是 Codex 在本机读原表与公式缓存，按原合并格定位。分款和制造用量使用现有 ERP 后端的 P1 计算，按支换米和整批预算另用同一后端的纯计算函数核对。原料供料方式待核，未生成采购建议。G 的候选来自补充离线读取。H 的墨绿色两页存在冲突，双方都预先留作候选，未经核实不叠加。可见页计数包含其中的可见候选，不能当作已确认行数。没有执行宏或外链，没有识读图片，未走完整 WorkBuddy 与 MCP 流程，未进行正式检查、保存、回读或部署。

原件 10 页共 721 个有值行。可见页 102 条裁片均能指向同页同款的部位和原料。封存后获得 4 处明确数量答复，其中 2 处已事先追问，另 2 处候选采购量与答复不符。两份可对照的已确认历史 BOM 缺少原表指纹及原行号，只作为复核线索。当前没有三份完整的独立标准，八项分数、漏行数及上线结论均待核。P0 至 P5 的旧表数字不变。

### 本机资料与复核顺序

- `cases/p6_seal.json` 只登记封存时间、原件登记指纹和预测指纹。原表保持原位。以下资料均位于 Git 忽略的 `data/bom_import_eval/`。
- 经办人先用原件及 `P6盲测独立核对.xlsx`。指定每页是否采用及实际任务号。按款和角色各列一行。采用页的非用料行选“略过”，同一原行有多条时用下方补录区。数值零单独保留。缺资料时对应字段填“需问”，末列填写具体原因。不适用才留空。三份都需核对人、有效日期和独立确认。
- `P6盲测预测.json` 是封存输入。`P6逐项核对记录.json`、`P6三单核对说明.md` 是事后业务意见及历史单对照。后两份不回填封存预测，也不能代替独立标准。勿向尚未独立作答的核对人员披露这些内容。
- `blind.py` 单独评分。它复用原有八项等价规则、同位置顺序配对、复合字段全项比较、漏行及额外行扣分。定位使用样本、原页、任务页款行、原行和角色。实际任务号校验主单归属，主单或子单的业务选择由经办人确认。封存前已声明为待选的冲突页只按人工选择计入，其他多列的页仍扣分。
- 有具体原格提问且未填猜值，才交独立人员核实提问是否准确。经办人写“需问”但预测给出数值，即使猜中也不能得分。每个有待审问题的字段都需裁定。未定位到相应行的整页问题不会自动抵销漏行。数量的四个子项任何一项不符，整项不得分。
- 各样本分别用原始计数判定分区、品名、单位各至少 95%，数量至少 90%。同时列合计。分母为空不判达标。离线分数不代表客户端验收或上线许可。

```sh
python3 -B deploy/bom_import_eval/blind.py
python3 -B -m unittest deploy.bom_import_eval.test_blind deploy.bom_import_eval.test_eval
```

读取答卷时使用本机已有 openpyxl 的 Python。先将经办人独立核准的表交给脚本。仅在答案完整且存在可复核的提问时，`--prepare-review` 才会在本机资料目录新建一份按答案指纹命名的 JSON，不覆盖旧文件。复核人填写“复核人”“日期”，将各项“裁定”填为“问对”或“问错”。其余内容不变。下列变量分别指向人工答卷和已完成的复核记录。

```sh
python3 -B deploy/bom_import_eval/blind.py --answers "$ANSWERS" --prepare-review
python3 -B deploy/bom_import_eval/blind.py --answers "$ANSWERS" --review "$REVIEW"
```

退出 0 表示完成计算，是否达标看逐表结果。退出 1 表示尚无完整答案或还有问题待审，退出 2 表示输入、指纹或格式有误。这里的状态与 ERP 的 22 条业务检查退出码分开使用。

### P6 封存后的 WorkBuddy 本机复核

上表记录首次封存时的读取限制和候选数量。后续复核保留封存文件，在本机临时库单独进行。员工 BOM 上传页的 XLSX 上限改为 64 MiB，单图 24 MiB、2,500 万像素。普通生产任务导入、XLS、内联内容、整表解压量、图片数量和总像素限制不变。部署前的扫描与代理检查见 [MCP 接入说明](../codex_im/bom_import/MCP.md)。

原件三份均由员工页上传，工作簿指纹与本地原件一致。WorkBuddy 桌面端的 BOM 物料管理专家通过临时适配器调用本机 MCP，读取 10 张工作表并提取六组明细。重复颜色的可见和隐藏工作表分开核对。原样保留工作表名末尾空格。同一格连续出现两组完整长宽时，按多组尺寸提示复核，避免把第二组的长误读为第一组的另一端宽。单片两端宽的最大宽校验继续生效。

专家对六组执行了目录预览、选择和真实计划检查。四组可保存的 313 条输入按款展开为 361 行，生成 6 份待核草稿。4 笔回执的回读差异均为空。独立查询临时库，逐行复核用量、采购归属、选档和 90 条裁片关联。产品核对和 BOM 确认均为 0。另两组冲突候选仅独立预览，共 140 行。

保存的 361 行中有 148 行已选档，213 行待经办人核实。检查退出码仍为 1。未选档原料触发 R20，另有单重及用途资料不足。名称含“垫片”的塑料件也触发了五金单重提问，未替它们填入金属单重。上传与 MCP、表名、裁片核对的定向测试共 37 项通过。

本轮使用了经办人答复，明细已按复核意见调整。不得覆盖盲测封存值，也不从回读一致率或目录匹配比例推算识别准确率。本机开发环境未启用病毒扫描，没有验证正式站。逐行记录见本机 Git 忽略目录 `data/bom_import_eval/` 内的 `P6-WorkBuddy三单实跑.html` 和 `P6-WorkBuddy实跑核验.json`。
