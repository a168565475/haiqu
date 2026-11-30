# 2026-11-30 耗材历史台账导入准备

正式版本 20261130-consumable-history-f4c9，运行源码 caca2abd0bbdab9cc7882c975c25b6b19f8cc3b0。应用 inventory.0042_consumable_history。历史记录可保留空单价、原经办人姓名、收发日期和工作表行号。根据两张收发表按名称、规格和单位对账，缺少唯一库存单位、库存不足或源值与已导记录有冲突时停止整批写入。

在 Django 项目入口以原始 XLSX 运行 python manage.py import_consumable_ledger WORKBOOK.xlsx 预检。出库另一个文件时追加 --outbound-workbook OUTBOUND.xlsx。写入时添加 --apply，逐文件按顺序添加预检回执中的 --expected-sha256，并添加 --audit-employee-code 指定有审计权限的有效员工。每笔保存原工作表行号和原单元格值，重复执行相同文件回报已导入行数。

6 项后端专项、Django 配置检查、迁移漂移检查、OpenAPI 检查和 91 项前端导航测试通过，前端类型检查与生产构建通过。线上只读核对迁移已应用，耗材入口和新资源可访问。当次正式库回读历史入库 0 笔、历史出库 0 笔。原工作簿导出受限，实际业务入账等待两张可核对的原表。

候选构建因后端镜像叠层达到上限重试。核对上上版基础镜像、运行配置及文件来源后，合并两批耗材文件到单层构建，正式版本复核通过。
