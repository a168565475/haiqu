# 嗨趣 BOM · WorkBuddy 专属包

## 经办人怎么用

只用负责人单独发给本人的专属 ZIP。文件不用解压，不把它转发、上传网盘、发到群里或交给对话读取。

1. 在 WorkBuddy 桌面端的「专家·技能·连接器」进入「技能」，在「添加技能 → 上传技能」中拖入这个 ZIP。按客户端实际显示完成安全检查。普通对话框收到 ZIP 不代表安装完成。[WorkBuddy 技能安装说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
2. 选「BOM 物料管理专家」，附一张整理好的用料表，说“用嗨趣 BOM 试点导入这张用料表，生产任务号是【完整单号】。先给我看用料，等我同意后只存草稿，保存后回读。”
3. 核对每款件数、共用采购量和待核选项。多款单看完明细再回复本版分款确认句。保存后发回任务号、草稿号、版本、行数、差异和待核项。首单等负责人核对并明确通知后再在 ERP 确认，不能用草稿采购。

首次使用时脚本自动配对，之后在同一用户目录复用。不需要打开 ERP 领取页、输入密码、复制令牌、编辑配置或重启 WorkBuddy。电脑须能运行 Python 3 和本地技能，允许访问 ERP。缺少本地运行条件、提示无权或连接失败时联系负责人，别发配置、邀请或本机密钥。

## 运维签发

发布前不能发包。先根据项目流程在目标环境核对变更、备份和迁移计划。此次只增加 `boms.0026_workbuddy_pairing` 的邀请表，不批量生成邀请或改变现有连接。沿用正式站专用代理设置，只为内外层补通 POST `/mcp/bom-import/pair`，与原 BOM MCP 路径同样关闭请求日志，禁止缓存请求体和把请求正文记入错误跟踪。上线检查匿名错误请求被拒、已有上传和领取入口不变。不得把本地整个 Nginx 模板覆盖到正式站。

只在明确获得正式签发许可后执行。先在「BOM 导入设置」核实试点名单、在职状态、完整工号、姓名和当前任职代码。签发时按完整工号唯一查找，不用同名、工号前缀或猜测角色。已有有效 BOM 凭据会阻止签发，先核实原设备，不能静默覆盖。

用 `python manage.py bom_workbuddy status 完整工号` 查看状态。签发通过经批准的非交互运维连接，把后台命令标准输出直接送到同版本本地打包器的标准输入。以下示例在能直接运行后端和打包器的隔离环境中演示，正式站须按现有方式隔开远端后端和本机打包器。使用新文件名和仅自己可读的本地目录，先检查目标路径未占用。不要开启命令追踪、录屏、终端回显或管道日志。

```sh
set -eo pipefail
umask 077
test ! -e "$OUTPUT_ZIP"
python src/backend/manage.py bom_workbuddy invite "$EMPLOYEE_CODE" --role "$ROLE_CODE" --expect-name "$EMPLOYEE_NAME" |
  python3 -B deploy/workbuddy_import/package.py --paired-stdin "$OUTPUT_ZIP"
```

核对 ZIP 根目录只有 `hitree-bom-pilot/`，包含 SKILL.md、属性写法对照.md、scripts/buddy.py、scripts/upload.py 和 pairing.json。只核对文件名与完整性，不打印配对文件内容。没有 pairing.json 的结构检查包不能发给员工。仅通过认可的一对一渠道交付给本人。WorkBuddy 可能对上传的技能做云端安全检查，签发前须确认允许接收一次性邀请的渠道。

## 有效期、停用与回退

- 邀请限 24 小时内首次使用，先取得文件的人可能抢先配对。配对前丢失或打包失败，先查看状态，用 `bom_workbuddy revoke 完整工号` 撤销待用邀请。明确换发时才加 `--replace`，不为已连接设备重发。
- 私密连接保存在本人电脑用户目录的 `.workbuddy/haiqu-bom/`，Windows 通过当前用户 DPAPI 保护，其他系统文件权限 0600。ERP 只存摘要。配对和正常使用不依赖 mcp.json，既有厂长、日报和其他连接保持不变。
- 审计类型 `BOM_IMPORT_PAIRING` 记录 ISSUE、PAIR、REVOKE。签发操作属于运维，不能记成员工本人操作。名单移除另记在 `BOM_IMPORT_POLICY`。邀请失效不代表已建立的连接撤销。
- 如果怀疑他人已配对、需要换机或暂停试点，在 ERP「BOM 导入设置」取消该员工并保存，已用凭据和待用邀请一起失效。核实后再加回，重新签发。停用某人的配对不需要打开全局「暂停确认导入单」。
- 需要整体回退时先撤销受影响的试点权限，检查审计和连接状态，再按原流程退回后端及代理配置。旧版仍识别既有 BOM 凭据，仅回退程序不足以吊销。保留邀请表供追查，不删除业务单据或回写已确认 BOM。
