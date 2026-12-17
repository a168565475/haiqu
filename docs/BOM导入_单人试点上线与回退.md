# WorkBuddy 导入 BOM · 单人试点上线与回退

**本页是待执行的方案。尚未发布。** 试点只允许一位经办人把用料表存成待确认草稿。不得自动确认产品、确认 BOM、创建采购单、建立原料档案或写入属性写法库。试点之外的日常 ERP 操作保持原状。[PR 说明与审查清单](BOM导入_PR说明与审查清单.md)

## 一、决定能否开放

**当前分支没有单人白名单、只存草稿开关或一键总开关。** 有相应权限的员工可自行领取个人令牌。仅发一份安装包或只在提示词中要求 AI 不建档，均不能限制服务端。以下两项限制需在开放前落实并验证。当前仓库的 [Web 代理](../deploy/server/web.conf) 只负责转发，不能据此认定已有限制。

1. **限制人。** 记录试点经办人的员工 ID、有效任职、可操作的任务范围和负责停用的人。推荐在 ERP 服务端按已认证员工 ID 限制本人设置页、上传和每次工具请求。若已有可按本人强认证的外层网关，也可在网关实行同等限制，须能绑定实际 ERP 员工，防止借用他人令牌、共享出口 IP、其他域名或直连后端绕过。对其余人员和未认证请求默认拒绝。须覆盖 `/mcp/bom-import/setup/`、`/mcp/bom-import/upload`、`/mcp/bom-import` 三条路径及代理的等价转发路径。
2. **限制工具。** 在服务端工具分发前按下表只放行所需工具，工具发现也仅展示获准项。若使用已有网关，必须能按解析后的 JSON-RPC 方法及 `params.name` 判断并拒绝未知、重复或歧义请求。只限制 URL 不能区分同一地址下的保存和建档调用。不能保证时保留关闭状态，另行评审实施，不直接试开。

| 需要的能力 | 试点允许的工具 |
| --- | --- |
| 读表、核对任务、查询目录 | `read_workbook`、`get_task_context`、`search_catalog` |
| 提交原格、查看及应用本人批量答复 | `submit_extraction`、`list_catalog_batch`、`apply_catalog_batch` |
| 生成和检查方案 | `build_import_plan`、`check_import_plan` |
| 保存待确认版本及回读 | `save_bom_draft`、`readback_diff` |

保留 MCP 建连和发现流程，包括初始化、初始化通知、ping、工具列表。禁止调用 `create_material_entry`、`propose_attribute_alias`、`confirm_attribute_alias` 及未来未评审的工具。后两项在当前实现中只要求查看目录等权限，都会写库。建档也会立即落库，即使最后没保存草稿也不会自动撤销。个人令牌、审计、限时缓存和草稿回执仍是必要的技术记录。

- 经办人应有 `production_tasks.view_productiontask`、`boms.add_bom`、`boms.view_bom`、`material_catalog.view_materialcatalog`。任务可见范围和允许创建 BOM 的范围必须同时覆盖试点任务。逐项检查实际任职和叠加授权，不能用管理员账号试点。
- 不为试点授予 `boms.verify_bom`、`material_catalog.add_materialcatalog`、`material_catalog.change_materialcatalog` 或采购权限。可先在对话里选档，网页只查看结果。网页改草稿另需 `boms.change_bom`，该权限还涉及产品核对，不要为看弹窗随意扩大权限。已有超范围权限不能隔离时另选合适人员。
- 网页“从 Excel BOM 导入”已决定另行下线，这次保留代码。会话接口 `/api/v1/boms/import-plans/{build,check,save-draft}/` 和 `/api/v1/boms/color-drafts/` 不经过 MCP。若要把本次新增网页接口也限定为单人，须按会话身份单独限制。试点期间建议在外层对这些新增入口默认拒绝，并复核原有 ERP 入口不受影响。不要误封全部 BOM 路径。

## 二、发布前检查及迁移

1. 先获得正式发布和迁移授权。冻结审核通过的合并版本，记录当前后端、前端、Web 代理及外层访问策略版本、数据库迁移状态、可恢复备份与回退负责人。不要把本机验收数据、目录副本、个人配置或令牌带上服务器。
2. 核对正式环境已具有本次 master 所需前置迁移。确认新镜像已按[采购合同模板部署说明](deployment/update_20261026_213656.md)保留 5 份私有 XLSX 模板。只从经授权的部署资源补齐，不能把含样例的原件打入 Git 或给试点员工的技能包。保持新入口关闭。准备与发布版本一致的后端、前端产物和 Web 路由。按实际部署方式在新版本后端运行下列预检，逐项看计划，遇到本清单外的待执行依赖、分叉、反向迁移或业务数据回填即停。

```sh
python manage.py check
python manage.py showmigrations assistant_api boms material_catalog organizations
python manage.py migrate assistant_api 0010_bom_import_mcp --plan
python manage.py migrate material_catalog 0009_ai_catalog_origin --plan
python manage.py migrate boms 0024_bom_attribute_alias --plan
```

