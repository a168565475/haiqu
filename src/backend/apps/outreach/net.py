"""出网规则：容器里的 HTTP(S)_PROXY 是获客代理，只给 OpenAI、Hunter、Snov 用（它们照常读环境变量）。

其他请求（畅邮、XFindly、读客户官网、上线自检）一律用这里的直连 opener，不走代理：
畅邮按来源 IP 做白名单，要看到服务器自己的 IP；国内服务绕到海外再回来也没必要。
新加出网请求时默认用 DIRECT，要走代理得先跟甲方确认。
"""
import urllib.request


def direct_opener(*handlers) -> urllib.request.OpenerDirector:
    """不读 HTTP(S)_PROXY 的 opener；可以再加别的 handler（比如检查跳转）。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), *handlers)


DIRECT = direct_opener()
