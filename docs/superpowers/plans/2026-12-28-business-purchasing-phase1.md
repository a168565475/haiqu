# 业务采购第一期 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 业务员在 ERP 录一次订单，就能下载 PDF 和 Excel 合同；返单靠复制。

**Architecture:** 新建独立 Django 应用 `apps.business_purchasing`，只依赖 `core`、`organizations`、`files`、`audit`、`access_control`。订单整单保存（产品、颜色行、批次、条款、附图一次提交），生成合同时存快照，PDF 和 Excel 只读快照。新前端加一组菜单和页面。全部放在 `BUSINESS_PURCHASING_ENABLED` 后面。

**Tech Stack:** Django 5.2 + DRF、PostgreSQL、reportlab、openpyxl；Vue 3 + TypeScript + Element Plus（`src/frontend-next`）。不加依赖。

**Spec:** `docs/superpowers/specs/2026-12-28-business-purchasing-design.md`

**执行方式：** 在本窗口里按顺序做，做完请一个没参与的审查看全部改动。用户已同意“写完计划就开工”。

## Global Constraints

- 和工厂采购完全独立：不 import `apps.procurement`、`apps.finance`、`apps.samples`；没有指向它们的外键。字体文件按路径读取 `apps/procurement/fonts`，不改它。
- 公开仓库：代码、测试、文档、提交说明里没有真实公司名、人名、电话、金额和合同条款原文。测试用“甲公司”“一号工厂”。
- 数据库只加新表。对本机库和正式站执行迁移前先问用户；测试只用自己的临时测试库。
- `BUSINESS_PURCHASING_ENABLED` 默认 `False`：接口 404，菜单不出现。
- 金额 Decimal：单价 4 位小数，金额 2 位小数，`ROUND_HALF_UP`。只有人民币。
- 写操作：Session + CSRF、`If-Match`（`core/api/concurrency.py`）、审计（`core/audit.py`）。新建带 `Idempotency-Key`。
- 页面照 `DESIGN.md` 第 10 章和 `src/frontend-next/README.md`；不加说明性小字；页面上不出现“快照、幂等”这类词。
- 共用文件只加几行：`config/settings.py`、`core/api/urls.py`、`core/views.py`、`core/serializers.py`、`access_control/catalog.py`、`access_control/presentation.py`、前端 `sidebarMenu.ts`、`routes.ts`、`types/auth.ts`、`.env.example`。别的窗口有未提交改动的文件，提交时只暂存自己的那几行。
- 不提交，直到整期做完并且用户同意。

测试命令（只跑本模块，独立测试库，跑完自动删）：

```bash
docker compose -f compose.mac.yml exec -T -e POSTGRES_TEST_DB=test_haiqu_bizpur backend python manage.py test apps.business_purchasing --noinput
```

## Review Focus

- 从 Excel 粘贴的数字带千分位、货币符号、空格（`¥1,200.00`）→ 正常识别；认不出的格子标红，不悄悄变成 0。（Task 7）
- 品名、规格里有 `<b>`、`&`、换行、以 `=` 开头 → PDF 正常显示原文，Excel 里是文字不是公式。（Task 5）
- 规格或条款特别长、产品很多 → 合同自动分页，不报错、不截断。（Task 5）
- 两个人同时改一张订单 → 后保存的提示刷新，已填内容还在。（Task 4、7）
- 图片被删或损坏 → 合同照样出，图片位置留空。（Task 5）

## 文件

后端 `src/backend/apps/business_purchasing/`：

| 文件 | 负责 |
| --- | --- |
| `apps.py`、`models.py`、`migrations/0001_initial.py` | 表 |
| `permissions.py` | 权限码、开关、`can(request, code)`、`visible_orders(request)` |
| `payment_terms.py` | 六种付款方式、定金计算、第五条文字 |
| `pricing.py` | 行金额、合计 |
| `suppliers.py`、`settings_services.py`、`orders.py` | 写入服务 |
| `order_checks.py` | 生成合同前的检查 |
| `selectors.py` | 列表、筛选、上次价 |
| `contracts.py`、`contract_pdf.py`、`contract_xlsx.py` | 合同快照、版本、两种输出 |
| `files.py` | 上传、下载、可见性 |
| `api/serializers.py`、`api/views.py`、`api/urls.py` | 接口，前缀 `/api/v1/business-purchasing/` |
| `management/commands/import_biz_template.py` | 从本机 JSON 导入购货单位和条款 |
| `tests/` | `support.py` 夹具和各任务测试 |

