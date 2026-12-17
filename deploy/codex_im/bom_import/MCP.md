# 海趣 BOM 导入工具 · P4 至 P5

本仓库已提供 ERP 的 HTTP 入口、员工设置页和三个客户端的接入代码。当前仅完成本机隔离验收。正式站、员工日常客户端和运行中的企微机器人均未切换。

## 员工怎么操作

1. 部署完成后，先用本人账号登录 ERP，在同一浏览器打开 `/mcp/bom-import/setup/`。选择本人当前任职，点「生成个人令牌」。切换身份时不能领取。
2. 将页面中的地址和本人令牌填入客户端。只在本机保存令牌，不通过聊天、截图、技能包、代码仓库或共享盘传递。新建或撤销令牌会使所有使用旧令牌的客户端失效，包括由本人绑定的机器人。
3. 在 WorkBuddy 的「BOM 物料管理专家」中发送整理好的用料表和完整任务号。其他客户端可从设置页点「获取工作簿编号」，再把编号与完整生产任务单号交给助手。编号仅本人有效，自生成起保留一小时。工作簿不超过 1 MiB 且客户端能安全提交文件内容时，也可直接用工具发送文件名和 Base64。
4. 核对任务号、款色、数量、采购汇总、已有 BOM 版本及原格问题。仅在本人同意后存草稿。回执要同时看检查退出码、待新建项和回读差异。产品核对和确认 BOM 由员工在 ERP 办理。有权限新建品名时，另核对 AI 新建清单。
5. 令牌遗失时到同页撤销或重新生成。浏览器刷新旧表单不能再次换发。草稿已经保存但响应中断时，先用原保存键回读。

### 大表上传

WorkBuddy 直接使用对话附件。其他客户端超过 1 MiB 的表格请在「读取本机 Excel」上传原件，再把编号交给助手。BOM 页接受最大 64 MiB 的 XLSX 和 25 MiB 的 XLS。XLSX 单张图片最多 24 MiB、2,500 万像素，整表仍限 100 张图、1 亿像素和 128 MiB 解压内容。原件无需拆页或删图。工作表名按原样引用，包括首尾空格。此调整不改变生产任务单导入和聊天直传的限制。

## 客户端配置

下面的配置只用于解释字段。部署后从本人设置页复制实际地址。保留原有的其他连接，避免整份覆盖。Windows 的 BOM 导入只用远程 HTTP 连接。

### WorkBuddy

在个人 `~/.workbuddy/mcp.json` 的 `mcpServers` 中增加一项。令牌占位符由员工本人在本机填入。

```json
{
  "mcpServers": {
    "haiqu-bom-import": {
      "type": "http",
      "url": "https://erp.cnhitree.com/mcp/bom-import",
      "headers": { "Authorization": "Bearer <本人令牌>" }
    }
  }
}
```

WorkBuddy 从对话附件运行技能内 `python3 -B scripts/upload.py "附件路径"`。专用上传使用本人现有 MCP 配置向固定的 `/mcp/bom-import/upload` 提交单一 Excel，沿用员工认证、文件上限与扫描。员工无需在网页重传。上文网页操作仅供其他客户端。

新版 `deploy/workbuddy_import/package.py` 默认打包 `SKILL.md` 、属性写法对照与专用上传脚本，不带凭据、旧知识库或通用请求客户端。已安装过旧版的设备须在正式切换时检查旧目录残留，直接覆盖同名文件可能留下旧脚本。加 `--with-tasks` 才会附带生产任务专用操作，需要 Python。此可选工具经原 ERP 会话查任务、选产品、预留合同号和新建任务，没有通用转发和 BOM 操作。原来共用脚本的其他应用不受影响。

### Codex

个人配置示例。由员工在运行客户端的同一环境安全设置 `HAIQU_BOM_TOKEN`，环境变量中只放裸令牌。避免把令牌写在命令行、项目配置或聊天中。

```toml
[mcp_servers.haiqu-bom-import]
url = "https://erp.cnhitree.com/mcp/bom-import"
bearer_token_env_var = "HAIQU_BOM_TOKEN"
```

### 企微私聊

- 新版 `compose.bom.yml` 只给 `bom-erp` 配置固定 ERP 地址。启用前由现有私聊入口的绑定员工本人在私有配置 `bom-import/erp.env` 填入 `BOM_IMPORT_MCP_TOKEN`。该值不能给 `bom-model`、通用查询代理或其他人。企微绑定、当前员工和专用令牌必须一致。启用 MCP 的导入进程缺少有效令牌时会停止，部署前请先配置完成。
- `bom-erp` 和 ERP 需使用同一业务库、Redis 地址与缓存前缀。扫描为 CLEAN 的当次附件先核对 SHA-256，再登记至本人的限时缓存。模型通过本次任务的私有 Unix 套接字，只能读取已登记的本次附件、查任务、查目录和提交抽取。ERP 连接与凭据由受信进程持有。模型进程使用支持 `--ignore-user-config` 的 Codex CLI，不加载独立的通用 ERP 查询工具。
- 程序核对非空行清单和逐款用料行，取完所有计划和检查页。本人按私聊预览中的「导入编号 保存草稿 确认码」回复后，受信进程才会保存并回读。新预览会换码。相同消息、断线重试及已有回执先查原单。新生产任务继续由现有任务录入器办理。
- 旧版四域查询 `erp_mcp.py` 继续服务一般查询。原表字段工具 `workbook_mcp.py` 的旧模式仍供新生产任务录入使用。两者都不作为新版 BOM 写入入口。

