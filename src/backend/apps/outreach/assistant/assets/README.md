# 业务助手资料（M7-T1，D23）

从旧 CRM（`skill_assets/`）原样收录，只读使用：

- `methods/`：「大宗师」129 项外贸销售方法（13 类），`catalog.json` 带每个文件的 SHA-256，加载时逐一校验。
- `hunter/`：「全球猎手」总指令、13 份分析方法、外贸网址导航、区域平台补充。旧 CRM 的 `sources.json` 校验码是按 Windows 换行（CRLF）算的，内容逐字节核对一致后按当前文件重算。
- `inquiry_reply_guide.md`：询盘回复主指令。

使用授权：客户购买的培训内容，开发负责人确认可在公司内部系统使用（DECISIONS D23）。不要改写这些文件；要改业务规则，改 `apps/outreach/assistant/` 里的代码和场景。
