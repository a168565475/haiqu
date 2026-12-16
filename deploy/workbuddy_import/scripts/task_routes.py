"""打包到会话模块的固定生产任务操作，不能发送任意业务路径。"""
import re
from urllib.parse import urlsplit


def require_task_route(method, path):
    url = urlsplit(path)
    if url.scheme or url.netloc or url.fragment or any(x in path for x in ("\r", "\n", "\t", "\\")):
        raise ErpError("无效的生产任务操作。")
    if method == "GET":
        if url.path in (ME, TASKS, TASKS + "options/", "/api/v1/products/"):
            return
        if not url.query and re.fullmatch(r"/api/v1/(?:production-tasks|product-catalog)/[0-9a-f-]{36}/", path):
            return
    if method == "POST" and path in (LOGIN, TASKS, TASKS + "reserve-contract-number/"):
        return
    raise ErpError("该操作不属于生产任务录入。")
