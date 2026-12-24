# ERP 服务器部署

## 主站的日常发布

服务器主站通过 [release.py](release.py) 发布已经构建并载入的 ERP 镜像。服务器入口为 `/opt/haiqu-erp/release.py`。脚本持有 `deployment.lock`，始终从 `release-state.json` 和 `runtime.compose.json` 读取当前版本。旧容器标签记录的是创建时的配置路径，不能用来拼装发布参数。旧版 `dc.sh`、历史分层配置和本仓库的首次安装模板已经退出日常发布流程。

### 发布步骤

1. 在 ERP 服务器执行 `python3 -B /opt/haiqu-erp/release.py status`。确认健康正常、没有待处理的清理。第一项是当前版本号，第二、第三项是可回退的整站版本。按当前版本的运行镜像 ID 和 `releases/<版本号>/manifest.json` 准备增量。核查目标应用的源码、测试、迁移计划及私有资产。迁移、环境变更、增加服务等须先单独核对并按项目权限执行，镜像发布器不会做这些操作。
   **智能体有没跑过的迁移时，不管这次上线什么功能，换后端镜像前都要先用新镜像跑 `python manage.py migrate assistant`**，否则每次打开页面都会报错。`config/settings.py` 和 `apps/core/urls.py` 线上有意和主线不同，只能补行，不能覆盖，见 [智能体上线说明](../../docs/assistant/deploy.md)。
2. 保持相同服务名和运行参数。构建后将镜像载入服务器，标签为 `haiqu-erp-server-web:<新版本号>` 或 `haiqu-erp-server-backend:<新版本号>`。上传经核验的 JSON 清单到 `/opt/haiqu-erp/incoming/<新版本号>/manifest.json`，其中包含对应提交、文件摘要和镜像来源。不要把凭据、业务数据放进清单。版本号形如 `20261217-feature-abc123`，不可重用。已有版本的目录和镜像都不能覆盖。
3. 下面的命令在服务器执行。将 BASE、RID 换成本次实际编号。例子只更新网页。主后端与通知进程一起更新时改用 `--services backend notification-worker`。加入企业智能体后，三个要一起更新：`--services backend notification-worker assistant-worker`（第一次加入见 [上线步骤](../../docs/assistant/deploy.md)）。按实际改动选择 `web`、`factory-work-reminders`、`outreach-worker`。如有正在处理的任务，先确认有安全的切换窗口。不要把持久服务加进切换列表。

```sh
python3 -B /opt/haiqu-erp/release.py plan "$RID" --base "$BASE" --services web
# 核对服务、清单、镜像和淘汰版本，取本次输出的 confirm 值。
python3 -B /opt/haiqu-erp/release.py publish "$RID" --base "$BASE" --services web --confirm "$CONFIRM"
python3 -B /opt/haiqu-erp/release.py status
```

4. 发布器在锁内核对计划摘要。若基线、三版历史、镜像、清单、服务或解析出的运行参数有变化，重新核查后再生成计划。切换只作用于指定服务，使用已载入镜像，禁止隐式构建或拉取。发布器核对服务健康、镜像 ID、内存、主站健康接口、非目标容器身份及重启状态。发布后还要核对本次功能和只读公网入口，按本次授权完成 Git 及打包文件清理。
5. 成功后自动轮换三版。每个版本在 `releases/<版本号>/` 留有单独可解析的 `runtime.json` 和 `manifest.json`。上一版的网页可能沿用更早的镜像，共用镜像在最后一个引用消失后才会淘汰。部署回执和淘汰版本的清单进入 `deployment-logs/<版本号>/`。发布器清理核验过的传输清单及独占空目录，其他上传包由打包方按登记清理。代理、数据库、上传附件、备份、审计记录和其他项目不参加轮换。

网页包要在干净目录构建：用 `git archive` 导出目标提交，设 `VITE_API_BASE_URL=same-origin`。直接在开发镜像的 `/app` 里构建，会把旧的 `public/previews` 等文件一起带进发布包。

### 异常处理与回退

