import logging
import re


class WeComAccessLogFilter(logging.Filter):
    """企微回调和 Muse 授权只记录路径，隐藏查询参数。"""

    callback_query = re.compile(r"(/api/auth/wecom/callback/|/oauth/(?:authorize|register|token))\?[^\s]*")

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(
                self.callback_query.sub(r"\1", item) if isinstance(item, str) else item
                for item in record.args
            )
        if isinstance(record.msg, str):
            record.msg = self.callback_query.sub(r"\1", record.msg)
        return True
