# 总经理 Muse 工作日报

登录本人 ERP 账号后打开[安全领取页](https://erp.cnhitree.com/api/assistant/v1/manager/work-journals/token)。签发后 72 小时内可以领取一次。打开页面不会消耗凭据，点「领取专用 Token」后把它存入 Muse 的密钥设置。凭据不放在 URL、聊天、请求日志或客户端源码里。页面 3 分钟后清空显示，剪贴板由使用者自行管理。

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

## Muse 轮询建议

按北京时间每 10 分钟轮询，过零点后继续查前一天，至少覆盖到最晚的跨日周期结束。用 `date + template_id + id` 标识一条日报。首次出现的单号算新交，同一单号的 `content_hash` 改变算修改。哈希仅计算展示字段的标题、正文和顺序，使用 UTF-8、键排序、紧凑 JSON 及 SHA-256。推送成功后再记录已处理哈希。附件和图片沿用 ERP 的企微查看提示，不比较文件字节。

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

授权管理员用 `python manage.py manager_journal_token issue <员工编码>` 签发，已有有效凭据时拒绝覆盖。吊销用 `python manage.py manager_journal_token revoke <员工编码>`，不影响厂长凭据。待领密文自动过期，已领取的凭据由 ERP 实时校验，直至吊销或员工、角色失效。审计记录访问人、时间、查询日期、结果状态和是否回退，不保存正文、名单或凭据。