- 发布器逐项等待容器就绪。有健康探针的服务必须报告健康，禁用探针的进程必须持续运行，不能重启或发生内存溢出。切换后还会复核整站健康、进程身份及镜像。
- 如果发布器报错后所有目标容器实际已经切换，先核实原计划、回执、镜像和服务健康。保留原上传清单，按原来的 `--base`、`--services` 和 `--confirm` 执行 `python3 -B /opt/haiqu-erp/release.py resume "$RID" --base "$BASE" --services web --confirm "$CONFIRM"`（此例仅更新网页）。续验会重新计算计划并校验非目标服务身份，只在全部一致时完成登记和三版轮换，不启动容器、不执行迁移。部分切换或无法证明原状态时不得续验。
- 切换前会把被替换容器的日志存为 `deployment-logs/<新版本号>/<服务名>.log.gz`，存不下来只提醒，不影响发布。后端每个超过 1 秒或返回 5xx 的请求记一行 JSON（`kind` 为 `slow` 或 `error`，含接口、耗时、查询数、出错位置和被违反的数据库规则，不含业务内容）。查当前容器：`docker logs haiqu-erp-server-backend-1 2>&1 | grep '"kind"'`；查以前的：`zgrep '"kind"' /opt/haiqu-erp/deployment-logs/*/backend.log.gz`。
- 如果切换或健康检查失败，不推进成功版本，不淘汰旧镜像。发布器恢复运行配置文件，实际容器可能已部分切换。先查 `deployment-logs/<新版本号>/release-attempt.json` 与容器实际镜像，确认能使用旧代码兼容当前数据库。按实际授权仅恢复本次已变化的服务。恢复时使用当前成功版的 `runtime.compose.json`，明确项目 `haiqu-erp-server`、项目目录 `/opt/haiqu-erp`、环境文件 `/etc/haiqu-erp/server.env`，加 `up -d --no-deps --no-build --pull never --wait` 和具体服务名。不能直接启动全栈。恢复后复查 status。保留失败现场到查清原因，再按本批次资源登记处理。
- 版本已推进但清理失败时，status 的 `pending_cleanup` 会显示待处理编号。核实占用、目录归属和标签后，运行 `python3 -B /opt/haiqu-erp/release.py cleanup` 重试。不能用全局 prune、强制删除或改写登记文件解决。
- 回退已成功的版本时，先按对应的 `runtime.json` 和状态文件校验目标镜像及配置差异。纯镜像回退将目标镜像 ID 重新标为新的发布编号，按同一流程发布。涉及旧服务集合或环境差异时，需单独核对要停用或恢复的进程及数据兼容性。回退不自动逆迁移或恢复数据库。
- 主站容器日志按每份 10 MB、最多 3 份轮转。代理也已配置相同上限，在容器下次正常重建时生效。

## 首次安装及历史部署资料

以下初始化、旧配置和传输工具仅供参考，现有主站更新使用上面的发布入口。

域名为 `erp.cnhitree.com`，使用现有账号及现有数据副本；本地继续开发。服务器数据库和附件位于 `/srv/haiqu-erp`，与本地后续修改互不自动同步。不得混用旧 CRM 的目录、数据库或服务。

白名单构建目录包含 `backend/`、以 `VITE_API_BASE_URL=same-origin` 新构建的 `frontend_dist/`、本目录复制成的 `deployment/`。服务器环境文件为 `/etc/haiqu-erp/server.env`，权限 `600`；保留原有业务开关及邮件加密密钥，使用独立 Django 密钥和数据库密码。

首次创建空目录后，由迁移步骤导入现有数据与附件；不创建额外账号。`media` 需归 UID/GID `10001:10001` 所有，`staticfiles` 需归该用户且允许 Nginx 读取。

镜像当前在本地按白名单 context 构建，再通过 `docker load` 载入服务器；服务器使用 `up -d --no-build`，未来需要在服务器构建时再检查 Buildx。

