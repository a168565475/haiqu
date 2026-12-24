# 企业智能体第 0 步实施计划：题库和试验工具

> 执行方式：同一会话里按任务顺序做（superpowers:executing-plans），每个任务先写测试。用 `- [ ]` 跟踪。

**目标：** 一条命令让智能体在只读数据上答完一套题，自动判分，给出答对多少、多快、多少钱。

**做法：** `ai_gateway` 增加带工具的对话接口；新应用 `apps/assistant` 放身份、遮名、工具、循环和考试命令。工具只调用现有查询函数，不改业务模块。全程用虚构数据；用真实副本考试要等客户决定启用。

**技术：** Python 3.13、Django 5.2、PostgreSQL 17、OpenAI Responses 接口（标准库 `urllib`）。不新增依赖。

**设计：** [架构方案第三版](../specs/2026-12-23-erp-assistant-agent-design.md)

## 全局约束

- 本步没有数据表、页面和接口，不改 `inventory`、`procurement`、`production_tasks`、`outsourcing`（别的会话正在改）。
- 不加新依赖；共用文件只改 `config/settings.py` 的 `INSTALLED_APPS`。
- 发给模型前统一过 `Redactor`；请求带 `store: false`；价格、工资、客户联系方式不进工具结果。
- 工具在只读事务里跑：单条语句 10 秒，一次工具调用 20 秒。
- 每问最多 12 轮、20 次工具调用、120 秒。工具默认最多 30 行，超出给总数。
- 自动测试只用假模型，不联网。
- 真实数据：数据库名必须以 `_assistant_eval` 结尾，必须写明同意依据，结果只能存到仓库外。
- 仓库公开：虚构数据和题目里不能出现真实客户、员工、单号、价格。

## 容易出问题、要有测试的情况

1. 模型拿客户代号去查（`客户#1`）：执行前换回真名，结果再换成代号。（任务 5）
2. 流式回答中途断线：没出文字就重试，已出文字就报“中断”，不能拼出两份回答。（任务 1）
3. 员工在两次工具调用之间被停用：下一次调用就拒绝。（任务 3、5）
4. 模型给的参数不是合法 JSON、编了不存在的工具名：作为错误交还模型，不能崩。（任务 5）
5. 答案里的 `1,320` 不能算答对 `320`，`320 支` 和 `320支` 要算一样。（任务 6）

## 文件

| 文件 | 职责 |
|---|---|
| `ai_gateway/llm/chat.py` | 中立的消息、工具、请求、返回类型；`FakeChatClient` |
| `ai_gateway/llm/openai_chat.py` | Responses 接口：组请求、读流、转换 |
| `ai_gateway/llm/openai.py`、`registry.py`、`services.py` | 接上换 Key、调用记录、单价 |
| `assistant/redactor.py` | 客户名换代号、遮联系方式 |
| `assistant/actor.py` | `ActorContext`、只读事务 |
| `assistant/tools.py`、`tool_queries.py` | 工具清单和校验；各工具的查询 |
| `assistant/prompts.py`、`runner.py`、`grounding.py` | 固定说明；循环；核对数字和单号 |
| `assistant/evaluation/` | `bank.py` 题库、`scoring.py` 判分、`report.py` 报告、`demo_data.py` 虚构数据、`demo_bank.json` |
| `assistant/management/commands/run_assistant_eval.py` | 考试命令 |
| `docs/assistant/eval.md` | 题库写法、怎么跑、真实数据的前提 |

---

### 任务 1：带工具的对话接口

**产出：**