3. 计划应仅包含 [五个新增迁移](BOM导入_PR说明与审查清单.md#迁移和回退风险) 中尚未应用的部分。确认没有更高版本后再执行。若某个应用已迁到更高版本，不能直接指定旧目标。令牌表改约束会持锁，应在低峰执行并观察等待时间。不要使用 `--fake`。

```sh
python manage.py migrate assistant_api 0010_bom_import_mcp --noinput
python manage.py migrate material_catalog 0009_ai_catalog_origin --noinput
python manage.py migrate boms 0024_bom_attribute_alias --noinput
python manage.py showmigrations assistant_api boms material_catalog
python manage.py migrate --check
```

4. 切换匹配的新后端和 Web 版本，检查路由、TLS、原始主机和协议转发、登录、CSRF 及静态文件版本。保留现有业务开关。核对 Redis 的 `bom_import` 独立前缀和 1 小时有效期，禁止清空共享缓存。检查病毒扫描可用，外层代理、Web、应用及扫描器都能接收目标工作簿。应用上限为 XLSX 64 MiB、XLS 25 MiB，上传表单还需额外空间，图片和解压内容另有限制。不要为通过而关闭扫描。
5. 先在隔离环境用虚构员工做下节的拒绝测试。正式环境仅在审批范围内核验，保留拒绝状态、版本和时间，不记录 Authorization、请求体、工作簿或令牌。无需启动企微导入、生产任务导入、自动采购或发信服务。

## 三、只发给试点经办人

发布人从审查通过的仓库根目录执行打包，输出放在已批准的交付位置。默认包只带技能说明、属性写法对照及专用上传脚本，不加 `--with-tasks`。核对包内无密钥、历史表格和通用接口脚本。

```sh
python3 -B deploy/workbuddy_import/package.py haiqu-erp-import.zip
```

通过公司认可的个人交付渠道，只给这一位经办人发技能包、下方无密模板、本人设置页链接和试点说明。不要代领令牌，不要在聊天或工单里传真实配置。

1. 在 WorkBuddy 选 **BOM 物料管理专家**，安装这版 `haiqu-erp-import`，核对没有同时加载旧通用脚本。已有的生产任务工具和其他连接保持原状。确认本机有 Python 3，附件只通过专用上传脚本提交。
2. 经办人本人登录 ERP，用同一浏览器打开 [个人设置页](https://erp.cnhitree.com/mcp/bom-import/setup/)，选择当前任职，点“生成个人令牌”。切换身份状态不能领取。真实令牌仅本人在本机填写。重新生成会使旧令牌失效。
3. 在本人主目录的 `.workbuddy/mcp.json` 中，把下面的 `haiqu-bom-import` 一项合入已有的 `mcpServers`。保留其他连接，限制配置文件仅本人可读。用本人页面提供的正式地址，上传脚本只接受固定主机与路径。不要把令牌放进 URL、命令行或技能包。

```json
{
  "mcpServers": {
    "haiqu-bom-import": {
      "type": "http",
      "url": "https://erp.cnhitree.com/mcp/bom-import",
      "headers": { "Authorization": "Bearer <仅本人在本机替换>" }
    }
  }
}
```

4. 重新加载连接，确认能读取允许的工具列表。先用已批准的一个任务和对应整理好的用料表。经办人可发“请核对这个任务的用料表。先列出每款和共用采购，待核的分区列出前三项。缺档先留待核，不建档，不登记新写法，等我同意再存草稿。”
5. 多款时看完全部明细后本人回复本版确认语。存完按原保存键回读，对照任务、款色、草稿号、版本、行数、差异和待核项。**不点确认 BOM，不下采购单。** 记录问题时只在受控位置留任务号、格址、原因和处理人。

## 四、开放前的通过条件

- [ ] 非试点员工即使有普通 BOM 权限，也不能领取试点令牌、上传或调用工具。失效任职、越权任务、无效令牌均被拒绝。
- [ ] 试点本人能查任务、查候选、核对分款并存草稿。隔离环境直接调用建档及两项写法工具均被拒绝，目录、属性及写法库无新增。工具列表不能代替实际拒绝测试。
- [ ] 多款未确认或改版后沿用旧答复不会保存。相同保存键重放只返回原草稿。过期计划、并发改动及原格冲突会提示核实。
- [ ] 回读结果与 ERP 相符，无产品核对、BOM 确认和采购动作。用同一历史单对照旧包材采购量，检查纸箱按装箱数、共用料不重复。
- [ ] 验证关停后原连接无法写入。确认旧网页和已有生产任务流程未受影响。上线前单独记录这些验证的执行人和结果，本地单元测试不能替代正式入口验收。

## 五、关停与回退

1. **立即止写。** 发现越权、错档、数量异常、重复单或回读不一致时，先关工具调用和上传，拦截设置页的发令牌、上传操作，暂留本人登录和撤销通道。记录在途任务、原保存键及草稿号。不要因超时换键重存。必要时保留受控只读回读，或从 ERP 核对现有草稿。
2. **撤销本人令牌。** 经办人在设置页点“撤销令牌”。确认原令牌不能再调用后关闭设置页，移除本机该连接或停用该技能，保留其他连接。若本人无法登录，先保持入口封闭，再走经授权的管理处置，不使用厂长令牌命令代替。令牌撤销不删除已保存的草稿。
3. **核查影响。** 对照草稿回执、任务版本、明细和人工选择。按需由有权人员在受控环境运行 `python manage.py report_ai_catalog`，核对 AI 来源清单和写法库有无意外记录。不要将完整输出送入公共日志。已有采购引用或确认记录交业务负责人核查，不自动撤单、删档或改已确认 BOM。
4. **回应用。** 如确需回退，在入口保持关闭的情况下恢复发布前匹配的后端、前端和代理配置，优先保留新增表、列及兼容约束。旧代码不理解新数量标记，先隔离试点草稿，禁止在旧版继续确认或采购。核对旧页面、既有采购及历史 BOM 仍可读取。不要覆盖业务库，不清空 Redis。
5. **数据库回退须另审。** 撤销后令牌行仍存在，会阻止恢复旧用途约束。删除回执、来源或写法表会失去历史和防重依据，且不能撤销已经创建的草稿或档案。只有在确认无依赖、数据保全和单独授权后再制定反向迁移方案。
