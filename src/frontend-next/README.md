# HiTree ERP 新前端（试迁移）

基础代码来自 [soybean-admin-element-plus](https://github.com/soybeanjs/soybean-admin-element-plus) `main` 分支提交 `e8184e69fc745353a1634f5a6d467bffa7513259`（v1.4.0，MIT，见 `LICENSE`）。已删除模板的演示页面、演示接口、演示账号、Token 登录和多余配置。

与旧前端 `src/frontend` 并行：除客户（含询盘、报价、销售订单、客诉、任务中心）和样品外都已迁移；这两个菜单在新前端隐藏，它们的链接整页跳回旧前端。登录沿用 Django Session + CSRF。

## 运行

```sh
pnpm install
VITE_PROXY_TARGET=http://127.0.0.1:8000 pnpm dev   # 打开 http://127.0.0.1:9527
pnpm typecheck && pnpm lint && pnpm test && pnpm check:erp && pnpm build
```

`VITE_PROXY_TARGET` 是后端地址，`VITE_LEGACY_BASE_URL` 是旧前端地址，`VITE_BASE_URL` 是部署子路径。`.env.*` 只放非机密的构建参数。

这台 Mac 上平时不用上面的命令，用根目录的 `compose.mac.yml`：新界面在 `http://127.0.0.1:8080`，旧前端由 `VITE_LEGACY_PROXY_TARGET` 转到同一个网址的 `/old/` 下，和正式站一样。

## 结构

| 位置 | 内容 |
| --- | --- |
| `src/hooks/use-guided-start.ts` | 空白新建时自动展开第一个下拉或选择窗口 |
| `src/hooks/use-unsaved-changes.ts` | 填到一半离开的提醒 |
| `src/hooks/use-step-guide.ts`、`src/components/guide/` | 操作引导：算出现在该做哪一步，亮框和气泡跟着走；各页的步骤写在自己目录里，点了才加载 |
| `src/store/modules/menu-todos`、`src/layouts/use-menu-todos.ts` | 菜单角标：数字从后端 `apps/core/menu_todos.py` 一次取回，点进去带上筛选；加一项要同时改后端来源和这里的筛选，两边条数必须一致 |
| `src/hooks/use-list-page.ts` | 列表的查询、分页、排序、加载、报错、地址栏保留筛选 |
| `src/components/list/` | 列表页外框、搜索区、表格、状态标签、操作列 |
| `src/components/page/` | 详情和表单页：加载与报错、头部、内容块、只读资料、底部操作栏 |
| `src/utils/format.ts` | 日期（北京时间）、金额、数量显示规则，全站只此一份 |
| `src/layouts/` | 侧栏、二级菜单、页签 |
| `src/styles/css/tokens.css` | 颜色、字体、圆角 |
| `src/router/modules/` | 已迁移页面的路由 |

## 页面写法

- **一个页面一个目录**：`index.vue` 只放界面和接线；状态和提交写成 `use-xxx.ts`；纯计算、字段转换和检查写成普通 `.ts`；界面片段放 `modules/`。
- **业务规则照旧页面搬**：字段、权限判断、校验顺序、提示文字、提交内容、ETag、幂等键都不能变。旧测试里的业务用例要一起迁过来。
- **布局可以重排**：不照搬旧页面。列表用 `ListPage + ListFilters + ListTable`；详情用 `PageState + DetailHeader + PagePanel + FactList`；表单用 `PagePanel`、`.field-grid`、`FormActions`（固定在底部）。
- **明细用表格**：能在表格里直接改的就在表格里改，长文字放展开行，不要一条明细一张大卡片。
- **产品、材料用两行单元格** `TitleCell`：名称在上，颜色、规格、材质在下。
- **一个单元格显示两行时**，给 `ListTable` 加 `class="is-two-line"`。页面里的 scoped 样式进不到 `ListTable` 内部，表格外观只能在组件里加。
- **关键数字放头部**（`DetailHeader` 的 `facts`），不再单独做一排大数字。
- **状态一律用 `StatusTag`**，颜色含义见 `components/list/status-tone.ts`。
- **日期、金额、数量用 `utils/format.ts`，接口报错用 `utils/api-error.ts`**，不在页面里另写。
- **颜色只用 token**（UnoCSS 类 `text-secondary`、`border-line`、`bg-surface` 等，或 `var(--erp-*)`），不写死色值；不用衬线字体、渐变、玻璃效果。
- 参考：列表 `views/customers/list`，详情 `views/production/task-detail`，表单 `views/production/task-edit`。

## 迁移一个页面

1. 在 `src/views/<模块>/` 写页面。列表页参照 `views/customers/list`，只写字段和业务规则。
2. 在 `src/router/modules/` 登记，路由名与旧前端相同；登记后菜单和链接自动改到新页面。
3. 需要旧前端的接口、类型或组件时，把路径加到 `scripts/erp-shared.json` 的 `entries`，运行 `pnpm sync:erp`。
4. 退回旧页面：删掉这条路由登记。

## 共用文件

`scripts/erp-shared.json` 的 `files` 与旧前端逐字节一致，**只在旧前端改，再运行 `pnpm sync:erp`**。`pnpm check:erp` 发现不一致会失败。`overrides` 是新前端自己维护的例外。
