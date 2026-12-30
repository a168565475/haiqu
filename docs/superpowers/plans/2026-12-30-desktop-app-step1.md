# 电脑端程序第 1 步：入口

**目标**：正式版的外壳。装上就有“海趣 ERP”图标，开机自己启动，能登录、下载、打开外部链接，网页和外壳有新版都换得上。提醒、机器人在第 2 步，直接打印在第 3 步。

**方案**：`docs/superpowers/specs/2026-12-30-desktop-app-design.md`（先读）

**样品**：`/Users/yuyun/Workspace/Project/erp-train/18-电脑端样品/`，只读。验过的做法照用（地址判断、IPC 核对、连不上时的页面、托盘图标、打包检查），试验用的东西不带过来（试验结果、试打、测试提醒、查消息）。

**分工**：Codex 写代码；Claude 跑测试、打包、验收；用户在 Windows 上试。

## 必须守的

- 只改这几处，别的文件不动（里面有别的窗口没提交的改动）：
  - `src/desktop-app/`（新建）
  - `src/frontend-next/src/utils/desktop.ts`、`desktop.spec.ts`（新建）
  - `src/frontend-next/src/layouts/modules/global-header/refresh-button.vue`、`refresh-button.spec.ts`（新建），`index.vue`（只加引用和一个标签）
- 依赖版本写死，只许：`electron` 45.8.3、`electron-builder` 26.18.0、`electron-updater` 6.8.11、`typescript` 5.9.3、`@types/node` 24 的一个确定版本。测试用 `node --test`。
- TypeScript，`strict`。编译到 `src/desktop-app/dist-js/`，安装包输出到 `src/desktop-app/release/`；两个目录和 `config.json` 都写进 `src/desktop-app/.gitignore`。
- 正式站地址只从环境变量 `ERP_URL` 来，不写进任何进 Git 的文件，测试里用 `https://erp.example.com`。
- `contextIsolation: true`、`sandbox: true`、`nodeIntegration: false`。每个 IPC 核对来源：正式站地址、顶层页面、已登记的窗口。
- 外壳在这一步不调任何 ERP 业务接口。唯一自己发的请求是看首页变没变，和看外壳有没有新版；都不带登录 Cookie。
- 界面上只有必要的字，不加解释性小字。普通浏览器里网页的样子和行为一点不变。
- 不提交，不建分支。

## 文件（`src/desktop-app/`）

| 文件 | 管什么 |
| --- | --- |
| `src/rules.ts` | 不依赖 Electron 的判断，全部可测 |
| `src/main.ts` | 启动、单实例、接线 |
| `src/erp-window.ts` | 主窗口和子窗口：导航、权限、连不上时的页面、没保存的内容 |
| `src/tray.ts` | 托盘图标和菜单 |
| `src/settings.ts` | 本机设置，存在 userData 的 `settings.json` |
| `src/web-version.ts` | 看网页有没有新版 |
| `src/shell-update.ts` | 外壳自己更新 |
| `src/preload.ts` | 给网页的接口，单文件，不引用别的模块 |
| `assets/` | 从样品的 `assets/` 复制（图标 B） |
| `scripts/build.ts` 或 `.js`、`electron-builder.yml`、`installer.nsh` | 打包 |
| `README.md` | 开发、测试、打包、发新版各怎么做 |

## 任务 1：窗口、登录、链接

- [ ] 从样品搬 `parseErpUrl`、`isErpUrl`、`navigationFor`、`canOpenChild`、`trustedFrame` 和它们的测试。
- [ ] 主窗口记住上次的大小、位置、是否最大化；位置已经不在任何屏幕里时回到主屏。判断写成 `windowBounds(saved, displays) -> Rectangle | null`，先写测试：没存过、正常、那台屏幕拔掉了、存的是坏数据。
- [ ] 登录留得住：固定的持久 session `persist:haiqu-erp`。
- [ ] 网页用 `beforeunload` 拦住离开时（`will-prevent-unload`），弹“还有没保存的内容”，按钮“留下”“离开”，默认“留下”。刷新、从托盘退出、关子窗口都要走到。选“留下”以后，退出要真的取消，托盘和窗口照常能用，下次还能再退。Windows 关机或注销时不弹这个框，不拦关机。
- [ ] 连不上的页面、10 秒重试照样品。只管首次打开；业务页面开着时断网，不换页面、不刷新。
- [ ] 下载走系统的“另存为”。外部链接、`wxwork://`、权限照样品。
- [ ] 右键菜单：输入框里有“剪切、复制、粘贴、全选”，选中文字时有“复制”，图片有“复制图片”；别处不弹。
- [ ] 快捷键：Ctrl+R、F5 刷新；Ctrl 加减、Ctrl+0 缩放，缩放比例记住。不给打开开发者工具，本机开发时除外。
- [ ] 旧页面 `/old/` 和网页里的打印照常走系统打印窗口。

## 任务 2：托盘、开机启动

