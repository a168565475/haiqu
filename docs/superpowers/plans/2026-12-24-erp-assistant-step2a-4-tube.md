# 第 2a 步第 4 段：喷塑外发建单，单价本人填

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 外协说“HT90008 的前脚管发 200 支去示例明亮喷塑厂，明天发，5 天后回”，出一张“等你填单价”的卡；他在卡上填单价，看到金额，再点确认，才建外发总单。

**Architecture:** 走现有的 `assistant_api/orders.py`（`tube-create` 自己的一条路，靠单据上的 `client_request_id` 防重复）。单价单独存在 `ProposalItem.prices`，卡片的 `parameters / before / after` 里一律没有价格，所以给模型看的内容、下一问的结果、历史，从来源上就碰不到价格。

**Spec:** [2a 总计划](2026-12-24-erp-assistant-step2a.md)，方案 10.6“建喷塑外发单的单价由本人在卡片上填”。

## `apps/assistant` 以外的改动

只有 `assistant_api/orders.py`：`signature_data`、`preview`、`confirm` 多一个可选的 `credential`；审计来源由凭证带入。不传时一切照旧。

## 规则

| 情况 | 怎么办 |
|---|---|
| 谁能用 | 有“新增外发单”或“建喷塑计划”权限的人，和现有规则一样 |
| 部位 | 要他说过；说“全部”就是能发的都发。没选的部位写在卡上：现有规则一个产品的喷塑只能有一张有效总单，漏了的要取消重建 |
| 加工厂 | 要他说过，只能是能做这道工艺的厂。一张卡一家厂，分几家的去页面 |
| 数量 | 没说就按订单需要的数量，卡上写明 |
| 两个日期 | 计划发出、预计回货都要他说 |
| 单价 | 模型的工具里没有这一项。拟卡时先用占位单价把其余各项校验一遍，不对的当场交还模型；报的是单价的错就不交给模型，只说去页面办 |
| 预览 | 占位的、正式的都包一层拒绝写入 |
| 填单价 | 每个部位一格，计价方式也由他选，默认和建单页面一样按平方米，没有喷塑面积的只能按支；没过的原因写在卡上；填完服务器重新预览、签名，卡上出金额和“确认” |
| 改单价 | 点“改单价”重填，重新预览；确认时不收单价 |
| 过期、没执行成 | 重新准备，沿用填过的单价 |
| 测试身份 | 不能填单价，不能确认 |
| 改回 | 不给撤回。没发货前到外发单页面“取消委外总单”；要有取消权限 |

## Review Focus

- 单价漏给模型的每条路：工具结果、`told_later`、回执、历史、搜索、导出、日志、报错文字。
- 填单价时 BOM 变了，或别人先建了总单：不能带着旧资料进到“等你确认”。
- 填好单价的卡，直接拿别的单价去点确认：不起作用。
- 两个窗口一个改单价、一个点确认。
- 按平方米计价，但这个部位没有喷塑面积：当场说清楚，不能建出没有金额的单。

## 任务

- `models.py`：状态加 `PRICING`；`ProposalItem.prices`。迁移 `0009`。
- `tube_tools.py`：工具 `create_tube_order`；`run_tube`；卡片上的单价行和金额。
- `proposals.price(actor, pk, prices)`，接口 `POST proposals/<编号>/price/`。
- 前端 `proposal-prices.vue`；单据类型 `OUTSOURCING` 的刷新。
- 虚构数据：HT90008，两个部位，没发过。A10 改用它。不考试。
