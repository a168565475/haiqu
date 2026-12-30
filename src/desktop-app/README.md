# 海趣 ERP 电脑端

Windows 10/11 x64 入口，1.1.0 增加系统提醒和桌面机器人。网页仍由 ERP 服务器提供。在网页内扫码或用账号密码登录，登录有效期沿用网站。下载用系统“另存为”，网页和旧版的打印仍走系统打印窗口。

## 本机开发与检查

在 `src/desktop-app` 用 Node 24。首次由验收人用 `npm install` 生成锁文件，有锁文件后用 `npm ci`。已有相同依赖时直接运行以下命令。

```sh
npm run type-check
npm test
npm start
```

`npm test` 会先用 TypeScript 编译到 `dist-js/`，再用 `node --test`。没有全局 Node 的本机也可用以下命令。

```sh
NODE="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node"
"$NODE" node_modules/typescript/bin/tsc --noEmit
"$NODE" node_modules/typescript/bin/tsc && "$NODE" --test
```

开发时默认打开已启动的 `http://127.0.0.1:8080`，也可在当前终端设置 `ERP_URL`。HTTP 只接受 127.0.0.1 和 localhost。未打包时不注册开机启动、不查外壳更新。可用 `npm start -- --hidden` 检查后台启动，双击或再启动一次显示主窗口。

网页验收在有依赖的 `src/frontend-next` 环境执行 `pnpm test src/utils/desktop.spec.ts src/components/desktop src/components/assistant/assistant-messages.spec.ts src/store/modules/menu-todos src/layouts/modules/global-header src/layouts/menu-layout.spec.ts`、`pnpm typecheck` 和 `pnpm build`。普通浏览器不启用外壳功能。网页按外壳实际提供的接口启用功能。

## 系统提醒和机器人

- 主窗口每 30 秒收到一次心跳，唤醒和解锁时也会收到，两次至少隔 5 秒。由网页沿用登录会话查消息。点提醒只打开消息或列表，保留当前业务页面。
- 机器人只在主窗口收起或最小化后显示。拖动可换位置，右键可以关闭，从托盘的“显示机器人”可重新打开。位置和开关跟随本机设置。
- Windows 实机验收时核对开机收起、睡眠唤醒、通知中心点击、过期与主动退出、换账号、机器人拖到副屏后拔屏、减少动画。检查通知来源“海趣 ERP”和蓝底白树图标。

## 打 Windows 包

在有打包工具的 Mac 上执行。先在当前终端设置 `ERP_URL` 为经确认的 HTTPS 站点，再运行 `npm run build:win`。不要把正式地址、生成配置或安装包提交到 Git。脚本按站点原点生成 `config.json`，在打包结束时移除。安装包内的配置固定，运行时不再读环境变量。更新地址由 builder 写入 `resources/app-update.yml`，使用同一站点的 `/desktop/`。

脚本会先移除 `release/` 中同版本安装包、对应的 blockmap 和旧的 `latest.yml`。命令失败、日志报错、安装包不足 50 MB、清单缺失或文件名和版本不符都会以非零状态退出。不要用 Linux 容器的产物交付。

验收时核对 `release/win-unpacked/resources/` 下的更新地址、应用归档里的站点和图标。在普通 Windows 账号上选一个带空格的中文目录安装，试扫码、下载、外部链接、托盘收起和开机启动。检查主窗口和子窗口有未保存内容时选“留下”能取消退出，之后关闭主窗口仍收到托盘。用任务管理器禁用开机启动后再升级，确认不会被重新打开。卸载保留登录和设置，移除开机项。

## 发新版

- 网页按原流程发布。外壳每 10 分钟读取一次不带登录 Cookie 的首页。有效 HTML 的 SHA-256 变化后等 30 秒再核对一次，稳定才提示，由员工点击刷新。
- 外壳先提高 `package.json` 的正式版本号并同步锁文件，再重新检查、打包。打包使用 `--publish never`，不会上传。获得上线授权后，先把 `release/haiqu-erp-setup-<版本>.exe` 和对应的 `.exe.blockmap` 放到正式站的 `/desktop/`，最后更新 `latest.yml`。保留旧版本 blockmap 供差分下载。
- 正式包在启动后随机 0–2 小时检查，之后每 24 小时检查。下载成功后从托盘真正退出才静默安装，下次启动核对版本及原安装目录。关窗口只收到托盘。系统关机和注销不拦截，不能保证系统结束进程前完成更新。
- 更新地址未启用或检查、下载失败时查看 Electron 用户数据目录中的 `update.log`，最多 1 MB。该目录还存放 `settings.json` 和持久登录会话，不要随包分发。