前端 `src/frontend-next/src/`：`api/businessPurchasing.ts`、`types/businessPurchasing.ts`、`router/modules/business-purchasing.ts`、`views/business-purchasing/{order-list,order-edit,order-detail,supplier-list,settings,shared}/`。

---

### Task 1: 应用、表、开关和权限

**Files:** Create `apps.py`、`models.py`、`permissions.py`、`migrations/0001_initial.py`、`tests/support.py`、`tests/test_access.py`；Modify `config/settings.py`、`.env.example`、`core/api/urls.py`、`core/views.py`、`core/serializers.py`、`access_control/catalog.py`、`access_control/presentation.py`

**Interfaces — Produces:**
- 模型：`BuyerCompany`、`BizSupplier`、`BizSupplierPhoto`、`ContractTemplate`、`ContractTemplateVersion`、`StaffAlias`、`BizOrder`、`BizOrderProduct`、`BizOrderProductImage`、`BizOrderLine`、`BizOrderBatch`、`BizBatchQuantity`、`BizOrderAttachment`、`BizContractVersion`、`BizMutationKey`、`BizUpload`。字段按方案第 4 节；第二期的表这次不建。
- `BizOrder` 角色字段：`salesperson`、`purchaser`、`order_follower`、`inspector`、`created_by`。
- 枚举：`OrderStatus{DRAFT,ACTIVE,COMPLETED,CANCELLED}`、`DeliveryKind{DATE,AFTER_READY,BATCHES,TEXT}`、`PaymentTerm{FULL_MONTHLY,FULL_ON_DELIVERY,D20_ON_DELIVERY,D20_MONTHLY,D30_ON_DELIVERY,D30_MONTHLY,OTHER}`、`AttachmentUse{APPENDIX,ARCHIVE,SIGNED}`。
- 权限码 `BUSINESS_PURCHASING_PERMISSIONS`：`view_bizorder`、`change_bizorder`、`follow_bizorder`（范围 OWN、ALL）；`view_bizsupplier`、`change_bizsupplier`、`view_bizsupplieraccount`、`manage_bizsettings`（范围 MODULE）。
- `can(request, code: str) -> bool`；`visible_orders(request, code="view_bizorder") -> QuerySet[BizOrder]`：超级管理员或 ALL 看全部，OWN 看六个角色字段里有自己的，否则空。
- `BusinessPurchasingEnabled`：开关关着时抛 `NotFound`。
- 登录信息多一项 `business_purchasing_enabled`。

- [x] 写测试 `tests/test_access.py`：
  - `test_everything_is_404_when_disabled`：`override_settings(BUSINESS_PURCHASING_ENABLED=False)`，超级管理员 `GET orders/`、`suppliers/`、`settings/` 都是 404。
  - `test_own_scope_sees_only_related_orders`：OWN 的员工分别作为六个角色各一单，加一单无关的；`visible_orders` 返回 6。
  - `test_all_scope_and_superuser_see_everything`：都返回 7。
  - `test_no_grant_sees_nothing`：接口 403。
  - `test_permissions_are_in_catalog`：六个权限码都在 `catalog()`，`module_name == "业务采购"`，`view_bizorder` 的 `scopes == ("OWN", "ALL")`。
- [x] 跑，确认失败。
- [x] 建模型和迁移（`makemigrations business_purchasing`），约束：`quantity > 0`、`unit_price >= 0`、星级 1–5 或空、供应商和购货单位全称唯一、模板版本 `(template, version_number)` 唯一、合同版本 `(order, version_number)` 唯一、`AFTER_READY` 必有天数。
- [x] 登记权限、开关、接口前缀。
- [x] 跑本模块测试和 `apps.access_control.tests.test_presentation_catalog`、`apps.core.tests.test_auth_api`，全过。`makemigrations --check --dry-run` 无漂移。

