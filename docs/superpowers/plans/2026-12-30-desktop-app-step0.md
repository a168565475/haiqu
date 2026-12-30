# 电脑端程序第 0 步：样品

**目标**：做一个试完就扔的 Windows 样品，在真电脑上回答五件事：装不装得上、扫码能不能登录、收起后提醒多久能弹、四种单子怎么打才和现在一样、占多少内存。

**方案**：`docs/superpowers/specs/2026-12-30-desktop-app-design.md`（先读，尤其“怎么做”和“分步”的第 0 步）

**分工**：Codex 写代码；Claude 跑测试、打包、验收；用户在真 Windows 电脑上试。

## 必须守的

- 只在 `/Users/yuyun/Workspace/Project/erp-train/18-电脑端样品/` 里写文件。`/Users/yuyun/Workspace/Project/erp` 只读，一个字都不改。
- 样品**不改网页**。要网页配合的地方，由样品在页面打开后注入。
- 正式站地址不写进任何文件，打包时用环境变量 `ERP_URL` 给，写进打出来的包里；没给就用 `http://127.0.0.1:8080`。
- 依赖只许 `electron` 45.8.3、`electron-builder` 26.18.0，版本写死。用普通 JavaScript（CommonJS），不加编译步骤。测试用 Node 自带的 `node --test`。
- `contextIsolation: true`、`sandbox: true`、`nodeIntegration: false`。每个 IPC 都核对发送方：ERP 那几个只收正式站地址的顶层页面，样品自己的小窗只收样品自己的文件。
- 对 ERP 只读：除了页面自己发的，样品只许 `GET /api/v1/assistant/messages/`。
- 日志和结果里不许有姓名、单号、消息标题、正文、Cookie；只记时间、次数、状态码、打印机名、单子种类。
- 界面文字用中文大白话，不加解释性小字。

## 文件

| 文件 | 管什么 |
| --- | --- |
| `package.json`、`electron-builder.yml` | 版本、脚本、Windows x64 NSIS 安装包（按当前用户安装，不要管理员） |
| `scripts/write-config.js` | 把 `ERP_URL` 写成 `src/config.json`；只收 https，或 127.0.0.1 / localhost 的 http |
| `src/rules.js` | 不依赖 Electron 的判断，全部可测 |
| `src/main.js` | 窗口、托盘、单实例、接线 |
| `src/preload.js` | ERP 页面用的：查消息、接管打印 |
| `src/printing.js` | 三种打法 |
| `src/print-window.*`、`src/result-window.*` | 试打小窗、试验结果小窗（各自的 html 和 preload） |
| `test/rules.test.js` | 测试 |
| `README.md` | 怎么打包；用户在 Windows 上按什么顺序试（一页以内） |

## 任务 1：窗口和地址

`src/rules.js`：

- `parseErpUrl(text) -> string`：返回 origin；不合规就抛错。
- `isErpUrl(url, origin) -> boolean`
- `navigationFor(url, origin) -> 'stay' | 'external' | 'deny'`：正式站 `stay`；`https://login.work.weixin.qq.com`、`https://open.work.weixin.qq.com` 是扫码要用的，`stay`；其他 `https:` 和 `wxwork:` 是 `external`；`http:`、`file:`、`javascript:`、`data:` 和解析不了的 `deny`。主机名要完全相等：`https://正式站.evil.com`、`https://正式站@evil.com` 都不能当成正式站。

- [ ] 先写上面每一条的测试，再实现。
- [ ] 主窗口打开 ERP；顶层跳转和新开窗口都走 `navigationFor`。新开窗口是正式站或页面自己的 `blob:` 就开子窗口（同样的安全设置），`external` 交给系统，其余不开。
- [ ] 只开一个：第二次启动把已有的窗口叫出来。点关闭是收到托盘；托盘菜单有“打开 ERP”“试验结果”“选一个 PDF 来打”“弹一条测试提醒”“退出”。
- [ ] 登录要能留住：用固定的持久 session，重开不用重新登录。
- [ ] 权限请求默认拒绝，只放行剪贴板写入。下载走系统默认的保存窗口。
- [ ] 打不开首页（断网、5xx）时显示“连不上 ERP”和“重试”，每 10 秒自动再试。
- [ ] Windows 上设好 AppUserModelId，要和安装包的 `appId` 一样，否则提醒弹不出来。

## 任务 2：收起后的提醒

- `isDue(now, lastCheckedAt) -> boolean`：满 50 秒返回 true。
- `noticeFor(rows) -> string | null`：0 条 `null`；1、2 条弹 `rows[0]` 的说法；3 条以上“有 N 条新消息”。一条的说法：`source` 是 `ERP` 且不是客户回信的用 `title`；客户回信弹“客户回信”；其余用 `source_label`。客户回信的 `event_code` 去 `erp/src/backend/apps/wecom/notification_catalog.py` 查实。

