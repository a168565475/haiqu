# 嗨趣 ERP 厂长巡检和生产分析

发布编号 `20261217-factory-inspection-analysis-01a262da`，后端基线 `20261217-attendance-baa9b04d`。只在已含考勤月表的镜像上叠加厂长功能。Git 发布分支承接厂长第二阶段提交，考勤版本另见线上父版清单。仅切换后端、通知进程和工作到期检查，保留网页、独立只读连接和原配对。服务器执行 Django 迁移 `workflow.0005_factory_inspection`，只新增 `factory_inspection` 与 `factory_issue` 和相应约束、索引。保留服务器原有 `workflow.0004`。

主连接增加巡检摘要、异常列表和详情、跟踪、更新、复核，以及七个生产分析工具。使用后端镜像环境开关 `FACTORY_INSPECTION_ENABLED=true`、`FACTORY_ANALYSIS_ENABLED=true`、`FACTORY_INSPECTION_SILENT=true`。不更改原业务写入开关。异常跟踪、更新、复核保留预览、用户确认、幂等回执和审计。

正式站的外发查询另有金工返工来源，本次按普通原单和管材单核对，排除仅有金工交接权限的记录。正式站后端基线加本次代码在本机独立库通过 129 项关联回归，考勤月表并入后复核人员巡检和厂长工具。

正式站用 `deploy/server/haiqu-erp-factory-inspection.timer` 和同名 service 每十分钟运行一次巡检。执行时强制静默，持久化异常与审计，供主连接查询。巡检不生成站内信或企微投递。工作到期提醒独立运行。检查计时器下次运行时间和服务最近退出状态，再以 `factory_inspection.checked_at` 核对结果。

如需暂停，停用上述计时器并等待本轮结束。回退前先停计时器，通过主站发布器恢复上一版兼容镜像，保留巡检表、跟进记录、审计和两条连接。