```sh
install -d -o 70 -g 70 -m 0700 /srv/haiqu-erp/postgres
install -d -m 0750 /srv/haiqu-erp/redis /srv/haiqu-erp/clamav
install -d -o 10001 -g 10001 -m 0750 /srv/haiqu-erp/media
install -d -o 10001 -g 10001 -m 0755 /srv/haiqu-erp/staticfiles
cd /opt/haiqu-erp/releases/<版本号>/context
export ERP_ENV_FILE=/etc/haiqu-erp/server.env ERP_BUILD_CONTEXT="$PWD" RELEASE_TAG=<版本号>
docker compose --env-file "$ERP_ENV_FILE" -f deployment/compose.yml config --quiet
docker compose --env-file "$ERP_ENV_FILE" -f deployment/compose.yml up -d --no-build postgres redis clamav
# 完成数据导入后，明确执行一次迁移；应用启动不会自动 migrate。
docker compose --env-file "$ERP_ENV_FILE" -f deployment/compose.yml run --rm backend python manage.py migrate --noinput
docker compose --env-file "$ERP_ENV_FILE" -f deployment/compose.yml up -d --no-build
docker compose --env-file "$ERP_ENV_FILE" -f deployment/compose.yml ps
```

外层 HTTPS Nginx 仅代理到 `127.0.0.1:18080`，必须覆盖 `Host` 并传入 `X-Forwarded-Proto https`。内层保留该协议头，附件继续走业务 API，禁止公开整个 media。

手机访问电脑端页面时，由内层 Nginx 跳到 `/m/`。报工、工价、领料记录、生产入库和车间配置跳到对应的手机入口，仅支持电脑的页面跳到手机首页。更新内层配置时以当前版本为基线，保留 `/m/`、静态文件、API 和登录回调路由。配置见 [20261126-mobile-entry](releases/20261126-mobile-entry/web.conf)。

企业微信「ERP」岗位卡入口为 `/wecom/workbench`，当前账号按有效岗位和主部门选择卡片，原仓管深链接继续可用。桌面构建保留 `wecom/workbench/warehouse.html`；岗位卡和清单直接读取该入口。基础网页与经当前身份核验的卡片摘要缓存 30 分钟，点击后的业务清单实时读取。带内容版本的静态资源可以长期缓存。[工作台手机分流配置](releases/20261130-punch-entry/web.conf)

电脑端网站由 `src/frontend-next` 构建，放在网页根目录。旧前端 `src/frontend` 保留两处用途：`/old/` 打开新前端没有的页面（客户、询盘、报价、销售订单、样品、任务中心），企业微信岗位卡仍用它构建的 `wecom/workbench/warehouse.html`。`/old/index.html` 就是旧构建的 `index.html`，只在 `<head>` 里加了 `<base href="/old/">`；两套构建的资源共用 `/assets/`。以后只更新新前端时，不要删旧构建的资源。[网页配置](releases/20261223-new-frontend/web.conf)

更新时先保留数据库/附件备份及旧镜像，再完成本地构建和镜像加载、切换新版本 context 目录，执行 `config`、必要迁移和 `up -d --no-build`；不要把本地数据库再次覆盖到已使用的服务器库，也不要执行 `down -v`。

当前工厂试用阶段按用户明确要求不新增服务器备份；这不授权删除已有备份、覆盖数据或自动执行迁移。2026-10-18 更新仅切换应用镜像，不运行迁移或目录导入。增量切换必须显式传入 `RELEASE_TAG`、`ERP_BUILD_CONTEXT`、`ERP_ENV_FILE`，使用 `up -d --no-deps --no-build --pull never backend web`，并核对实际运行镜像 ID、公开网页同源 API 请求及既有数据保全结果。

在 Windows 构建时，PDFJS 可能生成以句点结尾的许可证文件名。应保全这些文件的原始名称和内容，以已校验的 tar 归档作为 Docker 构建上下文输入；目录上下文可能改变其内容。本机 Docker 对首条记录为 PAX 扩展头的归档会误判为 Dockerfile，构建归档使用 GNU tar 格式并通过二进制管道输入；文件名和内容不变。发布前直接核对镜像内文件哈希，不只检查本机 `dist`。

