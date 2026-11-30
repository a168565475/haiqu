# 手机车间菜单独立显示今日报工记录

发布 `20261130-mobile-workshop-report-menu`，运行源码 `ab54b33b3d0a0cac171f1790f82cfbfe6be253de`，服务器清单 SHA-256 为 `0752f0d13fd0722647545ada2b1ef0a077ffe1ffaeeb11dc71dacd0b18a7d8d3`。

手机车间菜单提供独立的「今日报工记录」入口，主管可以直接查看按生产任务归集的员工报工。入口按现有查看权限展示，待核实按明细条数显示。点击进入[今日报工记录](https://erp.cnhitree.com/m/production-report?view=today)，正式提交继续受已有主管权限限制。

发布基线为 `20261130-warehouse-weak-network`，只更换网页容器内的手机文件，并逐项保留上一版的 659 个桌面资源。公网校验包含桌面首页以及 preload-helper、main 两个入口、手机首页包和报工组件。桌面免登录配置、仓库弱网兼容、后端、通知进程和数据库继续使用原版本。本次没有数据库迁移或正式报工写入。运行与清理回执位于 `/opt/haiqu-erp/deployment-logs/20261130-mobile-workshop-report-menu/`。
