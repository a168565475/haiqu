# 总经理 Muse 工作日报

在自己的 Muse 中发送管理员私发的完整接入说明。正式连接由指定管理员提前批准。Muse 发起完整的授权请求后，ERP 直接回跳，无需登录、点击「允许」或复制 Token。Muse 自己是否显示添加连接器的提示由客户端决定。只在工作日报接口实际返回后确认可以读取。

## 在 ERP 后台生成链接

1. 指定管理员用本人账号进入[管理后台的 Muse 工作日报授权](https://erp.cnhitree.com/admin/assistant_api/musejournalbinding/)。不能通过切换身份操作。
2. 在「正式」卡片核对姓名，点「预授权并生成链接」，由管理员确认批准此人的日报只读连接。服务器将邀请与指定管理员、总经理及各自账号绑定，记录实际审批人。测试卡片保留「生成一次性授权链接」，只有指定管理员本人可用，仍需点「允许」。旧的手动确认链接不能通过添加参数变成预授权链接。
3. 点「复制 Muse 接入说明」，只私发给对应人。链接等同于一次授权资格，持有人无需再登录核身。关闭结果页或 3 分钟后无法再次复制，已复制的链接仍按生成时间起算 24 小时有效。
4. 正式卡片显示「已预授权」时等待 Muse 发起连接。直接打开裸地址、链接预览或缺少 OAuth 参数不会发码。回跳中断、换证失败或授权码过期时，在原链接的 24 小时有效期内从 Muse 重新发起。只有 ERP 成功签发访问凭据时才消耗链接。已连接的凭据不受原链接的 24 小时时限影响。
5. 正式和测试连接可以同时使用。每张卡片分别显示状态。重新生成或吊销会立即作废该卡片的旧链接、已打开的确认页、待换授权码和原有 Muse 连接，另一张卡片不受影响。

## 交给 Muse 的配置

使用管理页生成的完整授权地址。必须原样保留 `?t=…`，用 `&` 追加 OAuth 参数。公共发现文档不提供个人凭证，不能用其中的通用地址替换专属地址。不要把链接放进公开文档、反馈截图或工单。连接器应自动在安全设置中保存访问凭据，禁止在对话中回显凭据、授权码或完整链接。

| 用途 | 地址 |
| --- | --- |
| 发现配置 | `https://erp.cnhitree.com/.well-known/oauth-authorization-server` |
| 动态注册 | `POST https://erp.cnhitree.com/oauth/register` |
| 授权 | `GET https://erp.cnhitree.com/oauth/authorize?t=<一次性凭证>`，只使用管理员生成的实际地址 |
| 换证 | `POST https://erp.cnhitree.com/oauth/token` |
| 唯一回调 | `https://agent.meta.ai/api/hatch/oauth/callback` |

注册提交 JSON。`redirect_uris` 只能包含上面唯一的完整回调。公开客户端的认证方式为 `none`。Muse 可以附带其他元数据。若声明 `grant_types`，数组中必须包含 `authorization_code`。若声明 `response_types`，数组中必须包含 `code`。若声明 `scope`，空格分隔的范围中必须包含完整的 `work_journals.read`。

以注册响应为准。ERP 只返回 `grant_types=["authorization_code"]`、`response_types=["code"]`、`scope="work_journals.read"` 和 `token_endpoint_auth_method="none"`，另附客户端编号、签发时间及固定回调。附带的刷新模式或其他权限不会生效。拒绝注册时可在后端日志按 `event=muse_dcr_rejected` 检索状态、错误码和字段原因码，日志不含请求值。

授权请求携带 `client_id`、`response_type=code`、`scope=work_journals.read`、`redirect_uri`、随机 `state`、`code_challenge` 和 `code_challenge_method=S256`。由 Muse 生成并保管校验串、验证返回的 state。取消时回调返回 `error=access_denied`，不换证。回调不匹配时 ERP 就地拒绝。

预授权链接收到合法请求后直接回跳到固定地址。手动链接仍在确认后回跳。签发新授权码会作废上一枚未兑换的授权码。授权码只能使用一次，最多有效 5 分钟，且不能超过原链接有效期。重试不延长有效期。换证以 `application/x-www-form-urlencoded` 提交 `grant_type=authorization_code`、`client_id`、`code`、原 `redirect_uri` 和 `code_verifier`。不使用 Basic 或客户端密钥。若传 `resource`，必须是下方日报接口完整 HTTPS 地址，不含日期。返回只读 Bearer 凭据和范围，不签发刷新凭据。连接保持有效至吊销或访问条件失效，读取时逐次验证。

后台显示「等待连接」或「可重试」时，可在截止时间前从 Muse 用原链接重试。若后台已显示「已连接」但 Muse 未保存凭据，先核实 Muse 状态。重新生成会吊销该账号原连接。旧版本已经消耗的链接不会自动恢复。

## 读取

```http
GET /api/assistant/v1/manager/work-journals?date=2026-12-12 HTTP/1.1
Host: erp.cnhitree.com
Authorization: Bearer ${MUSE_JOURNAL_TOKEN}
```

只传一个北京时间的日报所属日期，格式为 YYYY-MM-DD，不能查询未来。每次返回所有已配置模板和完整记录。不可传模板、游标、刷新开关或员工账号。鉴权同时检查个人凭据、在职状态、当前总经理岗位和 `wecom.view_workjournal`。日报凭据只能读取日报，原厂长凭据没有这个范围。

以下是虚构数据，省略了其余模板。哈希在实际响应中是 64 位小写十六进制字符串。

```json
{
  "generated_at": "2026-12-13T00:17:30Z",
  "timezone": "Asia/Shanghai",
  "data": {
    "date": "2026-12-12",
    "saved_at": "2026-12-13T00:12:05Z",
    "stale": false,
    "summary": {
      "submitted": {"count": 1, "names": ["示例甲"]},
      "missing": {"count": 1, "names": ["示例乙"]},
      "late": {"count": 0, "names": []}
    },
    "templates": [
      {
        "template_id": "demo",
        "template_name": "示例日报",
        "cycle_start": "2026-12-12T10:00:00+08:00",
        "cycle_end": "2026-12-13T10:00:00+08:00",
        "statistics_status": "available",
        "summary": {
          "submitted": {"count": 1, "names": ["示例甲"]},
          "missing": {"count": 1, "names": ["示例乙"]},
          "late": {"count": 0, "names": []}
        },
        "records": [
          {
            "id": "example-id",
            "author": "示例甲",
            "departments": ["示例部门"],
            "submitted_at": "2026-12-13T00:10:00+08:00",
            "template": "示例日报",
            "fields": [{"title": "今日进展", "text": "完成样品确认"}],
            "content_hash": "4ef325fa13a07c0416bb4e4c31d42d7c637e19d918d8e284b7e2b8cbe1456b80",
            "is_late": false,
            "is_makeup": true
          }
        ]
      }
    ]
  },
  "warnings": [],
  "links": {}
}
```

- `generated_at` 是本次响应生成时间，`saved_at` 是最近一次完整刷新成功的时间。读取时距保存不足 10 分钟直接返回保存结果。网页按提交日保存，Muse 按所属日保存，两者互不覆盖。
- 单号归属以企微统计为准，再按对应模板周期判断。周期起点包含在内，终点归下一期。没有已知周期的模板按北京时间早上 6 点分界。员工跨日提交时 `is_makeup=true`，是否迟交以企微标记 `is_late` 为准，无法核实为 `null`。
- 人数按企微成员去重，重名人员仍分别计数。同一个人可能在一个模板已交、另一个未交。迟交属于已交。未绑定 ERP 的成员显示企微成员标识，部门可能为空。
- `statistics_status` 为 `available` 时有当期统计，`no_cycle` 表示没有统计周期，`denied` 表示该模板已获准在企微限制统计时仅返回可读正文。后两种情况下，已交按可读记录计算，未交和迟交的 `count` 与 `names` 为 `null`。全日汇总的 `known_count` 和 `known_names` 仅代表可核实部分，不能当作完整名单。
- 读取失败时如有同一模板配置下的历史快照，接口返回 200，`stale=true` 并保留原保存时间。不要据此推断新增、撤回或未交。下一轮会重新尝试。只有完整成功的刷新才能替换该日快照。

## Muse 首次读取和晚报

连接后立即读取北京时间今天和昨天的日报，核对已交人数和数据保存时间。首次试读和手动查询不推进晚报记录。晚报每天北京时间 22:00 读取今天和昨天，补报前一晚之后的新交、补交和修改，不做高频轮询。由 Muse 负责私发和记录投递结果，ERP 不安排推送。

用 `date + template_id + id` 标识一条日报。首次出现的单号算新交，同一单号的 `content_hash` 改变算修改。哈希仅计算展示字段的标题、正文和顺序，使用 UTF-8、键排序、紧凑 JSON 及 SHA-256。推送成功后再记录已处理哈希。附件和图片沿用 ERP 的企微查看提示，不比较文件字节。

| HTTP | 处理方式 |
| --- | --- |
| 400 | 检查是否只传了单个合法日期 |
| 401 | 凭据、员工或岗位失效，停止轮询并通知管理员 |
| 403 | 缺少专属读取范围或查看权限，停止轮询并核对授权 |
| 429 | 降低频率并按服务端指示重试 |
| 502 | 企微读取失败且没有可用快照，保留上次处理状态 |
| 503 | 企微配置或模板缺失、异常或正在变更，核对配置后重试 |

## ERP 维护

服务端在 `WeComJournalPolicy` 按企业和应用登记日报模板。每个条目都有唯一的 `template_id`、`name`、`start_hour` 和布尔值 `allow_stat_denied`。按审批结果仅为允许的模板开启最后一项，只对统计接口返回 60030 生效。其余错误仍按整天失败处理。实际模板清单不进仓库。模板配置变更后，旧范围快照失效。

正式和测试各维护一条 `MuseJournalBinding`，各自固定员工和登录账号。生成和吊销须指定用途并校验该条记录的版本，不能靠姓名、当前浏览器身份或请求参数更改人选。生成、确认、换证和读取均核对当前绑定。在职总经理须仍有查看工作日志权限。仅预先核定的在职测试管理员免总经理岗位和日志权限检查，仍须账号有效、本人绑定、管理员身份及有效任职。回调核实后由运维在服务器执行 `python manage.py muse_journal_oauth verify --uri <核实的完整地址>` 一次。只有代码中限定且已启用的地址可注册，公网请求不能自动添加地址。

链接使用 32 字节随机值，服务端只存 SHA-256 摘要。外层代理从请求行移除查询参数，仅对该路径覆盖转交的专用头。应用在会话和认证处理之前清除原始参数。按 `event=muse_authorize_get` 查询是否收到格式正确的凭证和响应状态，不记录凭证、正文和访问令牌。若收到 `invite_supplied=False`，优先核对 Muse 是否保留完整授权地址。

用 `python manage.py muse_journal_oauth list --employee-code <员工编码>` 根据授权时间找到连接编号。用 `python manage.py muse_journal_oauth revoke --grant-id <授权编号>` 独立吊销指定连接。审计记录授权或读取人、时间、查询日期、结果状态与是否回退，不保存正文、名单或凭据。

管理员和测试仍可沿用原[安全领取页](https://erp.cnhitree.com/api/assistant/v1/manager/work-journals/token)和原有权限校验。手动签发使用 `python manage.py manager_journal_token issue <员工编码>`，72 小时内限领取一次。手动吊销使用 `python manage.py manager_journal_token revoke <员工编码>`，只影响该员工的手动日报凭据。OAuth、手动和厂长凭据彼此独立。