部署专用 [Gunicorn 26.2.0](https://pypi.org/project/gunicorn/26.2.0/) 与 [Nginx stable 1.30.6-alpine](https://github.com/docker-library/official-images/blob/master/library/nginx) 已固定；Gunicorn 已核对 PyPI 发布并在 Python 3.13 基础镜像实际安装验证，现有业务 requirements 不变。

## OCI 镜像增量传输

`image_delta.py` 使用 Python 3.11+ 标准库处理未压缩的 `docker image save` OCI tar。两端先导出各自已有的应用镜像；只上传新归档的入口元数据及服务器基线缺失的 blob，不改变镜像配置、层或构建证明。不支持旧式 Docker tar、未知归档路径、软硬链接或摘要不符的文件，遇到这些情况停止，不转换格式。

```sh
# 服务器：基线镜像必须是已核对 ID 的旧版本，且保持旧镜像用于回退。
docker image save -o existing-images.tar <旧后端标签> <旧网页标签>
python3 image_delta.py inventory existing-images.tar --output existing-images.index.json
# 本机：下载上述索引；新全包、增量包和 recipe 都采用本次发布独占路径。
docker image save -o new-images.tar <新后端标签> <新网页标签>
python image_delta.py delta new-images.tar --baseline existing-images.index.json --output images-delta.tar --recipe images-recipe.json
# 仅上传工具、images-delta.tar 和 images-recipe.json；随后在服务器执行：
python3 image_delta.py reassemble existing-images.tar --delta images-delta.tar --recipe images-recipe.json --output new-images.tar
python3 image_delta.py verify new-images.tar --recipe images-recipe.json
docker image load --input new-images.tar
```

工具输出源全包大小、增量大小、复用 blob 数量及字节数；recipe 记录每个源成员的大小、SHA256、包含在增量包内的成员和增量包摘要。重组流式读取基线与增量，不解包层、不修改 Docker 数据目录；校验失败返回非零退出码，并删除本次已创建的部分输出，始终拒绝覆盖既有文件。外层 tar 的头部或填充可以不同，全部文件成员内容必须与 recipe 一致。

加载后另外核对两张新镜像的完整 ID，再按上文显式版本号切换；归档校验不能代替运行版本和真实页面验收。源全包及 recipe 保留到加载与版本核验结束；随后按任务资源登记清理本次临时归档，保留脱敏验收证据和旧版本镜像，不做全局 prune。此流程不引入常驻 blob 缓存或 BuildKit 缓存。

工具测试：`python -B deploy/server/test_image_delta.py`。测试仅创建项目 `qa/.image_delta_unit_temp` 下的独占小型归档，结束自动清理，不调用 Docker 或真实数据库。


## 财务切账日

后端用 `FINANCE_PAYABLE_CUT_OFF_DATE=2026-12-31` 决定切账日。没有这个变量时，要等录入期初余额后才开始拦截。正式启用后不要改动或删除。

发布器会核对容器的实际环境与 `/etc/haiqu-erp/server.env` 是否一致，先改 `server.env` 会让发布器拒绝执行。首次发布时，在增量后端镜像里写 `ENV FINANCE_PAYABLE_CUT_OFF_DATE=2026-12-31`，切换成功后再把同一行加进 `server.env`，然后用 `status` 复核。以后新增其他后端变量也按这个顺序。

期初余额用 `import_opening_payables` 导入，先不带 `--apply` 预检。带 `--apply` 时，会在同一个事务里写入期初，并归档切账日及以前尚未确认的旧应付；未到齐的套餐会保留。

## 获客模块发布

更新获客模块时，按 [第一阶段清单](../../docs/outreach/deploy-checklist.md) 发布，数据库迁移分别指定 `ai_gateway`、`mailer`、`outreach`。后端与 `outreach-worker` 使用同一个镜像标签，知识库从 `/srv/haiqu-erp/kb` 只读挂载到 `/kb`。第一阶段在正式环境文件里保留 `OUTREACH_SEND_ENABLED=False`。

服务器的专用代理由 `/opt/haiqu-erp/outreach-proxy/compose.yml` 管理。后端和获客 worker 通过外部 Docker 网络 `haiqu-erp-outreach-egress` 访问 `http://outreach-proxy:18080`。服务器本机可通过 `http://127.0.0.1:18089` 复测。节点配置和邮箱加密密钥保存在服务器受限目录中。更新现有站点时，沿用运行中各服务的 Compose 文件组合，并保留通知 worker、手机入口和车间练习站接入配置。
