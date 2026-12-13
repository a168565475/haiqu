# 业务助手资料（M7-T1，D23）

从旧 CRM（`skill_assets/`）原样收录，只读使用：

- `methods/`：「大宗师」129 项外贸销售方法（13 类），`catalog.json` 带每个文件的 SHA-256，加载时逐一校验。
- `hunter/`：「全球猎手」总指令、13 份分析方法、外贸网址导航、区域平台补充。旧 CRM 的 `sources.json` 校验码是按 Windows 换行（CRLF）算的，内容逐字节核对一致后按当前文件重算。
- `inquiry_reply_guide.md`：询盘回复主指令。
- `deal_models/`：「外贸成交助手 · 八大模型」（另一家培训机构的资料，客户转来；2026-12-13 按 Jack 的要求收进业务助手）。
  `stage1.txt`–`stage7.txt` 是第一到第七阶段的 TXT 原文；`stage8.txt` 是第八阶段 Word（.doc）用 macOS `textutil` 转出的文字；
  `agent.txt` 是原智能体的设置（描述、补充背景、提示词），代码只取「你的身份是」到「提示词 2」之间的那段指令。
  文字逐字未改，只把 Windows 换行（CRLF）统一成 LF；`sources.json` 的校验码按现在的文件算。
  `stage8_tags.json` 不是原文，是我们加的标注：第八阶段按行号切成 501 条，每条标场合（嫌贵砍价、已读不回……）和建议
  （保留 / 熟客才用 / 去掉）。2026-12-13 由 AI 初标（gpt-6.2-sol，花费 $0.40）；`decided` 是客户审核后的决定，优先于 AI 的建议。
  业务助手只带「保留」和「熟客才用」的句子，按场合挑。审核表：`python manage.py deal_phrases_sheet --export 表.xlsx` 导出，
  客户填完用 `--apply 表.xlsx` 写回这个文件，再走 PR。

使用授权：客户购买的培训内容，开发负责人确认可在公司内部系统使用（DECISIONS D23）。不要改写这些文件；要改业务规则，改 `apps/outreach/assistant/` 里的代码和场景。
