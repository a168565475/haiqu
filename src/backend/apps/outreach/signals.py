"""获客模块发出的信号：给别的模块订阅（比如企业微信通知），获客模块不依赖它们。

customer_replied：客户真人回信，对上了线索联系人和负责业务员，事务提交后发出。人工改分类时不发。
    参数：link_id（InboundLink 的 id）、owner_employee_id（负责业务员）、notice（通知用的内容，见 replies.reply_notice）。
    同一封信重新让 AI 判断时可能再发一次，订阅方按 link_id 去重。订阅方出错只记日志，不影响停发和收信。
"""
from django.dispatch import Signal

customer_replied = Signal()