### Task 2: 供应商和文件

**Files:** Create `files.py`、`suppliers.py`、`api/*`、`tests/test_suppliers.py`、`tests/test_files.py`

**Interfaces — Produces:**
- `POST uploads/`（`kind` = `image` | `document`）→ `{id, name, content_type, url}`；`GET files/{id}/` 按可见性返回。
- `claim_file(file_id, employee) -> BusinessFile`：只能用自己刚传的，或本来就在这张单上的文件。
- `suppliers/` 列表、详情、新建、修改、`{id}/disable/`、`{id}/enable/`。列表筛选 `q`（全称、简称、联系人、擅长产品）、`is_disabled`。
- 供应商输出：`account: {holder, bank, number, masked: bool}`；没有 `view_bizsupplieraccount` 时 `number` 只有 `****` 加后四位。
- 有 `change_bizsupplier` 没有账户权限的人：账户为空时能录；已有时提交账户字段返回 403，不提交则其他字段照常保存。

- [x] 写测试：
  - `test_account_is_masked_without_permission`：账号 `6222000011112222`，返回 `****2222`，整个响应文本里没有完整账号，审计记录里也没有。
  - `test_first_account_entry_allowed_then_locked`：第一次 200，第二次改账号 403，改电话 200。
  - `test_same_full_name_rejected`：前后空格不同也算同名，400。
  - `test_ratings_must_be_1_to_5_or_empty`：0、6 → 400；空 → 200。
  - `test_stale_etag_returns_412`。
  - `test_supplier_photo_needs_supplier_permission`：没有查看权限的人下载 403 或 404。
  - `test_cannot_attach_someone_elses_upload`：400。
  - `test_executable_renamed_to_png_rejected`：400。
- [x] 跑，确认失败 → 实现（上传用 `files/uploads.py` 的 `save_scanned_image`、`save_scanned_document`，目录 `business_purchasing/`）→ 跑，全过。

### Task 3: 设置：购货单位、条款、代号

**Files:** Create `payment_terms.py`、`settings_services.py`、`management/commands/import_biz_template.py`、`tests/test_settings.py`、`tests/test_payment_terms.py`

**Interfaces — Produces:**
- `TERMS: dict[PaymentTerm, Term(label, deposit_percent, timing)]`，标签和方案 5.3 一字不差。
- `default_deposit(term, total: Decimal) -> Decimal | None`
- `payment_clause(term, *, taxed: bool, sentences: dict, deposit: Decimal | None, total: Decimal, custom: str = "") -> str`：定金等于比例算出的数时用句子模板；改过的用“定金 X 元，余款 Y 元”；`OTHER` 返回 `custom`。
- 模板版本内容 `content`：`{"clauses": [{"key", "title", "body"} × 9], "payment_sentences": {term: {"taxed", "untaxed"}}, "overridden_sentence": {"taxed", "untaxed"}, "footer"}`；变量只认 `{交期}`、`{付款方式}`、`{寄回地址}`。
- `current_template() -> ContractTemplateVersion | None`
- `settings/` 汇总、`buyers/`、`template/`（GET 当前版，POST 存新版）、`staff-aliases/`；`options/` 给录入页用：购货单位、供应商、员工（姓名、代号）、付款方式。
- 命令 `import_biz_template --file 路径 [--execute]`，默认只预览。

- [x] 写测试：
  - `default_deposit(D20_ON_DELIVERY, 88000.00) == 17600.00`；`FULL_MONTHLY → None`；`D30_MONTHLY, 0.01 → 0.00`。
  - 不含税的句子不含“发票”；定金改成 20000 时，文字里有 `20,000.00` 和 `68,000.00`，没有 `20%`。
  - 模板存一次变第 2 版，旧版内容不变；写了不认识的变量 `{交货期}` → 400；少一条 → 400。
  - 没有 `manage_bizsettings` 的人 POST → 403，但 `options/` 能读。
  - 命令不带 `--execute` 时数据库没变。