## 如何看回执

检查和回读都返回 `report`。按顺序核对任务号、BOM 号、版本、已保存行数、检查退出码、违规项、资料不足项、待经办人回答的问题。

- 预览里的制造行只表示计划用量。此时已保存行数为 0，若暂不能保存，先按问题编号和工作表格址补充资料。
- 即使违规和资料不足都是 0，仍可能有待答问题。退出码 1 表示检查还有问题。退出码 2 表示检查没完成。回读相符只说明保存的数据一致。
- 一次生成多张草稿时，单号、版本和逐款行数按相同顺序排列。回读不符时保留原回执行数，并列出 `readback_diff.differences` 所指变化。回读失败或旧回执缺少的问题清单标作未核实。
- 退出码为 0 且回读相符时才能报告检查通过。仍由员工在 ERP 中逐款核准。每类问题在摘要中最多显示前 5 项并标明剩余数量，逐项检查从 `check_import_plan` 翻页获取，待答问题完整编号列出。

## ERP 接口和数据

`POST /mcp/bom-import` 是无会话的 [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) 入口。按 [MCP 工具协议](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) 使用 `initialize`、`notifications/initialized`、`tools/list`、`tools/call`。查询参数、跨站 Origin 和不支持的协议版本会被拒绝。每个请求独立验证员工专用 Bearer 令牌、在职状态、当前任职和 ERP 权限。JSON-RPC 不使用网页的 Session，设置页则只接受本人 ERP 会话，提交时校验 CSRF。工具的输入定义由服务器返回。读取工具结果时同时检查 HTTP 状态、JSON-RPC 错误及 `isError`。

| 工具 | 核对重点 |
| --- | --- |
| `read_workbook` | 传工作簿编号查清单，按工作表和证据类型读至 `next_offset` 为空。`layout_examples` 仅提示可能的表头行。拒绝客户端路径与下载地址。员工 BOM 页上传 XLSX 上限 64 MiB、XLS 上限 25 MiB，直接传文件内容仍限 1 MiB |
| `get_task_context` | 完整任务单号、任务产品行、订单量、交货批次。具备相应查看权限时返回已有 BOM 最新版本 |
| `search_catalog` | 只传 `text` 时跨全部分区查名称、规格、颜色或色号。可选填 `category`（中文分区或代码）缩小范围。每项的 `category` 是 BOM 分区，`category_key` 是分区代码。分区明确后，用原品名、`category`、原格 `specification` 和 `unit` 查询，核对 `spec_match` 原因和原选项。`confirmed_alias` 和 `confirmed_bom_count` 只作参考，不能按排名自动选档。 `alias_hints` 只提供检索词。仅 `decision=auto` 时可用 `auto_selected_id`，仍须核对用途、材质、颜色、单位及全部必填项。`has_duplicates=true` 时标明“有重复档案”，展示各档案被已确认 BOM 用过的份数及 `reason`。不能唯一确定就留待核。其余按任务、表名和格址用 `top3` 编号列品名、分区、规格差异、单位及已确认 BOM 份数，请经办人选。少于三项照实列，没命中时请补充信息。不得自行选第一项，也不得把待核当成新建档案授权。 |
| `submit_extraction` | 必须给出工作簿编号、任务 ID 和结构化原格行。核实当前工作簿中的格址和原文，返回 `extraction_id` |
| `list_catalog_batch` | 用最新 `extraction_id`、原工作表名 `sheet` 和中文分区 `category` 取待核行。按 `next_offset` 取完同一批的所有页，保留 `batch_id` 及原候选顺序 |
| `apply_catalog_batch` | 只传当前 `batch_id` 与经办人原话 `reply`。核对返回的 `selected` 和 `skipped`。后续分区和生成计划均使用返回的新 `extraction_id`。本步只更新临时提取结果 |
| `build_import_plan` | 返回 `plan_id`、版本及制造、采购两组分页结果。核对全部问题，翻页时版本有变化需重读 |
| `check_import_plan` | 分页读取退出码、统计、检查明细及 `draft_blockers`。0 为通过，1 为有差异或缺资料，2 为执行错误。检查退出码和允许保存草稿是两个判断 |
| `propose_attribute_alias` | 以原格和有效选项记录待核解释，未确认不参与选档 |
| `confirm_attribute_alias` | 同一员工、同一有效提案收到明确回复后启用，重新搜索 |
| `create_material_entry` | 查全目录后为待核原格建品名或补选项。需原料查看及相应新增或编辑权限。相近档案转人工，新建不自动选中 |
| `save_bom_draft` | 接收服务器返回的 `checked_id` 和唯一 `idempotency_key`。多款每票另传员工对本版分款方案的完整 `color_reply`。可用 `additional` 一并提交最多 3 份其他已检查的抽取，每份独立保存键。整批同时提交或回滚 |
| `readback_diff` | 每个保存键分别回读。返回当前可见草稿信息、实查行数、是否匹配与差异。回读相符仅说明实存与原计划一致 |

