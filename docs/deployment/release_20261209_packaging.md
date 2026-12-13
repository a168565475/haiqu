# 包材采购与整单领退料

发布编号为 `20261209-packaging-r1`。跟单可以一次选择多张生产任务单。每张任务单带入各款产品的包材需求，按实际规格合计。「新增包材」逐单保存，唛头和印刷图片随实际采购明细保存。统一确认默认发布采购表，需要先编辑合同时可取消勾选。车间可以整单领包材，仓管按实际领料来源登记退料。[操作流程图](../包材采购与整单领退料流程图.svg)

正式站沿用自己的迁移历史。箱盒颜色使用 `material_catalog.0008_packaging_box_colors`，采购明细附件使用 `procurement.0038_packaging_print_attachment`，整单领料类型使用 `material_issues.0022_task_packaging`。正式切换、数据库复查和公网核验以服务器 `/opt/haiqu-erp/deployment-logs/20261209-packaging-r1/receipt.json` 为准。