- [ ] 关闭收到托盘。第一次收起时弹一条系统提醒“海趣 ERP 还开着，在右下角”，只弹这一次。
- [ ] 托盘单击打开主窗口。菜单：“打开”“开机自动启动”（打勾）“退出”，最下面一行灰字版本号。
- [ ] 开机启动第一次运行时默认打开，之后只听用户的：`autoStartAction(settings, system) -> 'enable' | 'none'`，先写测试，覆盖：第一次运行；用户在菜单里关过；用户在 Windows 任务管理器里禁用过（不许再打开）。菜单上的勾显示系统里真实的状态。
- [ ] 开机启动带 `--hidden`，只进托盘不弹窗口。双击图标时，已经在运行就把窗口叫出来。
- [ ] 本机开发和没打包时不登记开机启动。
- [ ] `settings.json` 坏了或写不进去，按默认值走，程序照常开。

## 任务 3：网页有新版

给网页的接口（`window.erpDesktop`，只在正式站地址的顶层页面有）：

```ts
interface ErpDesktop {
  /** 接口版本，加能力时加一 */
  version: 1
  /** 网页有新版时调用；登记时已经知道有新版就立刻调一次。返回取消登记 */
  onNewVersion(callback: () => void): () => void
}
```

- [ ] 外壳记下打开首页时的标记，每 10 分钟不带 Cookie 取一次 `index.html` 比对。用响应正文的 SHA-256，不用 ETag。`versionChanged(first, latest) -> boolean`，取不到（断网、非 200、不是 HTML）当作没变。整页重新加载后重新记。
- [ ] 正式站更新途中会短暂返回维护页或 5xx，不能当成新版：正文里要有 `<div id="app"`，还要连续两次取到同一个新值才算。第二次隔 30 秒取。先写测试。
- [ ] `src/frontend-next/src/utils/desktop.ts`：`desktop(): ErpDesktop | undefined`，网页这边只从这里拿。没有 `window.erpDesktop`、或者版本不认得时返回 `undefined`，不报错。
- [ ] `refresh-button.vue`：平时不渲染。有新版时在顶栏智能体按钮左边出现“有新版，刷新”，点了 `location.reload()`。用现有的顶栏样式变量，颜色用品牌色字，不闪不跳。放进 `index.vue`。
- [ ] `refresh-button.spec.ts`：普通浏览器里不渲染；有新版才出现；点了会刷新；卸载时取消登记。

## 任务 4：外壳更新、打包

- [ ] `electron-builder.yml`：`appId` `com.haiqu.erp.desktop`，名字“海趣 ERP”，x64 NSIS；`oneClick: false`、`perMachine: false`、`allowToChangeInstallationDirectory: true`、`allowElevation: false`；安装界面用简体中文；`artifactName` `haiqu-erp-setup-${version}.${ext}`；图标用 `assets/icon.ico`。卸载时不删登录和设置。
- [ ] 安装时不出现“给所有人装还是给自己装”那一页，直接按当前用户，只留选文件夹。装完可以直接打开。卸载时去掉开机启动登记。
- [ ] 换了安装文件夹以后，自动更新要更新到原来选的那个文件夹。
- [ ] 更新地址是 `<ERP_URL>/desktop/`，generic 方式，打包时写进去。启动后随机等 0–2 小时查一次，之后每 24 小时一次；后台下好，退出时装上，下次启动就是新的，不弹窗打断人。
- [ ] 正式站现在还没有 `/desktop/` 这个目录，会返回首页 HTML。查更新的任何失败（返回 HTML、404、断网、下载一半、校验不对）都只记到本机日志，不弹、不影响用。日志在 userData，最多留 1 MB，不记网址里的参数。
- [ ] 打包脚本照样品：失败退出码不是 0，核对安装包大小，还要核对 `latest.yml` 在、里面的文件名对得上。没给 `ERP_URL` 就不许打正式包。
- [ ] 退出登录或关机装更新时，不能丢没保存的内容：用户选了“留下”，就不装。

## 容易出毛病、必须有测试或在回复里交代的

1. 退出时选“留下”，之后再关窗口还是收到托盘，不会真的退掉。
2. 用户在任务管理器里禁用了开机启动，更新后不会又被打开。
3. 外接屏拔掉，窗口不会跑到看不见的地方。
4. 正式站更新途中，不会冒出“有新版”，刷新后也不会停在维护页。
5. 旧外壳配新网页、新外壳配旧网页，都照常能用。

## 验收（Claude 做）

1. 外壳 `npm test`、类型检查；网页在 8080 的容器里跑新测试、顶栏相关测试和类型检查。
2. 逐个文件看代码；对照开工前的 `git status`，确认没动别的文件。
3. Mac 上连 8080 和假页面跑：没保存时退出、网页有新版、连不上再连上、右键和快捷键。
4. 直接在 Mac 上打安装包，核对包里的文件和地址。
5. 用户在 Windows 上试：选文件夹安装、扫码登录、开机启动、关掉开机启动、下载文件。
6. 都过了再把 `/desktop/` 目录放上正式站，发一个新版本试自动更新。这要用户说上线。
