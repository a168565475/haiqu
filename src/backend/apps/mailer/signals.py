"""发信模块对外的通知。其他模块（如获客的开发信序列）订阅，发信模块不依赖它们。

message_finished：一封信有了最终结果（已发送 / 已拦截 / 发送失败 / 结果不明），事务提交后发出。
参数：message_id、status、error_code。
"""
from django.dispatch import Signal

message_finished = Signal()