- [x] 跑，确认失败 → 实现 → 跑，全过。

### Task 4: 订单

**Files:** Create `pricing.py`、`orders.py`、`order_checks.py`、`selectors.py`、`tests/test_orders.py`、`tests/test_order_copy.py`、`tests/test_last_price.py`

**Interfaces — Produces:**
- `line_amount(quantity: int, unit_price: Decimal) -> Decimal`；`order_totals(order) -> {quantity, cartons, amount}`，样品行不算进数量和件数。
- `save_order(request, data, order=None) -> BizOrder`：按 `id` 更新已有的产品、颜色行、批次，没有 `id` 的新增，缺的删除。
- `copy_order(request, source) -> dict`：返回未保存的草稿内容，不落库。
- `contract_problems(order) -> list[{"field", "message"}]`，规则见方案 5.2。
- `last_prices(request, supplier_id, product_name) -> {"same_supplier": [...≤5], "others": [...≤5]}`；自己看不到的单子不带 `order_no`。
- `orders/`（列表、详情、新建、修改、删草稿）、`{id}/copy/`、`{id}/complete/`、`{id}/reopen/`、`{id}/cancel/`、`last-prices/`。列表筛选 `q`、`supplier`、`salesperson`、`order_follower`、`status`、`original`、`delivery_from`、`delivery_to`。
- 详情带 `allowed_actions`、`changed_clauses`、`duplicate_orders`、`contract_outdated`。

- [x] 写测试：
  - 两个产品三个颜色行存进去，读出来顺序和金额一致；`line_amount(3, 0.3333) == 1.00`。
  - 样品行 1 个、单价 0：合计数量不变。
  - 改一行颜色，其余行的 `id` 不变；删一行后它的批次数量一起删。
  - 客户端传来的 `amount`、`total` 被忽略。
  - 别的订单的行 `id` 传进来 → 400。
  - 草稿缺任何字段都能存；`contract_problems` 分别报出：交期早于签约日、批次合计不等于行数量、数量为空、付款方式“其他”没写内容、供应商已停用。
  - 复制结果没有 `order_no`、签约日期、交期、批次、附件、正本；有产品、规格、图片、单价、条款；行没有 `id`。
  - OWN 员工复制、查看、修改无关订单 → 404；查上次价时看得到价格，`order_no` 为 `null`。
  - 同一 `Idempotency-Key` 提交两次只建一张。
  - 旧 `If-Match` → 412。
  - 已取消、已完成的不能改 → 409；取消没填原因 → 400；重新打开没填原因 → 400。
- [x] 跑，确认失败 → 实现 → 跑，全过。

### Task 5: 合同

**Files:** Create `contracts.py`、`contract_pdf.py`、`contract_xlsx.py`、`tests/test_contracts.py`

**Interfaces — Produces:**
- `contract_snapshot(order, version_number) -> dict`：印在合同上的全部文字、数字和图片文件 `id`；**不含**内部备注、产品内部备注、上次价、星级、收款账户。
- `generate_contract(request, order) -> BizContractVersion`：有 `contract_problems` 时 400；第一次生成把草稿变成进行中；内容没变不出新版。
- `build_contract_pdf(snapshot: dict, images: dict[str, Path]) -> bytes`、`build_contract_xlsx(snapshot, images) -> bytes`。
- `contract_filename(snapshot, extension) -> str`：`订单号-数量品名-业务代号-供应商简称`，去掉 `/ \ : * ? " < > |`。
- `{id}/contracts/`（POST 生成、GET 列表）、`{id}/contracts/{n}/pdf/`、`/xlsx/`、`{id}/preview/`（草稿 PDF，带“预览”水印，不存版本）、`{id}/original/`（登记正本、传扫描件、撤回）。

