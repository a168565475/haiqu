# 电脑端程序第 2 步：提醒、机器人，停企业微信通知

**目标**：原来发到企业微信的提醒，改在电脑端弹；机器人留在桌面上；后端加一个总开关，能把企业微信通知全停掉。

**方案**：`docs/superpowers/specs/2026-12-30-desktop-app-design.md` 的“提醒”“停掉企业微信通知”“机器人”三节（先读）

**分工**：甲做后端（任务 1），乙做外壳和网页（任务 2–4），两边文件不重叠，同时做。Claude 跑测试、打包、验收。

## 两边都要守的

- 工作区里有别的窗口没提交的改动，只动自己任务里列的文件。要动别的，停下来在回复里说。
- 不提交、不建分支、不加依赖、不加迁移、不连数据库、不读 `.env`、`data`、`backups`、`document`。
- 测试数据全部自己编。界面不加解释性小字。

---

## 任务 1（甲）：企业微信通知总开关

**文件**：`src/backend/config/settings.py`、`.env.example`、`src/backend/apps/wecom/notification_services.py`、`src/backend/apps/procurement/tracking_notifications.py`、`src/backend/apps/wecom/management/commands/process_notification_deliveries.py`、`src/backend/apps/attendance/workbench_services.py`、新建 `src/backend/apps/attendance/notices.py`、`src/backend/apps/wecom/notification_catalog.py` 和 `notification_selectors.py`（只为登记新事件）、`src/frontend-next/src/utils/notificationTarget.ts`（只加新事件的去处）、对应的测试文件。

- [ ] `WECOM_NOTIFICATIONS_ENABLED = env_bool("WECOM_NOTIFICATIONS_ENABLED", True)`。默认开，行为和现在一模一样，现有测试不改就要过。
- [ ] 关着时，`process_delivery` 和 `process_tracking_delivery` 不调企业微信，把这条标成 `SKIPPED`，原因 `WECOM_NOTIFICATIONS_OFF`。先判断开关，再判断企业微信配置，没配好也照样标。手动重试 `FAILED`、`UNCERTAIN` 时也一样不发。
- [ ] **生成通知时不许提前跳过**：`merge_waiting_bom_updates` 和 `expire_task_bom_events` 靠 `PENDING` 的企业微信记录来合并，`_listed_recipients` 靠 `EVENT_STALE` 藏掉被取代的旧消息。
- [ ] 常驻进程 `_watch` 在企业微信没配好时会停下等待；开关关着时不等，照常把待发的标成跳过，业务采购的钉钉和每日提醒照常跑。
- [ ] 重新打开开关后，关着期间的旧通知不会补发。
- [ ] 每晚考勤推送：关着时不发，返回 `{"sent": 0, "skipped_reason": "企业微信通知已停用"}`。
- [ ] 考勤月表提交：不管开关开没开，都给原来那个收件人（还是现在的找法）发一条 ERP 消息，照 `business_purchasing/notices.py` 的写法。标题“{月份} 考勤月表已提交”，正文是现在那几行（不带网址），点开到工资管理那一页。找人不能再要求有企业微信绑定，名字唯一、在职就行。开关开着时企业微信照发。
- [ ] 返回里的 `wecom_notified` 名字不动，意思改成“通知到的人”：ERP 消息发成了就算。
- [ ] 能不能看这条消息：本人能看，还要有工资管理的查看权限；没有权限时照现有做法显示“通知内容不可访问”。

**测试**（写进现有的测试文件，或同目录新文件）：

1. 开着：和现在一样发。
2. 关着：假的企业微信客户端一次都没被调；记录是 `SKIPPED`；ERP 收件箱里这条还在，未读数对。
3. 关着，同一份 BOM 十分钟内改三次：收件箱里只剩最后一条。
4. 关着时处理过的，再打开开关跑一轮，不会发出去。
5. 关着且企业微信没配置：常驻一轮能把待发的清掉，不卡住。
6. 采购跟踪的两种通知，关着也不发。
7. 考勤月表：开和关都有 ERP 消息；收件人没绑企业微信也收得到；同名两个人时不发。

---

## 任务 2（乙）：接口

**外壳文件**：`src/desktop-app/` 里都可以动。
**网页文件**：`src/frontend-next/src/utils/desktop.ts` 和测试；新建 `src/frontend-next/src/components/desktop/`（`desktop-bridge.vue`、`notices.ts`、测试）；`src/frontend-next/src/layouts/base-layout/index.vue`（只加引用和一个标签）；`src/frontend-next/src/store/modules/assistant-messages/index.ts`、`store/modules/menu-todos/index.ts`、`src/frontend-next/src/stores/notifications.ts` 和各自的测试；`src/frontend-next/src/utils/storage.ts`（加一个本机键）。

```ts
interface ErpDesktop {
  version: 2
  onNewVersion(callback: () => void): () => void
  /** 外壳每 30 秒叫一次，收没收起都叫 */
  onHeartbeat(callback: () => void): () => void
  /** 弹一条系统提醒；key 原样带回 */
  notify(notice: { key: string; text: string }): void
  onNoticeClick(callback: (key: string) => void): () => void
  /** null 表示不显示机器人 */
  setRobot(state: { face: 'idle' | 'thinking' | 'answered' | 'unread' | 'offline'; count: number } | null): void
  onRobotClick(callback: () => void): () => void
}
```

