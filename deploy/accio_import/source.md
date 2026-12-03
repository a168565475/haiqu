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
