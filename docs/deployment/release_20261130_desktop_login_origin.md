# 企业微信打开 ERP 首页免登录恢复

桌面版本 `20261130-desktop-login-origin`，从在服 `20261130-punch-role` 的网页镜像更新。桌面应用源码树 `4be1b2e3674abf3307ad7c073622c79486c0df4a`。完整发布清单 `b11ca77f6e8d36297a08d6c388c0fa13b5fd4d5301f6ed0dc6a0dee94245a538`。

原桌面构建缺少 `VITE_API_BASE_URL=same-origin`，登录状态请求落到访问者设备的 localhost:8000。按正式同源设置重建 656 个桌面文件。服务器只更新 web 容器，逐项核对继承的 72 个手机文件、Nginx 配置和其他五个服务的容器身份。没有数据库迁移。

公网桌面首页加载 `/assets/index-DoxSpj-W.js`。使用新浏览器会话验证 Windows 企业微信入口，登录状态请求抵达正式域名，返回 200，随后发起同域企微授权。检查在发送授权请求前截获目标，未要求员工输入密码，未使用真实成员身份取得回调。网站健康正常，手机打卡入口资源与角色版校验值一致。

运行和验收证据位于 `/opt/haiqu-erp/deployment-logs/20261130-desktop-login-origin/`。
