# 全球猎手「指令搜索」页签 实施计划（M8-T2）

**目标：** 「搜索」弹窗加「指令搜索」页签：选一套现成指令、点选组成一段指令，按搜索方向分几次搜；普通搜索不变。

**做法：** 指令搜索是 `SearchRun` 的第三种类型 `GUIDED`，沿用现有的排队、执行、入库、核验。固定内容放 `guided_options.py`，规则放 `guided.py`，`search.py` 只加分支。

**设计：** [docs/outreach/tasks/M8.md](../../outreach/tasks/M8.md)

## 全局约束

- 普通搜索发给 AI 的内容逐字不变；找同类、自动搜索不变。
- 每个国家 ≤100 家，一次 ≤200 家（国家数 × 家数），单次搜索 ≤ 搜索设置的上限。
- 同一批、同一国家一次只跑一个；找够了后面的标「没搜」。
- 没有真实来源的出处、规模、线索一律不要。
- 「我们的条件」只从知识库「对外事实使用规则」取，取不到就不写。
- 测试只用 fake；不改 `config/settings.py`；不加后台任务；页面不写说明性文字。

## 容易出问题、要有测试的情况

1. 前一次搜索失败或少找了：后一次要补上，不能卡住。
2. 数量比方向少（3 家、5 个方向）：最多搜 3 次，不能有「找 0 家」的搜索。
3. 管理员删光或改坏现成指令：接口拦下，页面仍能手动点选。
4. 上次用过的方向、品类后来没有了：带出时去掉，不报错。
5. 知识库读不了：搜索照常，只是没有「我们的条件」。

## 任务

- [x] **1 数据和固定内容**：`guided_options.py`（`DIRECTIONS`、`SIZES`、`PAINS`、`default_presets()`、`PACK_TERMS`、`COMPANY_SUFFIXES`）；`models.py` 加 `SearchKind.GUIDED`、`SearchRun.direction / batch / step / brief`、`SearchCandidate.proof`、`SearchSettings.guided_presets`；迁移 `0023_guided_search`；`search_options.PRODUCTS` 加夹棉折叠椅、一键聚拢椅。
- [x] **2 排队和执行**：`guided.queue_guided(...) -> list[SearchRun]`、`guided.plan_target(run, config) -> int`、`guided.prompt_lines(run, count) -> list[str]`、`guided.proof(item, sources) -> dict`；`search.claim_next / execute / _prompt / _store_candidates` 加分支。
- [x] **3 接口**：`POST search/guided/`；整页数据加 `guided`；搜索设置可改 `guided_presets`；搜索记录带方向、指令，结果带出处；下载的 Excel 加三列。
- [x] **4 页面**：`src/frontend` 改类型和接口再同步到 `frontend-next`；`use-guided-search.ts`、`modules/guided-form.vue`、`modules/presets-dialog.vue`；弹窗加页签；搜索记录加「方向」；结果弹窗显示指令和出处。
- [x] **5 检查**：获客后端测试、前端类型检查和测试、本机页面走一遍；更新 M8.md、PROGRESS.md、DECISIONS.md；提交到本地分支。
