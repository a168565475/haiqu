# 管材合并外发、回货与装配领料验收

本次开发在工作树 `/Users/yuyun/.codex/worktrees/tube-combined-20261208/erp`，基线为正式版 `22cadad`。验证资源包括本机 `/private/tmp/haiqu-tube-combined-1208` 和独占 Docker 网络 `hq-tube-combined-1208`，容器后缀分别为 `-pg`、`-redis`、`-api`、`-web`。独占 PostgreSQL 的业务验证库为 `hq_tube_combined_1208`，标准 Django 测试库为 `test_hq_tube_combined_1208`。完成后按准确名称移除测试容器、网络和临时目录。

另登记移动端构建容器 `hq-tube-combined-1208-mobile` 与联调代理 `hq-tube-combined-1208-proxy`，仅供本次隔离验证，按确切名称清理。

后台浏览器使用同一隔离 PostgreSQL 的专用 Django 测试数据库 `test_hq_tube_browser_1208`，与回归测试的库各自独占。会话只在测试期间保存在临时目录，随测试清理。前端资源临时放在同一目录的 `site/` 下。

后端全量回归独占第二个临时 PostgreSQL 实例 `hq-tube-combined-1208-suite-pg`，默认库 `hq_tube_suite_1208`。Django 创建并清理测试库 `test_hq_tube_suite_1208` 及并行副本 `_1` 到 `_4`，不与浏览器验收的实例共享连接。

正式版对照使用同一独占 PostgreSQL 的标准测试库 `test_hq_tube_baseline_1208`，源码由正式版 `git archive 22cadad` 导出到本任务 API 容器的 `/tmp/tube-baseline`。Django 结束时自动销毁此测试库，容器退出时一并清理临时源码。本任务拉取的镜像标签 `postgres:17.11-alpine` 在释放临时 PostgreSQL 后核对并清理。

## 验收范围

本次是涉及数据库结构的管材流程变更，仅在独占测试库办理单据。正式库没有执行迁移。旧单保留原产品和 BOM 行。有库存实物依据的管件按部位、材质、形状、管径、壁厚、下料长度、硬度、喷塑颜色对齐。实际外发还区分厂家、回货日期、计价方式和单价，按面积计价时也核对单支面积。不同库区各自记账。

## 业务实测

| 操作 | 页面和数据库回读 |
| --- | --- |
| 两款一起建立喷塑计划 | 默认各 200 支，共 400 支。填 100 支，确认页只有一行，保存后两个产品各记 50 支。加工单和喷塑计划 PDF 各有一行前脚管，均为 100 支。 |
| 仓库材料发出 | 选择“原料管材仓”的测试库区，一次填 24 支。两款明细各发 12 支。 |
| 仓库回货入库 | 同一库区一次填 20 支。两款各入 10 支。 |
| 装配领料 | 装配领料人选择本批两款，分别做 2 套、3 套，每套各用 2 支。一次提交、一次仓库审核，共出库 10 支，两款实领各为 4 支、6 支。移动端领料记录可查看合计和分款。 |
| 下一批和岗位权限 | 用普通装配员账号只选一款再做 1 套，单独提交。普通仓库审核员发出 2 支。装配员审核和仓库审核员创建，两次越权请求均返回 403。 |
| 账务与错误处理 | 真实数据库接口用例覆盖两款不同的每套用量、两次部分回货、共享库存不足整批回滚、重复提交与重复确认、过期版本、直接操作分款被拒、从原款凭证退回 1 支并核对余额。 |
| 读取较慢的款 | 分别模拟第二款的 BOM、入库区延迟返回。修复前合计栏提前开放，修复后等全部所选款读取完成再填写。 |

浏览器通过 Playwright 后台访问本机代理。事务中的业务日志、库存余额和分款数量均由真实 API 读回。全流程使用测试账号和隔离业务数据。车缝及丝印沿用既有业务入口和记账规则。

## 检查命令

- `python manage.py check`、`python manage.py makemigrations --check --dry-run` 和已应用本分支迁移的隔离库 `python manage.py migrate --check` 均通过。
- `python manage.py spectacular --file /tmp/tube-api-schema.yml --validate` 记录 0 个错误和 700 条告警，共 259 种。
- `python manage.py test apps.outsourcing.tests.test_print_powder_group apps.material_issues.tests.test_material_return_api --noinput --verbosity 1` 通过 11 项。
- 桌面端 `npm run type-check`、`npm run build` 均通过。外发和车间领料的 21 个测试文件通过 673 项，包含共同管材计数、部分收发、各款分配和读取未完成的用例。
- 移动端 `npm run type-check`、`npm run test`、`npm run build` 均通过，43 个测试文件合计 530 项。
- `python qa/run.py --audit-headless` 检查 34 个浏览器脚本，未发现可视模式违规。
- 全项目 Django 测试发现 5,943 项。使用 `--failfast` 复核时，既有采购工作台测试模块引用不存在的 `extra_set_component`，在首项加载时报错。用同一镜像导入正式基线上的测试模块也出现相同异常。
- 桌面端全量 Vitest 本版 5,346 项通过，22 项失败。将这 11 个失败文件在正式基线单独复跑，逐条比较 22 个失败用例名称，全部一致。两版也都上报 21 项未处理异常。
- 在同一组隔离配置下，对外发、车间领料和车间通知做整组 Django 对照。候选版发现 823 项、实际运行 797 项，基线发现 822 项、实际运行 796 项。两边均有 203 个断言失败、38 个错误、3 个跳过。241 个失败或错误的名称逐条一致，部分班组测试在类初始化时即失败。新增的跨模块业务用例通过，整组回归仍未全通过。

## 临时资源清理

Django 退出后分别查询两个独占 PostgreSQL 的 `pg_database`，浏览器库、专项测试库、模块测试库、基线库和并行测试副本均已消失。再次核对 `docker stop --timeout 3` 处理的七个本任务容器、`docker network rm hq-tube-combined-1208`、`docker image rm postgres:17.11-alpine` 的结果，剩余本任务容器为 0、网络为 0，本机项目原用的镜像标签仍存在。临时目录核对绝对路径后用 `shutil.rmtree` 清理，复查目录不存在。测试会话、PDF 副本、临时页面、导出的基线源码随之清理。