- [ ] 先写测试：49 秒 false、50 秒 true；上面每一种消息各一条；客户回信的公司名不会出现在结果里。
- [ ] `preload.js` 每 15 秒看一次 `isDue`，到了就带登录去 `GET /api/v1/assistant/messages/?after=<样品启动时间或最新一条的 created_at>`。不设 `backgroundThrottling`，保持默认，要测的就是它。返回的结构看 `erp/src/frontend-next/src/types/assistant.ts` 和 `store/modules/assistant-messages`。同一条不弹两次。
- [ ] 401、403、断网都不弹、不报错，只记状态码，下次照查。
- [ ] 点提醒：把主窗口叫出来。样品里不用打开那条消息。
- [ ] 记下窗口收起期间相邻两次检查的间隔，给试验结果用：次数、最长、平均。

`sandbox: true` 的 preload 不能 `require` 自己的文件，`rules.js` 里要用到的判断放主进程做，或由主进程传过去。

## 任务 3：打印

单子种类：`approval` 审批单、`outsourcing` 外发加工单、`spray` 喷塑计划、`bom` BOM。先读 `erp/src/frontend-next/src/` 下的 `utils/print-pdf.ts`、`components/outsourcing/OutsourcingPrintDialog.vue`、`components/outsourcing/OutsourcingPrintDocument.vue`、`components/boms/BomPrintDocument.vue`、`views/boms/edit/index.vue`、`views/boms/preview/index.vue`、`views/finance/approval-print/`。

- `paperFor(kind) -> { pageSize: 'A4', landscape: boolean }`：只有 `bom` 是横的；`approval` 不走它，逐页看 PDF。

- [ ] 先写 `paperFor` 的测试，种类不认得要抛错。
- [ ] 在 ERP 页面的主世界接管 `window.print`：判断是哪种单子，打开试打小窗。认不出种类的（包括 `/old/`）走原来的系统打印。
- [ ] 审批单是 PDF 放进隐藏 iframe 再打。只在审批打印那个页面上截下这份 PDF 交给试打小窗，不能再弹一次系统打印；别处下载 PDF 不受影响。
- [ ] 试打小窗：单子种类、打印机（`getPrintersAsync`）、打法、按钮“打印”“存成 PDF 看看”。打法有：
  - 网页直接打：`webContents.print({ silent: true, deviceName, printBackground: true, ...paperFor(kind) })`
  - 先转 PDF 再打：`printToPDF({ preferCSSPageSize: true, printBackground: true })`，再在隐藏窗口里打这份 PDF
  - 审批单和“选一个 PDF 来打”只有 PDF 这一种
- [ ] 打 PDF 前等它真正显示完，不能打出白纸。横竖混着的 PDF，每一页都要按自己的方向完整落在 A4 里。做不到就在回复里直说，不许糊弄。
- [ ] 失败要在小窗里显示原因，能换打印机再打。打印机没有一台时写“这台电脑没装打印机”。
- [ ] 临时 PDF 放系统临时目录里自己的文件夹，打完或关窗就删；启动时清掉上次剩下的。

## 任务 4：试验结果

- `summarize(gaps) -> { count, longest, average }`，空数组全是 0。先写测试。
- [ ] “试验结果”小窗：Windows 版本、内存总量、样品占用（`app.getAppMetrics()` 各进程的 `workingSetSize` 相加，显示 MB）、收起后的检查次数和最长、平均间隔、最近一次状态码、每次打印的种类、打法、打印机、成功或原因。按钮“存到桌面”，存成 txt。

## 容易出毛病、必须有交代的

1. 装了样品后没登录就收起：不弹、不报错、不刷请求。
2. 登录过期：状态码记 401 或 403，页面照网页自己的规矩回登录页。
3. 打印机中途拔掉：小窗说清楚，不卡死。
4. 连点两次打印：只打一份。
5. 正在扫码时跳转：不能被 `navigationFor` 拦住，跳回正式站后留在主窗口。

## 验收（Claude 做）

1. 在 Node 24 容器里装依赖、跑 `npm test`，全过。
2. 逐个文件看代码，对照“必须守的”，确认 `erp` 仓库没被动过。
3. 在 Mac 上用同一版 Electron 连本机 8080 跑一遍：登录、收起后的检查间隔、四种单子“存成 PDF 看看”、混着横竖的 PDF。
4. 打出 Windows 安装包，查清楚包里只有该有的文件。
5. 交给用户在真 Windows 上试；这一步通过前，不能说样品成了。