- [x] 写测试（PDF 用 `pypdf` 抽文字前先查依赖里有没有；没有就检查传给排版的数据和页数，不加依赖）：
  - 快照的 JSON 里搜不到内部备注、星级、账号的特征字符串。
  - 改订单后旧版本重新下载，内容和原来一样；`contract_outdated` 为真；重新生成得第 2 版，正本状态变回未收到。
  - 员工有代号印代号，没有印姓名。
  - 品名 `=1+1`、`<b>粗</b> & 换行\n二` 在 Excel 里原样是字符串，`data_type == "s"`；PDF 能生成。
  - 30 个产品、每条条款 3000 字：PDF 能生成且多于 2 页。
  - 图片文件不存在：两种都能生成。
  - 分批 2 批时有批次列；8 批时有单独的批次表。
  - OWN 员工下载无关订单的合同 → 404。
- [x] 跑，确认失败 → 实现 → 跑，全过。
- [x] 用本机 5 份旧合同的内容各生成一份，转成图片，和原件并排逐格看。结果只留在临时目录。

### Task 6: 前端：菜单、供应商、设置

**Files:** Create `api/businessPurchasing.ts`、`types/businessPurchasing.ts`、`router/modules/business-purchasing.ts`、`views/business-purchasing/supplier-list/`、`views/business-purchasing/settings/`；Modify `sidebarMenu.ts`、`routes.ts`、`types/auth.ts`

**Interfaces — Produces:** 路由名 `biz-orders`、`biz-order-create`、`biz-order-edit`、`biz-order-detail`、`biz-suppliers`、`biz-settings`；菜单组 `business-purchasing-management`，标题“业务采购”，第一期只放“订单、供应商、设置”。

- [x] 写测试：开关关着时，超级管理员也没有这组菜单；没有账户权限且已有账号时，账户三项只读显示后四位；星级可以清空。
- [x] 跑，确认失败 → 实现 → `pnpm typecheck && pnpm lint && pnpm test -- business-purchasing`，全过。

### Task 7: 前端：订单

**Files:** Create `views/business-purchasing/order-list/`、`order-edit/`（`index.vue`、`use-order-edit.ts`、`order-model.ts`、`paste-lines.ts`、`modules/{base-fields,product-table,spec-dialog,delivery-payment,clause-panel}.vue`）、`order-detail/`

**Interfaces — Produces:**
- `parsePastedLines(text: string) -> {rows: {color, quantity, cartons, unit_price}[], errors: {row, column}[]}`
- `orderTotals(draft)`、`toPayload(draft)`、`fromDetail(detail)`

- [x] 写测试：
  - `parsePastedLines("灰色\t200\t50\t¥1,200.50")` → 数量 200、单价 `"1200.50"`；`"黑\t三百\t1\t2"` → 第 1 行第 2 列报错，值留原文。
  - 改数量后金额、合计、默认定金跟着变；手改过定金后不再跟着变。
  - 切换交期类型只显示对应的框；选“其他”付款才出现文字框。
  - 保存返回 412 时提示刷新，已填内容还在。
  - 详情 `contract_outdated` 时，下载按钮旁显示“订单已改，合同还是第 N 版”。
  - 复制后光标在订单号。
- [x] 跑，确认失败 → 实现 → 同上命令全过，再 `pnpm check:erp && pnpm build`。

### Task 8: 走通和收尾

- [x] 问用户：能不能给本机库加这批新表、打开本机开关。同意后先备份再 `migrate business_purchasing`。
- [x] 在 8080 上走：建供应商 → 建订单（两个产品、贴图、粘贴颜色行）→ 生成 → 下载两种文件 → 复制成新单 → 改旧单看提示 → 取消。用业务员身份再走一遍，直接敲别人订单的网址打不开。测试数据走完删掉。
- [x] 请独立审查看全部改动，改完再跑一遍本模块测试。
- [ ] 更新 `docs/README.md` 的“正在做的模块”。告诉用户结果，问要不要提交。

## 方案对照

| 方案 | 任务 |
| --- | --- |
| 4.1 基础资料 | 2、3（审批人、提醒天数属于第二、三期） |
| 4.2 订单、4.5 状态 | 4、5 |
| 5.1–5.4 录入和合同 | 3、4、5、7（样品生产任务单属于第二期） |
| 7.1 列表 | 4、7（付款、发票、出货几列第二期补上，第一期不留空列） |
| 7.3 权限、7.4 开关 | 1、2 |
| 11 第一期验收 | 5、8 |
