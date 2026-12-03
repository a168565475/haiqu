# 导入规则对应的 ERP 源码

有 ERP 源码的电脑可用 Accio 的本地文件读取功能，按下表查当前实现。项目根目录由这台电脑的所有者指定。在 Mac 上读取 `~/Library/Application Support/HaiquERP/Accio/source-root.txt`，在 Windows 上读取 `%LOCALAPPDATA%\HaiquERP\Accio\source-root.txt`。文件中的一行是 ERP 项目路径。同事电脑即使没有源码，也可以用本技能里的字段说明和已绑定的 ERP 账号导入。

以下路径相对于项目根目录。只读本次问题对应的函数；业务记录通过 ERP 接口查询。

| 要查的事 | 文件和入口 |
| --- | --- |
| 创建任务时产品放在哪，版本怎么传 | `src/backend/apps/production_tasks/api/serializers.py` 的 `ProductionTaskProductInputSerializer`；`src/backend/apps/product_catalog/api/serializers.py` 的 `ProductSelectionSerializer`；`src/backend/apps/product_catalog/selection.py` 的 `resolve_product_selection`。任务行顶层放 `product_catalog_id`，同一行的 `product_selection.catalog_version` 放选择接口返回的带时区时间字符串。 |
| 目录版本从哪取 | `src/backend/apps/product_catalog/models.py` 的 `ProductCatalog` 和 `src/backend/apps/product_catalog/selectors.py` 的 `selection_options`。读 `GET /api/v1/product-catalog/selection-options/`，用已选目录 ID 匹配 `data.products[].id`，原样取同条的 `catalog_version`。该值来自目录记录的 `updated_at.isoformat()`。版本过期时重新查当前记录，核对变化后再提交。 |
| Excel 分区、单位和规格 | `src/backend/apps/boms/workbook_import.py` 的 `_section_starts`、`_section_type`、`_section_columns`、`_profile_specification`、`_line_payload` 和 `parse_bom_workbook`。解析器按“清单”分区标题判断型材、面辅料、配件；单位按表头查列，缺少对应表头时回退到第 11 列（K）。型材会拼接相邻规格列，配件读单个规格列。核对具体异常时，对照原表实际行列、表头和预览里的原始值。 |
| 保存时哪些原料会提示新增 | `src/backend/apps/boms/material_save_plan.py` 的 `build_material_save_plan`、`material_save_preview`；多类物料的字段规则由该文件引用。预览当前草稿的用料行，以 `new_materials` 列出拟新增项目，有新增才返回确认票据。按 `bom.md` 处理员工确认。 |

另外，BOM 自身的产品确认见 `src/backend/apps/boms/api/serializers.py` 的 `BomProductConfirmationSerializer` 和 `src/backend/apps/boms/services.py` 的 `confirm_bom_product`。查询一张单据实际确认了什么，以 ERP 详情返回为准。

## 按网页手录流程找字段

遇到原表里有、技能示例里没出现的字段，先看它属于生产任务、库存档案，还是这张 BOM 的某一行。按下列顺序查当前安装版本的操作，记录其单位、来源和回读位置，再决定是否需要问员工。

| 网页里做的事 | Accio 可以怎么做 | 本机有源码时核对哪里 |
| --- | --- | --- |
| 录生产任务的产品、交期、分批数量及图片 | 按 `task.md` 读取任务选项，拿对应的员工、产品、单位 ID，按任务表单组装 JSON 或附件请求。用创建回执的任务 ID 核对产品行及数量。 | `src/frontend/src/views/production/ProductionTaskFormView.vue`，`src/frontend/src/api/productionTasks.ts` 的 `createProductionTask` |
| 选择 BOM 产品、管材、五金、面辅料和包材 | 按 `bom.md` 确认产品，读取 `boms/options/`、`boms/editor-reference-options/` 及对应材料候选。用档案 ID 或目录选项引用，保留原表行号。 | `src/frontend/src/views/boms/BomEditorView.vue`，`src/frontend/src/views/boms/useBomMaterialCandidates.ts` |
| 计算管材切后单重、整根原管单重和喷塑面积 | 核对该材质适用 ERP 公式后，把形状、截面、壁厚、切长及已知的原管长送 `POST /api/v1/boms/tube-calculation-preview/`。分别核对 kg/切段、kg/根和面积，按 `bom.md` 对应的自动或实测模式保存。 | `src/frontend/src/views/boms/useTubeFormulaPreview.ts`，后端 `src/backend/apps/boms/tube_metrics.py` |
| 录铆钉的单颗重量 | 已有实测重量时先核单位。按标准规格计算时调用 `POST /api/v1/boms/hardware-weight-preview/`，保留返回的查表或估算来源，按 `bom.md` 核对克/颗和千克/颗。 | `src/frontend/src/views/boms/useHardwareWeightPreview.ts`，后端 `src/backend/apps/boms/hardware_weight_bom.py` |
| 核管材的切割支数、采购根数，或面料采购用量 | 按每根切几支、每件用几支、订单件数分别填写。网页的用量预览为 `POST /api/v1/boms/material-flow-preview/`，根据 ERP 返回值与原表核对。 | `src/frontend/src/api/boms.ts` 的 `previewBomMaterialFlow`，后端 `src/backend/apps/boms/material_flow_bom.py` |
| 保存 BOM 并检查是否漏行 | 取当前草稿和 ETag，按分区保留已有行及关联。先调用 `material-save-preview/`，再保存，最后按行 ID 或原表位置对照 GET 回执。重量和用量分开核对。 | `src/frontend/src/api/boms.ts` 的 `writableBomSections`、`previewBomMaterialSave`、`saveBomDraft` |

所有 `boms/…` 相对业务路径都在 `/api/v1/` 下。对同事电脑上的 Accio，`task.md`、`bom.md` 和此表即为随安装包提供的操作入口。若客户端在发送前拦住请求，报告缺少的客户端操作。如果 ERP 返回错误，报告状态码及对应的字段。原表、档案和 ERP 的计算结果都不足以确定数值时，集中问缺少的数值、单位或适用对象。BOM 使用理论重量时保留计算来源，更新共享档案时核对具体档案和实测值。
