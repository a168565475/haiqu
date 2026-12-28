# 获客模块本机开发环境

**2026-12-28 起，获客不再有单独的开发环境。** 原来那套（代码副本 `erp-outreach`、后端 8010、前端 8090、Mailpit 8025、假公司网站、独立库 `haiqu_outreach_dev`）已经撤掉，本机只留一套，所有模块共用。规矩见根目录 `CLAUDE.md` 第 0 节。

## 现在怎么做

- 代码：主目录，从 `master` 开分支。
- 启动：`docker compose -f compose.mac.yml up -d`，浏览器打开 `http://127.0.0.1:8080`，侧栏「获客」。
- 测试（只用 fake，不连外网；测试库跑完自动删）：

```sh
docker compose -f compose.mac.yml exec -T -e POSTGRES_TEST_DB=test_haiqu_outreach backend \
  python manage.py test apps.ai_gateway apps.mailer apps.outreach --noinput
```

- 后台任务：`docker compose -f compose.mac.yml exec backend python manage.py run_outreach_worker`（处理一轮；加 `--watch` 常驻）。

## 本机做不了的

本机后端只接内部网络，连不到外网，这是故意的（本机库是正式站的副本）。所以在本机：

- 调模型（填空、超级开发信、背调）、客户搜索、读公司官网都不通；
- 发信不通，也没有测试收件箱。

要试这些，得临时另起一个能连外网、用假数据的环境（Mailpit、假公司网站、知识库挂载）。**先问用户，用完当场删。** 原来那套的做法（compose 全文、cookie 名、知识库路径、搜索任务）在这个文件 2026-12-28 之前的版本里，用 `git log -- docs/outreach/dev-environment.md` 找。

## 仍然有效的规矩

- 非生产环境只能连 `OUTREACH_DEV_SMTP_HOSTS`；不把密钥、邮箱密码、客户真实数据写进代码、测试、日志或提交记录。
- 测试用 `POSTGRES_TEST_DB` 指定独立的库名，不在 `haiqu_erp` 上跑测试。
- 数据库更新按应用跑（`migrate <应用名>`），跑之前先备份本机库。
