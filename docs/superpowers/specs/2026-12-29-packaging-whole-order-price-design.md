# 包材按整单计价

用户 2026-12-29 提出并同意：说明书这类包材，不按数量算，这张单一口价（比如 180 元）。只做包材。

## 规则

- 填写包材采购时，每一样包材自己选“按数量”或“按整单”，默认按数量。按整单填总价，最多两位小数，数量照填，仓库按数量收。
- 几张任务单合在一行买的，总价按各单数量分到分，加起来正好等于总价；小到分不开就不让提交。
- 采购单上数量照写，单价写“整单”，金额写总价。
- 财务：一样包材只出一笔应付，货到齐才能核价；分批到不重复收，多送不加钱。退货的不算到，补回来才算到齐。
- 少送又不补：跟单在包材采购单上点“完成采购”，财务填谈好的金额和供应商终交依据结掉。

## 实现

- 不加数据库字段，借用“按套计价”的存法：`calculation_snapshot.set_pricing = {anchor_id: 自己, quantity: 1, unit_price: 总价, whole_order: true}`，`unit_price` 空、`amount` 是总价。校验在 `procurement/set_pricing.py`。
- 应付沿用套餐那套（`finance/purchase_payable_packages.py`、`purchase_payable_services.py`），`set_snapshot.whole_order` 标出来，单位写“整单”。
- 包材没有单张订单的“完成”，所以整单计价认总单的手动完成（`_group_completion`），完成时刷新应付。
