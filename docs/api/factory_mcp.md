# 嗨趣 ERP 厂长 MCP

厂长在 Muse 里粘贴私发的完整接入指令。首次用一次性配对码绑定，后续由连接器保存访问凭据。接入指令仅发给本人，有效期为生成后的 24 小时。访问凭据、配对码和含配对码的文件均不得放入仓库或运行日志。

## 正式站和本机接入

Muse 远程连接器使用 `https://erp.cnhitree.com/mcp/factory`。正式站设置 `FACTORY_MCP_ORIGIN=https://erp.cnhitree.com`，代理下述 MCP、发现和换证路径。内外层代理均不记录厂长路径的请求行。正式连接与本机连接独立，必须在目标环境生成专属指令。

开发地址 `http://127.0.0.1:8080/mcp/factory` 仅供本机 MCP 客户端使用。即使安装了 Mac 版 Muse，远程连接器也无法访问 Mac 的回环地址。不要将本机配对码用于正式站。

本机后台用以下命令查询或吊销连接。指定 ERP 员工编号，身份和角色由服务端查验。换发时增加 `--rotate`，原配对码和原连接同时失效。默认只读，写操作需 `--can-act`、ERP 本人权限、目标数据范围及对应业务开关同时允许。非厂长岗位还需明确指定 `--role` 并持有个人喷塑建单许可。

```sh
docker compose exec -T backend python manage.py factory_mcp status "$employee_code"
docker compose exec -T backend python manage.py factory_mcp revoke "$employee_code"
```

生成指令时使用仅本人可读的文件。先指定一条尚未使用的绝对文件路径 `prompt_file`，避免将内容输出到终端。

```sh
(
  umask 077
  set -C
  docker compose exec -T backend python manage.py factory_mcp invite "$employee_code" --can-act > "$prompt_file"
)
```

## 厂长的第二个 Muse 账号

同一员工可保留主连接，并增加一条独立只读连接。只读连接仅限有效的 `FACTORY_MANAGER`，独立保存配对摘要，不能加 `--can-act`。两边共享员工本人数据范围和限流。换发或吊销只影响指定连接。以下命令必须带 `--reader`，漏掉会操作主连接。

```sh
(umask 077; set -C; docker compose exec -T backend python manage.py factory_mcp invite "$employee_code" --reader > "$prompt_file")
docker compose exec -T backend python manage.py factory_mcp status "$employee_code" --reader
docker compose exec -T backend python manage.py factory_mcp revoke "$employee_code" --reader
```

将私密文件内容仅交给本人，在自己的 Muse 中粘贴。核对 `factory_me` 的员工、岗位及 `scopes`，只读连接应只有 `assistant:factory:read`。员工本人的 ERP 权限不等于连接可用的工具。访问日志用 `connection=primary` 和 `connection=reader` 区分两条连接。

## 连接和业务工具

- 远程连接使用 Streamable HTTP。MCP 入口仅接收 JSON-RPC 2.0，支持 `initialize`、`ping`、`tools/list` 和 `tools/call`。无编号的通知不执行工具。拒绝无效 Origin、非法参数和未登记工具。
- 受保护资源发现地址为 `/.well-known/oauth-protected-resource/mcp/factory`。授权服务发现地址为 `/.well-known/oauth-authorization-server/mcp/factory`。注册、自动回跳和换证使用 `/mcp/factory/oauth/{register,authorize,token}`，固定 Muse 回调，范围 `factory.connect`，仅支持授权码和 PKCE S256。厂长无需在 ERP 登录或手填长期凭据。
- 首次连接只有 `factory_connect`，15 分钟内传入指令中的 `code`。兑换后一次性配对码失效，返回员工身份和今日简报。客户端重新调用 `tools/list`。重新换发、吊销、员工离职、登录账号换绑、任职失效时原连接失效。
- 10 项查询均以 `factory_` 开头，分别为 `me`、`daily_brief`、`overview`、`delivery_risks`、`production_progress`、`material_shortages`、`outsourcing_status`、`workforce_today`、`action_items`、`task_detail`。任务详情传 `task_number` 或 `id` 其中之一。交期风险可传 `days`，待办可传 `remind_only`。成功结果带生成时间、时区、数据、来源警告和相关入口。
- 25 项写操作覆盖管材喷塑总单、发货、回货、数量调整，待办三项跟进，打卡组和行，生产任务七项流转，排产四项，工价方案三项，单项派工及样品审核。每项工具的名称、可填字段和必填项见 `tools/list` 的 `inputSchema`。只允许新总单、新工价方案首次填写相应单价。总单按实收自动完成。
- 所有写工具先传 `phase=preview` 和本次独立的 `idempotency_key`。喷塑建单使用 `order`，待办跟进传 `id` 及跟进字段，其他操作传 `id` 和 `parameters`。客户端须先展示影响并等本人确认。执行使用原键、原业务参数、`phase=execute`、布尔值 `confirmed=true` 以及预览返回的 `confirmation`。签名有效期 15 分钟。版本变化重新预览，已执行的相同请求重试复用原结果。服务端核验签名、参数、版本和确认字段，客户端负责采集本人的明确确认。
- `ASSISTANT_FACTORY_WRITE_OPERATIONS` 沿用正式站操作白名单，约束三项跟进（`ack,snooze,assign`）和第三期 21 项操作（例如 `task-pause,task-resume`）。正式站省略时关闭这些操作。喷塑总单按原有建单权限校验。查询沿用 ERP 的交期、报工时间、客户名开关和员工车间、工艺范围。

查询示例

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"factory_daily_brief","arguments":{}}}
```

`result.structuredContent` 和文本结果包含相同内容。业务错误以 `isError=true` 返回。状态 400 表示参数错误，403 表示无权或操作未开放，404 表示单据不可见或不存在，409、412 表示业务冲突，需核对后重新预览。连接无效返回 HTTP 401，限流返回 HTTP 429。执行审计来源为 `factory_mcp`。原厂长 REST 入口和手动签发命令已移除。总经理工作日报和 BOM MCP 各自使用独立凭据。
