# 加工厂付款周期选填

发布编号为 `20261209-factory-payment-cycle-r1`。委外加工的「加工厂管理」新建档案时付款周期默认为空，可选择月结。编辑已有档案时会带出原值，也可手动清空。

迁移 `outsourcing.0028_optional_factory_payment_cycle` 更新 Django 字段默认值和表单规则。原 PostgreSQL 字段已经能保存空字符串，迁移不改写既有加工厂数据。源码基于正式站 `20261209-packaging-r1`，范围是加工厂表单、写入接口、模型及对应回归用例。正式站发布状态与静态文件校验见服务器 `/opt/haiqu-erp/deployment-logs/20261209-factory-payment-cycle-r1/receipt.json`。
