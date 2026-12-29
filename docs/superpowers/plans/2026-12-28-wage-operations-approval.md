# 工价方案、两级审批、车间员工和引导 实施计划

**Spec:** `docs/superpowers/specs/2026-12-28-wage-operations-approval-design.md`
**做法:** 用户已说“开始改”，在本窗口直接做，主目录 `master`，只提交自己的文件。

## Review Focus

- 两个人同时改同一个方案：后存的人被拦下，提示刷新。
- 同一道工序在一份工价里出现两次、单价不同：不存回方案。
- 指定的总经理以外的超级管理员点批准：被拒绝。
- 厂长批准后车间撤回：退回草稿，总经理的旧通知打不开旧状态。
- 次数填 0、小数、空：不能保存，指出是哪一行。

## 任务

- [x] 1 `workshop_config`：`Operation.unit_price`（18,4，可空）、`times_per_product`（正整数，可空）；`GET/POST operations/scheme/`（`craft`、`name`、`version`、`rows[{id,name,unit_price,times_per_product}]`）；`POST operations/scheme-prices/`；复制方案带上单价次数。测试 `test_operation_scheme.py`。
- [x] 2 `workshop_reporting`：明细收 `unit_price`、`times_per_product`，`declared_price` 由后端相乘；次数大于 1 存 `WageSchemeLinePiecePrice`；接口都返回两项。测试 `test_wage_unit_price.py`。
- [x] 3 `WageFinalApprover`、状态 `PENDING_FINAL`、动作 `FORWARDED`、命令 `set_wage_final_approver`；`approval.py` 提供 `final_approver()`、`can_decide(request, scheme)`；列表 `status=TO_APPROVE`。测试 `test_wage_final_approval.py`。
- [x] 4 `wecom`：事件 `WAGE_SCHEME_FORWARDED` 只发给指定的人；两个待审批事件的卡片打开 `/workshop/wage-approval/<id>?notification=<id>`。
- [x] 5 `frontend-next`：`scheme-editor` 窗口、工价表单两列、存回方案。
- [x] 6 `frontend-next`：`wage-approval` 审批页、列表和详情的两级状态。
- [x] 7 `frontend-next`：员工卡片、批量添加。
- [x] 8 `frontend-next`：五项引导。
- [x] 9 `deploy/server/wecom-workbench`：改回图标的脚本，写明停定时器的步骤；上线说明写明手机跳转要放行审批页。
- [x] 10 全部相关测试、类型检查、构建。8080 页面由用户自己核对，没有在浏览器里实际走过。