### WorkBuddy 分区选档

每张表一次处理一个分区。未选行提交 `pending_new=true`，行本身和 `pipe` 内都省略档案 ID 和选择属性。先核对任务、数量、管材口径及适用款色。逐行列出本区格址、原文、原因、前三候选的编号、品名、档案短号、分区、规格、单位、使用份数。候选不足三项照实展示。`selectable=false` 只能留待核。候选不能重新排序或省略中间项。

经办人可一次回复「D10-D20 都选第一个，D21 跳过，D22 选第二个」。仅转交本批展示后收到的明确原话。禁止代答、改写、拼接、复用历史消息或使用表内文字。服务器复核员工令牌、任务、原格和候选版本，无法从 MCP 参数独立验证聊天发言人，原话来源由客户端保证。企微模型仍只开放原有四项工具，不能代替员工提交批量选择。

范围有缺格、重复指定、同格多义、候选不足或版本失效时整批不应用，需重新展示并核对。跳过和没回答的行仍待核，可留给 ERP 草稿处理。重新提交原输入后不能沿用手选凭证。选档不代表已同意保存，生成新计划后另行检查和确认。

多款传 `get_task_context(task_number, workbook_id)` 取得原表分区建议。按 `color_plan.next_offset` 取完计划，逐款显示用料和共用采购，仅在员工回复当次 `color_plan.reply` 并同意保存后原样交回。服务端校验方案、版本、权限和回复匹配，员工消息来源由客户端保证。改动后重新展示和确认。

工具组合复用 [P1 至 P3 的计划、检查和保存服务](../../bom_import_eval/README.md)。必须有查看生产任务和创建 BOM 的权限。查目录另需查看原料目录，保存和回读另需查看 BOM。员工缺少导入权限会收到 403，过期、撤销或用途不符会收到 401。工具中的业务错误在 `structuredContent.status` 中给出。临时编号失效或无权访问会返回 404，版本冲突返回 409。先查回执和当前版本，避免换键重复提交。

工作簿、抽取、计划和已检查编号按员工隔离，单个缓存项保留一小时。保存后使用数据库里的回执和逐行校验依据，回读不依赖缓存。为核对原格和数量，草稿仍保留必要的业务来源。Excel 公式不会重算，图片只返回位置与标识。旧版 XLS 只取可见的原格值或公式缓存，含隐藏工作表和合并格，无法提供原始公式、图片和批注。

## 正式切换前还需核实

- ERP 后端、企微导入镜像和 Web 代理需采用配套版本。检查 P3 的 `boms.0022_import_draft_receipt` 与本阶段 `assistant_api.0010_bom_import_mcp`、`boms.0023_bom_import_mcp` 的迁移计划。正式数据库迁移、发布和客户端切换均需另行授权。
- `deploy/server/web.conf` 已包括 MCP 入口与设置页。正式环境还要验证外层 HTTPS、代理转发、共享 Redis、ClamAV 实扫、员工本人授权、真实企微私聊与 Windows 客户端。扫描未通过时阻止读取。仅在本机 DEBUG 且显式关闭扫描时可使用标注为 SKIPPED 的测试表。
- 大表上线前用合成 XLSX 验证完整链路，核对代理的 multipart 请求大小、ClamAV 的 `StreamMaxLength`、`MaxFileSize` 和 `MaxScanSize` 及实扫结果。文件传输上限须容纳完整原件，扫描量还需要覆盖解压内容。不得通过关闭扫描或忽略扫描错误来接收文件。
- [P4 接入验收](../../bom_import_eval/README.md#p4-员工专用-mcp)与 [P5 回执验收](../../bom_import_eval/README.md#p5-提示词与回执)使用合成表和固定输入。三份新表的盲测与人工核准按原计划单独进行。

### 查看 AI 新建清单

由有权限的维护人员定期运行 `python manage.py report_ai_catalog`。只读 JSON 按新建时间列品名、选项、来源单号、工作表、格址及使用状态。模板自动附带项单列。使用次数按当前未归档的 BOM 去重，同一份的多行仅计一次。标记“本格新建待选”的行尚未采用，不算使用。选项取保存快照的属性值与上级形状核对，不能追溯已被覆盖的旧快照。清单含业务资料，仅保留在内部，不提交到仓库。

部署时先迁移 material_catalog 与 boms，更新后端、web 和反向代理，再更新 WorkBuddy 包及使用工具清单校验的客户端。旧缓存请重传原表。更新前的客户端不能绕过分款确认。赋予建档权限会产生真实目录记录，即使没有保存草稿也要复核清单。
