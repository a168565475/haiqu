# 获客模块部署说明（给负责部署的一方）

每个阶段合并进发布分支后，随 ERP 正常发布，并额外执行下面的步骤。

## M0（当前）

M0 没有数据表、没有页面、没有后台任务需要常驻，**随发布上线不需要任何额外操作**，也不会改变现有功能。

需要在服务器环境变量文件中显式写入（缺省值也安全，但建议写明）：

```
OUTREACH_ENVIRONMENT=production
OUTREACH_SEND_ENABLED=False
```

上线后执行 `python manage.py check`，预期会看到 `outreach.W002`（生产仍在使用假实现）——这是提醒，不影响运行，等 M2/M3 配置真实服务后消失。

## M2：发信通道与发送队列

1. 迁移（只针对获客模块）：`python manage.py migrate mailer`（新增发信设置表；发件记录加回复地址、收件人国家、退订令牌）。
2. 环境变量：
   ```
   OUTREACH_MAIL_TRANSPORT=smtp
   OUTREACH_PUBLIC_BASE_URL=https://<ERP 正式域名>    # 退订链接的前缀，收件人必须能打开
   OUTREACH_SEND_ENABLED=False                      # 仍保持关闭，试运行日期由开发负责人确认后再打开
   ```
3. 常驻 worker：在服务器 compose 中增加一个服务，镜像与 backend 相同，命令 `python manage.py run_outreach_worker --watch --interval 5`。外发开关关闭时它只会把信标记为「已拦截（SEND_DISABLED）」，不会发出去。
4. 反向代理：`/api/v1/outreach/unsubscribe/` 必须能从公网匿名访问（收件人点退订）；其他接口照旧需要登录。
5. 权限：新增 `mailer.view_sendsettings` / `change_sendsettings`（发信设置）、`mailer.change_outboundmessage`（取消排队中的信）、`mailer.change_mailbox`（启停发件地址），按需分配给角色。
6. 上线后 `python manage.py check`：`OUTREACH_PUBLIC_BASE_URL` 不是 https 正式域名时会出现 `outreach.W003`。

## M3：开发信生成（进行中，先列已知项）

- 迁移：`python manage.py migrate ai_gateway`（模型设置、多个 Key、调用记录；0003 会把旧的单个 Key 搬进 Key 表）；`python manage.py migrate outreach`（模板加「示例」标记和审定权限）。
- 权限：`outreach.view_templateset` / `add_templateset` / `change_templateset`（看、建、改模板），`outreach.approve_templateset`（审定、启用、停用，只给客户指定的审定人）。
- 正式环境不要导入示例模板；客户审定的原文在页面「获客 → 开发信模板」录入并审定、启用。
- 环境变量：`OUTREACH_MAILBOX_FERNET_KEYS`（必填，用来加密页面上保存的 API Key 和邮箱密码；生成后不要改，轮换时把新密钥放在最前面、旧的保留在后面）。
- Key（可多个）、型号、推理强度、单价由开发负责人在页面「获客 → AI 模型设置」里填，不需要写进服务器环境变量；也支持环境变量 `OUTREACH_LLM_PROVIDER=openai`、`OUTREACH_OPENAI_API_KEY`、`OUTREACH_OPENAI_MODEL`、`OUTREACH_OPENAI_BASE_URL`，页面上填了的项优先。
- 权限：`ai_gateway.view_aisettings`（看）、`ai_gateway.change_aisettings`（改 Key、测试连接），只给开发负责人或管理员。
- 可选环境变量 `OUTREACH_SENDER_COMPANY`（落款里的我方公司名，默认 Hitree）。
- **服务器必须能访问 OpenAI 接口**（中国大陆服务器通常不能）。由客户方在上线前解决（海外节点、代理或 Azure），上线后用 `python manage.py check_llm_connection` 验证。

## 后续阶段（届时补充具体内容）

- **迁移只针对获客模块**：`python manage.py migrate ai_gateway`、`migrate mailer`、`migrate outreach`，不要借机执行其他模块未审核的迁移。
- **常驻 worker**（M2 起）：在服务器 compose 中增加一个服务，命令 `python manage.py run_outreach_worker --watch --interval 5`，镜像与 backend 相同。
- **环境变量**（M2/M3 起）：邮箱密码加密密钥、模型 API Key、知识库地址与 Token 等，届时列出。
- **外发开关**：`OUTREACH_SEND_ENABLED=True` 只在甲方确认切换日期后打开。
