# 生产任务直接排产

版本 `20261208-task-direct-schedule-r1`。正式网站父版本为 `20261208-pipe-last-product-r1`。

新建生产任务单进入「待检验」。整单所有产品的最新有效 BOM 都确认后，在「计划排产」填写日期、数量和工艺。采购进度供查看。喷塑、车缝沿用已有排产作为外发来源。

本次数据库变更为 `production_tasks.0025_pending_inspection_label` 和 `production_scheduling.0006_allow_pending_task_scheduling`。前者调整状态名称，后者允许待检验任务保存有效排产。发布程序在同一事务中核对两项并执行。AI 导入的迁移不属于该版本。

恢复原 PMC 流程使用后端环境配置 `PRODUCTION_TASK_PMC_APPROVAL_ENABLED=True`。正式站回执、迁移清单和静态资源校验结果保存在该版本的部署日志中。
