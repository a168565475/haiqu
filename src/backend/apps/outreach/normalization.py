"""公司名、域名、邮箱的规范化，用于去重与查重。规则保守：只做大小写、空白、全角与前缀处理。"""
import re
import unicodedata
from urllib.parse import urlsplit

_WS = re.compile(r"\s+")
_NAME_PUNCT = re.compile(r"[\s.,，。、;；:：'\"“”‘’()（）\[\]【】&+/\\-]+")
# 只接受 ASCII 邮箱：旧数据里有「您的账号x@y.com近期发生一次异常登录」这类把整句话写进邮箱栏的情况。
_EMAIL = re.compile(
    r"^[a-z0-9!#$%&'*+/=?^_`{|}~.-]+@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]+)$"
)


def _nfkc(value: str) -> str:
    return unicodedata.normalize("NFKC", value or "")


def normalize_company_name(name: str) -> str:
    """全角转半角、去标点与空白、小写；不删除法律后缀或地域词（避免误合并）。"""

    return _NAME_PUNCT.sub("", _nfkc(name)).casefold()


def normalize_domain(url_or_host: str) -> str:
    """从网址或主机名取出小写域名，去掉 www. 与端口；无法解析时返回空串。"""

    value = _nfkc(url_or_host).strip()
    if not value:
        return ""
    if "://" not in value:
        value = "http://" + value
    try:
        host = urlsplit(value).hostname or ""
    except ValueError:
        return ""
    host = host.strip(".").lower()
    if host.startswith("www."):
        host = host[4:]
    if "." not in host:
        return ""
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return ""


def normalize_email(email: str) -> str:
    """去空白、小写；格式不合法返回空串。"""

    value = _WS.sub("", _nfkc(email)).strip("<>").lower()
    return value if _EMAIL.match(value) else ""


def email_domain(email: str) -> str:
    normalized = normalize_email(email)
    return normalized.rsplit("@", 1)[1] if normalized else ""
