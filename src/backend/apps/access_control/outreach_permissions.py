"""获客模块在 ERP 角色设置页开放的权限。"""

RESOURCES = {
    'outreach.leadcompany': ('获客客户', ('view', 'add', 'change')),
    'outreach.sequence': ('开发信', ('view', 'add', 'change')),
    'outreach.inboundlink': ('客户回信', ('view', 'change')),
    'outreach.assistantthread': ('业务助手对话', ('view', 'add')),
    'outreach.searchsettings': ('获客搜索设置', ('view', 'change')),
    'outreach.searchrun': ('客户搜索', ('add',)),
    'outreach.templateset': ('开发信模板', ('view', 'add', 'change', 'approve')),
    'mailer.sendsettings': ('发信设置', ('view', 'change')),
    'mailer.mailbox': ('发件邮箱', ('add', 'change')),
    'mailer.suppression': ('禁止发送名单', ('view', 'add')),
    'mailer.outboundmessage': ('发件记录', ('change',)),
    'ai_gateway.aisettings': ('AI 模型设置', ('view', 'change')),
}

OUTREACH_PERMISSIONS = {}
for resource, (label, actions) in RESOURCES.items():
    app, model = resource.split('.')
    for action in actions:
        OUTREACH_PERMISSIONS[f'{app}.{action}_{model}'] = (resource, label, action)
OUTREACH_PERMISSIONS['outreach.review_all_sequences'] = ('outreach.sequence', '开发信', 'review_all')
