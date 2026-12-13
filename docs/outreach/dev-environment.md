# 获客模块本机开发环境

## 组成

- 代码：`/Users/yuyun/Workspace/Project/erp-outreach`（ERP 仓库的 git worktree，分支 `feature/outreach`）。原 ERP 目录不受影响。
- 后端：一个额外的 Django 进程，`http://127.0.0.1:8010`，用 ERP 现有镜像 `haiqu-erp-mac-backend:latest`。
- 前端：ERP 的 Vue 前端，浏览器打开 `http://outreach.localhost:8090`。不要用 `127.0.0.1:8090` 或 `localhost:8090`：浏览器的登录 cookie 只按主机名区分、不分端口，会和 8080 的 ERP 互相挤掉登录，用 ERP 现有镜像 `haiqu-erp-mac-frontend:latest`，接口转到上面的 8010 后端。依赖装在独立卷 `outreach_frontend_node_modules`，锁文件变了才重装。
- 同时登录：本机获客环境的 cookie 名是 `outreach_sessionid` / `outreach_csrftoken`（`DJANGO_SESSION_COOKIE_NAME`、`DJANGO_CSRF_COOKIE_NAME`、`VITE_CSRF_COOKIE_NAME`，只在 `compose.outreach.local.yml` 里设），和 8080 的 ERP 互不影响。ERP 默认仍是 `sessionid` / `csrftoken`。
- 跑测试时要用默认 cookie 名，否则 ERP 原有的登录测试会失败：后端加 `-e DJANGO_SESSION_COOKIE_NAME=sessionid -e DJANGO_CSRF_COOKIE_NAME=csrftoken`，前端用 `env -u VITE_CSRF_COOKIE_NAME npx vitest run`。
- 登录：本机开发库里的开发账号 `outreach_dev`（超级管理员），密码在工作树根目录 `获客开发账号.txt`（已加入 git 排除，不提交）。
- 页面：侧栏「获客」→ 线索公司、开发信模板、发送记录、禁止发送名单、发信设置、AI 模型设置。
- 试跑开发信填空：`... exec outreach-backend python manage.py preview_letter_values anna@nordicpatio.example`（会真实调用 AI，花一点额度；不生成草稿、不发信）。
- 示例开发信模板：`... exec outreach-backend python manage.py load_sample_templates --activate`（只限本机，正式环境拒绝）。
- 前端改了代码页面没变化：Docker 里的 Vite 有时收不到文件变更，`docker compose -f compose.outreach.local.yml restart outreach-frontend` 后刷新页面。
- 测试收件箱（M2）：Mailpit，网页 `http://127.0.0.1:8025`。本机发出的所有信都进这里，不会到真实收件人；后端只允许连 `mailpit`（`OUTREACH_DEV_SMTP_HOSTS`），连别的邮件服务器会被安全闸门拦截。
- 试发信：`docker compose -f compose.outreach.local.yml exec outreach-backend python manage.py queue_test_messages --count 3 --country CN`（排测试信，生产环境拒绝执行），再运行 `... python manage.py run_outreach_worker`（处理一轮；加 `--watch` 常驻）。收件人在对方工作时间外会顺延，测试时国家填当时处于工作时间的（如白天填 CN）。
- OpenAI（M3）：页面「获客 → AI 模型设置」里选型号、推理强度、填单价；下方「API Key」可加多个，按顺序用，额度用完或失效自动换下一个；每个 Key 可单独测试、记录余额（OpenAI 没有用 API Key 查余额的接口，余额从 OpenAI 后台抄录，系统按之后的调用估算剩余）。Key 用 `OUTREACH_MAILBOX_FERNET_KEYS` 加密入库，本机这个加密密钥在 `获客密钥.env`（git 排除；改了它，已保存的 Key 要重填）。命令行等价检查：`... exec outreach-backend python manage.py check_llm_connection`。每次调用的用量、用的哪个 Key、估算花费记在表 `outreach_llm_call_log`（不存提示词）。gpt-6.2-sol 实测支持推理强度 low / medium / high / xhigh，不支持 none / minimal。
- 本机假公司网站（M5）：`web-dev` 容器，网址 `http://nordic-patio.test`、`casa-giardino.test`、`urban-living.test`、`softwarehaus.test`、`blocked.test`（只在容器网络里能打开，浏览器打不开）。后端用真实网页读取（`OUTREACH_PAGE_FETCHER=web`），但开发环境只允许 `OUTREACH_DEV_WEB_HOSTS`（`*.test`）。官网核验和批量生成开发信由 worker 处理：`... exec outreach-backend python manage.py run_outreach_worker --watch`；改了后端代码要重启 worker（停掉 `docker compose exec` 不一定能停掉容器里的进程）。
- 数据库与 Redis：复用正在运行的 `haiqu-erp-mac` 容器，不新增容器。数据库使用同一 PostgreSQL 里的独立库 `haiqu_outreach_dev`（D9），不连 `haiqu_erp`。
- 不启动生产同步工具。