- [ ] 第 1 步的外壳还没发给员工，不用照顾版本 1；但 `desktop()` 要改成版本 ≥ 1 就认，每项能力用之前看函数在不在，缺了就当没有。
- [ ] 外壳核对每个参数：`key` 不超过 64 字，`text` 去掉换行、不超过 100 字，`count` 是 0–9999 的整数。不合规的丢掉，不报错。只认主窗口的顶层页面。
- [ ] 心跳由主进程计时，30 秒。电脑睡眠醒来（`powerMonitor` 的 `resume`、`unlock-screen`）马上叫一次，两次至少隔 5 秒。
- [ ] 页面加载、换页、退出登录、跳到登录页时，外壳把机器人收掉、把没点的提醒清掉，等新页面重新报状态。

## 任务 3（乙）：弹提醒

`desktop-bridge.vue` 没有界面，放在 `base-layout` 里，登录后才在。普通浏览器里什么都不做。

- [ ] 有智能体消息的人（`assistant.hasMessages`）：心跳一来就查 `assistant-messages`，不管页面看不看得见。电脑端里原来自己的定时查停掉，免得查两遍。
- [ ] 没有智能体消息的人：心跳一来查铃铛未读数，变多了再取第一页，挑出上次之后来的、未读的。上次看到哪儿按账号存在本机，第一次用从现在算起。
- [ ] 管理员切换成别人身份时，两种都不查、不弹、不显示机器人。
- [ ] 待办件数（`menu-todos`）：心跳时超过 5 分钟就更新，不管看不看得见；来了新消息马上更新一次。
- [ ] 弹什么写成纯函数 `noticesFor(rows, now, held)`，先写测试：
  - 标题照方案“提醒”一节：客户回信只写“客户回信”；盯单、定时报、后台任务写来源名；其余写标题。
  - 一次 1、2 条各弹一条，3 条以上合成“有 N 条新消息”。
  - BOM 资料变更、任务 BOM 全部确认、包材那种 BOM 确认（事件码去后端 `TASK_BOM_EVENTS` 和 `BOM_UPDATED` 查实）：现在有人一天收 100 多条。同一种从最后一条起等 10 分钟没有新的才弹；1 条写标题，多条写“BOM资料变更 4 条”。一直不停也不能永远不弹：从第一条起最多等 30 分钟。
  - 同一条不弹两次，刷新页面、重开程序以后也不会。
- [ ] 正开着消息列表看的时候不弹。主窗口在最前面、人正在用时照弹。
- [ ] 点提醒：主窗口出来；单独一条的，智能体用 `messages.open(id)`，铃铛打开消息面板；合并的打开消息列表。不跳走当前页面，免得丢了填到一半的东西。
- [ ] 登录过期：心跳查到 401，弹一条“登录已过期，请重新登录”，同一次过期只弹一次；自己点的退出登录不弹。断网、5xx 不弹。
- [ ] Windows 里提醒的来源显示“海趣 ERP”和图标 B。

## 任务 4（乙）：桌面机器人

- [ ] 外壳里一个透明、无边框、不进任务栏、不抢焦点、置顶的小窗，64×64，加角标的余量。图从网页的 `assets/assistant/` 复制到 `src/desktop-app/assets/robot/`，样子和网页里的一致：待办件数在右上角，超过 999 写 `999+`。
- [ ] 只在主窗口收起或最小化、网页报了状态时出现；主窗口出来就收掉。
- [ ] 平时放不动的图；有新消息、有新回答时放会动的那张，放一遍停在不动的图上。系统设了“减少动画”就一直不动。
- [ ] 能拖。松手时记住位置；拖动不算点击；屏幕变了、位置跑到外面就回右下角。默认在主屏右下角，让开任务栏。
- [ ] 点一下：主窗口出来，网页那边和点网页里的小助手一样（有新消息看消息，否则打开聊天窗）。
- [ ] 右键：“打开”“不显示机器人”。托盘菜单加一项“显示机器人”（打勾），关了记住。
- [ ] 小窗用自己的 preload 和本地页面，不联网；IPC 照样核对来源。

## 容易出毛病、必须有测试或在回复里交代的

1. 早上开机，攒了一夜的消息：合成一条，不刷屏。
2. 换账号登录：前一个人的消息、件数、机器人都不留，也不弹给后一个人。
3. 收起一整天再打开：没有越积越多的定时器或提醒对象。
4. 睡眠醒来网还没通：不弹登录过期。
5. 智能体关了总开关（`enabled` 为假）时，有权限的人也退到用铃铛那一份。

## 验收（Claude 做）

1. 后端在隔离副本里跑 `apps.wecom`、`apps.attendance`、`apps.procurement`、`apps.boms` 里和通知有关的测试；网页跑新测试、相关旧测试、类型检查；外壳跑全部测试。
2. 看代码，对照开工前的 `git status`。
3. Mac 上用假页面跑：收起后 30 秒心跳、弹提醒、点提醒、机器人出现和拖动、换账号、登录过期。
4. 打安装包。用户在 Windows 上试。
5. 上线顺序：后端和网页先上（开关开着，企业微信照发）→ 35 个人装上电脑端 → 用户说停 → 正式站把 `WECOM_NOTIFICATIONS_ENABLED` 设成 False。