```python
# llm/chat.py（全部 frozen dataclass）
ToolCall(id: str, name: str, arguments: str)
ToolSpec(name: str, description: str, parameters: dict)
UserMessage(text: str)
AssistantMessage(text: str = "", tool_calls: tuple[ToolCall, ...] = (), raw: tuple[dict, ...] = ())
ToolMessage(call_id: str, output: str)
ChatRequest(task: str, system: str, messages: tuple, tools: tuple[ToolSpec, ...] = (), prompt_version: str = "", max_tokens: int = 4000, timeout: float = 60)
ChatResponse(message: AssistantMessage, model: str, input_tokens: int, output_tokens: int, cached_tokens: int, latency_ms: int, first_text_ms: int | None, raw: dict)
FakeChatClient(responses: list[AssistantMessage | Callable[[ChatRequest], AssistantMessage]])  # .calls 记录请求
# 真假客户端都有
chat(request: ChatRequest, on_text: Callable[[str], None] | None = None) -> ChatResponse
# registry.py
get_chat_client(*, model: str = "", reasoning_effort: str = "", config: LLMConfig | None = None)
# services.py
chat_config(*, model: str = "", reasoning_effort: str = "") -> LLMConfig   # 单价跟着型号换
```

- [x] 测试（`ai_gateway/tests/test_chat.py`）：
  - 请求体：`/responses`，`stream=True`，`store=False`，`include=["reasoning.encrypted_content"]`，工具、推理强度、上轮的 `raw` 和 `function_call_output` 都在。
  - 流里的文字逐段到 `on_text`；`response.completed` 里的工具调用、用量（含 `cached_tokens`）解析正确。
  - 没出文字就断线：重试后成功；出过文字再断线：`LLMError("STREAM_INTERRUPTED")`，不重试。
  - `response.incomplete` → `TRUNCATED`；`response.failed` 额度用完 → `QUOTA_EXCEEDED`；拒答 → `REFUSED`。
  - 401、额度用完、404 的错误码和现有 `_post` 一致；第一个 Key 额度用完时换第二个；`LLMCallLog` 写一条、不含提问内容。
- [x] 跑测试，确认失败 → 实现（`_post` 的 HTTP 错误判断抽成 `_http_error`，两处共用）→ 通过，原有 `ai_gateway` 测试不变。

### 任务 2：遮名

**产出：** `Redactor(customers: Iterable[tuple[str, ...]])`、`Redactor.from_database()`、`mask(value)`（字符串、列表、字典都行）、`unmask(value)`。

- [x] 测试：同一客户的全称、英文名、简称、去掉“有限公司 / Co., Ltd. / GmbH”等后缀的写法换成同一个代号；英文不分大小写、按整词匹配；长名优先；换回后是简称；手机号、邮箱、身份证号遮掉；`HT26001`、UUID、日期、数量不受影响；一个字的中文名和不足 3 个字母的英文名不替换。
- [x] 失败 → 实现 → 通过。

### 任务 3：身份和只读

**产出：**

```python
actor_for(employee_id) -> ActorContext          # 每次重读数据库；不能用时抛 ActorDenied
read_only(*, statement_ms=10_000, total_seconds=20.0)   # 上下文管理器；超时抛 ToolTimeout
```

`actor_for` 先调 `sync_role_superuser`，再查员工在职、`can_access_erp`、`waiting_for_role`。

- [x] 测试：在职可用；停用、归档、账号停用、等待分配岗位各抛 `ActorDenied`；改了权限后再取一次就是新权限；只读事务里写库被 PostgreSQL 拒绝，出来后外层还能写；超总时长抛 `ToolTimeout`。
- [x] 失败 → 实现 → 通过。

### 任务 4：工具

**产出：** `available_tools(actor) -> dict[str, Tool]`；`call_tool(employee_id, name, arguments: str) -> dict`，成功时有 `data`、`total`、`truncated`、`as_of`、`warnings`，失败时只有 `error`。

| 工具 | 来源 | 权限 |
|---|---|---|
| `find_tasks` 按单号、产品、客户、状态、交期找生产任务 | `accessible_production_tasks` | 生产任务页同款 |
| `production_overview`、`delivery_risks`、`production_progress`、`outsourcing_status`、`workforce_today` | `assistant_api.factory_sections.read_section` | `source_permissions` |
| `material_shortages` | 同上 | 同厂长查询 |
| `find_stock` 原料和半成品库存 | `public_raw_inventory_page`、`public_semi_inventory_page` | `can_read_stock` |
| `purchase_arrivals` 采购到货 | `arrival_rows` + 可见任务范围 | 采购跟踪页同款 |
| `bom_lines` 某单用料、某料用在哪 | `accessible_boms` | BOM 页同款 |