## 本机 compose 文件

`compose.outreach.local.yml` 放在 worktree 根目录，已加入 git 本地忽略（含本机路径）：

```yaml
name: haiqu-outreach
services:
  outreach-backend:
    image: haiqu-erp-mac-backend:latest
    init: true
    env_file:
      - ../erp/.env
    environment:
      DJANGO_ALLOWED_HOSTS: "localhost,127.0.0.1"
      POSTGRES_DB: "haiqu_outreach_dev"
      POSTGRES_TEST_DB: "test_haiqu_outreach"
      OUTREACH_SEND_ENABLED: "False"
      OUTREACH_ENVIRONMENT: "development"
      OUTREACH_LLM_PROVIDER: "fake"
      OUTREACH_KB_PROVIDER: "obsidian"
      OUTREACH_KB_DIR: "/kb"
      OUTREACH_KB_INCLUDE_DRAFTS: "1"
    ports:
      - "127.0.0.1:8010:8000"
    volumes:
      - type: bind
        source: ./src/backend
        target: /app
    command: ["sh", "-c", "python wait_for_services.py && python manage.py runserver 0.0.0.0:8000"]
    networks: [application, storage, outreach]
networks:
  outreach: {}
  application: {external: true, name: haiqu-erp-mac_application}
  storage: {external: true, name: haiqu-erp-mac_storage}
```

ERP 的 `application`、`storage` 网络是 internal（不能发布端口、不能出网），所以另加普通网络 `outreach`。

## 已知限制

- 共享库 `haiqu_erp` 的迁移历史来自 Codex 当前分支（如 `finance.0017` 已执行而其依赖 `procurement.0037` 在本分支视角下未执行），Django 拒绝在其上执行 `migrate` / `makemigrations`（`InconsistentMigrationHistory`）。因此按 D9 改用独立开发库 `haiqu_outreach_dev`。
- 修改 compose 环境变量会重建容器，正在容器内运行的测试会被中断；跑长测试期间不要重启。
- 测试会在同一 PostgreSQL 里创建测试库，务必用 `POSTGRES_TEST_DB` 指定独立名字，避免与 Codex 同时跑测试时冲突。

## 知识库（D19）

本机 Obsidian 库 `/Users/yuyun/Workspace/Obsidian/Company Knowledge Base` 只读挂到后端容器的 `/kb`（compose 里 `outreach-backend` 的 volumes）。写开发信时填空这一步会带上 `OUTREACH_KB_LETTER_PAGES` 里的页面（默认：产品与买家匹配、产品目录与型号系列、对外事实使用规则），草稿的 `kb_refs` 记下用了哪几页和更新日期。机密页、已过期页不读；「待确认事项」「相关页面」小节和「待确认」「冲突」提示段落不发给模型。改了库里的页面不用重启，下次生成就会读到。

## 客户搜索（M5-T7，D20）

「获客 → 客户搜索」页管渠道和搜索设置。自动找公司只有 `openai_web`（OpenAI 网页搜索，走「AI 模型设置」里的 OpenAI Key，模型推理强度低于 low 时搜索调用自动用 low）。搜索任务在 worker 里排队执行（处理器 `search_companies`），改了后端代码要重启 worker：

```
docker compose -f compose.outreach.local.yml exec -d outreach-backend sh -c 'python manage.py run_outreach_worker --watch --interval 3 >/tmp/worker.log 2>&1'
```

- 搜索次数和花费从 `LLMCallLog`（task=`outreach.search`，`search_calls` 字段）统计；渠道的每天 / 每月上限按这个算，到上限后新任务标「已跳过」。
- 额度用完、Key 无效时渠道自动暂停，页面上「恢复」或「测试」成功后恢复。
- 搜索提示词带上 `OUTREACH_KB_SEARCH_PAGES` 里的知识库页面（默认：目标客户类型）。
- 开发环境的搜索是真的调 OpenAI（花钱），但找到的公司官网核验仍只允许读 `*.test`，所以本机搜到的真实公司核验会显示「打不开」。
