# 文档目录

这里只放还在用的文档。阶段报告、验收记录和截图做完就不再单独留文件，在[历史文档索引](历史文档索引.md)记一行要点。

## 先看这些

- [项目知识库](project_brain/README.md)：业务范围、各模块说明、已确认的决定
- [开发环境部署与运维](haiqu_ERP_开发环境部署与运维说明.md)、[Docker 常用命令](haiqu_ERP_Docker常用命令速查.md)
- [正式站发布记录](deployment/发布记录.md)、[通知自动发送](deployment/notification_auto_delivery_20261022.md)、[厂长与 BOM 功能并行上线核对](deployment/factory_bom_compatibility.md)

## 正在做的模块

- 获客：[进度](outreach/PROGRESS.md)、[决策](outreach/DECISIONS.md)、[路线图](outreach/ROADMAP.md)
- 业务采购（业务部向外面工厂买成品，和工厂采购无关）：[方案](superpowers/specs/2026-12-28-business-purchasing-design.md)、[第一期计划](superpowers/plans/2026-12-28-business-purchasing-phase1.md)
- 企业智能体：`assistant/`（上线说明、考试说明）和 `superpowers/`（方案、分步计划）
- 新前端：`frontend-next/` 各模块迁移报告
- BOM 导入：[上线与回退](BOM导入_单人试点上线与回退.md)、[审查清单](BOM导入_PR说明与审查清单.md)、[WorkBuddy 专属包](WorkBuddy_BOM专属包.md)、[管材余量提示词](WorkBuddy-管材余量末款汇总提示词.md)

## 业务规则和需求

| 模块 | 文档 |
| --- | --- |
| 客户 CRM | [PRD](haiqu_ERP_客户CRM_PRD_V1.0.md)（另有同名 Word 版）、[询盘处理时限](询盘处理时限_2026-09-10.md)、[报价模块](QUO-01_QUO-06_报价模块完成报告_2026-08-24.md) |
| 订单到采购 | [订单、生产、BOM、采购衔接 PRD](ORD_PROD_BOM_PUR_订单到生产采购衔接_PRD_V1.0.md) |
| 物料全流程 | [开发方案 V1.3](material_flow_development_plan_v1_20260918.md)、[技术定稿](material_flow_s2_technical_design_20260918.md)、[加工件退回规则](material_flow_direct_handoff_p4_return_rules_20260922.md)、[包材领退料流程图](包材采购与整单领退料流程图.svg) |
| 库存 | [取消出库批次关联](material_stock_no_batch_review_plan_20260928.md)、[公共半成品匹配](public_semi_bom_field_matching_20260928.md)、[半成品与成品入库](internal_semi_finished_flow_proposal_20260928.md)、[报工与入库规则](receipt_reporting_alignment_20260929.md) |
| 管材外发 | [改造方案](tube_outsourcing_revision_plan_v1_20260929.md)、[第二轮修改](tube_revision_design_changes_v2_20260929.md)、[流程对齐](tube_flow_revision_alignment_20260929.md) |
| 生产与委外 | [排产 PRD](production_scheduling_prd_v0_1_20260914.md)、[委外 PRD](production_outsourcing_prd_draft_20260914.md)、[领料与每日报工](workshop_material_issue_and_daily_reporting_prd_20260915.md)、[工价与工序报工](workshop_wage_scheme_and_operation_reporting_prd_20260916.md)、[裁片丝印](implementation/cut_piece_screen_printing_20261126.md)、[委外入口与排产前丝印](implementation/outsourcing_entry_and_print_before_schedule_20261126.md) |
| 样品 | [知识卡](project_brain/sample_module.md)，它引用的 `sample-*` 和[样品库验收报告](样品库九页整体验收报告_2026-09-02.md)一起保留 |
| 权限 | [使用说明](permissions_user_guide.md)、[总方案](erp_permissions_plan_20260928.md)、[角色配置](permissions_role_configuration_20260928.md)、[模块操作矩阵](permissions_stage1_20260928/module_matrix_and_gaps.md) |

## 技术资料

- `api/` 接口、`database/` 数据库说明和结构快照、`reference_data/` 汇率来源
- [配置缓存](configuration_on_demand_redis_20260915.md)、[邮件账户配置](邮件账户配置说明.md)、[QA 统一入口设计](QA_RUNNER_DESIGN.md)