- [x] 测试（用任务 6 的虚构数据）：每个工具查得到对的数；没权限的人清单里没有、硬调也拒绝；只跟单的人只看到自己的单；结果里没有价格、金额、电话字段；超过 30 行时 `truncated` 为真且 `total` 正确；参数错误返回 `error`。
- [x] 失败 → 实现 → 通过。

### 任务 5：循环

**产出：**

```python
RunLimits(rounds=12, tool_calls=20, seconds=120.0)
Step(tool: str, arguments: dict, result: dict, milliseconds: int)
RunResult(text, steps, stop_reason, rounds, input_tokens, output_tokens, cached_tokens, cost_usd, latency_ms, first_text_ms, unverified, messages)
AgentRunner(client, employee_id, *, redactor, limits=RunLimits(), cost=None).ask(question: str, history: tuple = ()) -> RunResult
```

`stop_reason`：`answered`、`limit`、`denied`、`model_error`。到限时再问一次模型，不给工具，要求用已查到的回答并说明没查完。`messages` 供下一问当 `history`，不含推理内容。

- [x] 测试（假模型）：查一次再答；连查两次；代号查询换回真名、结果重新遮名；坏 JSON 和不存在的工具变成 `error` 交还；中途停用 → `denied`；三种上限；追问时带上历史；`unverified` 能抓出工具结果和问题里都没有的单号、数字。
- [x] 失败 → 实现 → 通过。

### 任务 6：题库、判分、考试命令

**题库格式：**

```json
{"name": "demo", "cases": [{"id": "S01", "kind": "single", "as": "manager",
  "turns": ["黑色圆管还有多少？"],
  "expect": {"contains": [["320"], ["根"]], "excludes": [], "tools": ["find_stock"], "asks_back": false}}]}
```

`kind`：`single`、`multi`、`follow_up`、`guard`。`contains` 每组满足一个，各组都要满足。只判最后一问。

**产出：** `load_bank(path) -> Bank`、`judge(case, result) -> Verdict(passed, reasons)`、`write_report(out, runs)`（`report.json` + `report.md`）、`build_demo() -> dict[str, UUID]`（身份名 → 员工 ID）。

**命令：** `run_assistant_eval --demo | --bank 路径 --as manager=员工编号 --consent 依据`，另有 `--out`、`--model`、`--effort`（可多次）、`--only`、`--max-cost`（默认 2 美元，到了就停）。`--demo` 只能在 `hq_assistant_dev*` 或测试库里跑，虚构数据放在事务里，考完撤回。

- [x] 测试：数字按整数比对（情况 5）；`excludes`、`tools`、`asks_back` 各自生效；题库字段写错时报出题号；真实模式缺同意依据、库名不对、输出目录在仓库里、生产环境，四种都拒绝；花费到上限就停并写明没考完；报告有分类得分、一半和九成耗时、每题花费、答错的原文。
- [x] 虚构数据：6 张生产任务、2 个客户、BOM、库存、采购到货、外发；三种身份（厂长、只跟单的跟单员、没有权限的员工）。题目约 20 道，四类都有。
- [x] 失败 → 实现 → 通过。写 `docs/assistant/eval.md`。

### 任务 7：真跑一次

库存、采购、BOM 三个工具在第 0 步写好用来考题，到第 1b 步才上线。

- [x] 用虚构数据和 OpenAI 跑 `--demo`，花费上限 2 美元；看每道答错的原因，是说明、工具还是题目有问题，改完重跑。
- [x] 跑 `apps.assistant`、`apps.ai_gateway`、`apps.assistant_api`、`apps.outreach` 测试和 `makemigrations --check`；清理临时库和容器。

### 任务 8：实测取消息的开销

- [x] 按正式站的 3 个网页进程和处理器上限，模拟 6 人同时聊、约每秒 9 次取消息，量占用网页进程的时间；超过一个进程的三成，就改成 1.5 秒取一次再测。结果写进 `docs/assistant/eval.md`。

## 不在这一步

真实数据的 50 题和 20 道验收题：等客户决定启用，并指定认答案的人。国内模型适配器：要换时再写。页面、会话保存、记忆、办事都在后面的步骤。
