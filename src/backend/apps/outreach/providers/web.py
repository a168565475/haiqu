"""读公司官网（M5-T3）：只读公开网页，遵守 robots.txt，超时、大小、类型都有限制，只取正文文字。

安全闸门：
- 非生产环境只能读本机测试网站（OUTREACH_DEV_WEB_HOSTS，支持「*.test」这种写法）；
- 生产环境不允许读内网 / 本机地址（含跳转后的地址），防止有人借官网栏位探测我们的服务器。
"""
import ipaddress
import re
import socket
import urllib.error
import urllib.request
import urllib.robotparser
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from django.conf import settings
from django.utils import timezone

from apps.mailer.safety import outreach_environment

from ..net import direct_opener
from .base import FetchedPage, ProviderError

USER_AGENT = "Mozilla/5.0 (compatible; OutreachVerifier/1.0; company website check)"
MAX_BYTES = 2 * 1024 * 1024
MAX_TEXT = 20000
TIMEOUT = 15
SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe", "head"}
BLOCK_TAGS = {"p", "div", "section", "article", "li", "ul", "ol", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td",
              "th", "header", "footer", "nav", "main", "aside", "table", "blockquote", "dd", "dt"}


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self.description = ""
        self.links: list[tuple[str, str]] = []
        self._skip = 0
        self._in_title = False
        self._href = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "meta" and (attrs.get("name") or "").lower() in ("description", "og:description"):
            self.description = self.description or (attrs.get("content") or "").strip()
        if tag in SKIP_TAGS and tag != "head":
            self._skip += 1
        if tag in BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "a" and attrs.get("href"):
            self._href, self._link_text = attrs["href"], []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in SKIP_TAGS and tag != "head" and self._skip:
            self._skip -= 1
        if tag in BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(self._link_text).strip()))
            self._href = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip:
            return
        self.parts.append(data)
        if self._href is not None:
            self._link_text.append(data.strip())

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t\r\f\v\xa0]+", " ", line).strip() for line in raw.split("\n")]
        return "\n".join(line for line in lines if line)


def html_to_text(html: str, *, max_text: int = MAX_TEXT) -> tuple[str, str, str, list[tuple[str, str]]]:
    """返回（标题、描述、正文、链接列表）。正文最多 max_text 字。"""
    parser = _TextParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - 坏网页尽量取到多少算多少
        pass
    return unescape(parser.title).strip()[:300], parser.description[:500], parser.text()[:max_text], parser.links


def _host_allowed_in_dev(host: str) -> bool:
    for pattern in settings.OUTREACH_DEV_WEB_HOSTS:
        pattern = pattern.strip().lower()
        if pattern.startswith("*.") and host.endswith(pattern[1:]):
            return True
        if host == pattern:
            return True
    return False


def ascii_url(url: str) -> str:
    """网址里有非英文字符（如 strandundcampingmöbel、кириллица）时转成可以发出去的写法；域名用 IDNA。"""
    parts = urlsplit(url)
    try:
        host = parts.hostname.encode("idna").decode("ascii") if parts.hostname else ""
    except UnicodeError:
        raise ProviderError("BAD_URL", f"网址不对：{url}") from None
    netloc = host + (f":{parts.port}" if parts.port else "")
    safe = "/%:@!$&'()*+,;=-._~"
    return urlunsplit((parts.scheme, netloc, quote(parts.path, safe=safe), quote(parts.query, safe=safe + "?"), ""))


def check_url_allowed(url: str) -> None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        raise ProviderError("BAD_URL", f"不是网页地址：{url}")
    if outreach_environment() != "production":
        if not _host_allowed_in_dev(host):
            raise ProviderError("DEV_WEB_HOST_NOT_ALLOWED", f"开发 / 测试环境只能读本机测试网站，拒绝读 {host}")
        return
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, parts.port or 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        raise ProviderError("DNS_FAILED", f"找不到网站 {host}") from None
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global:
            raise ProviderError("PRIVATE_ADDRESS", f"{host} 指向内网地址，不读")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url_allowed(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener():
    # 直连，不走获客代理（见 apps/outreach/net.py）；连的就是上面查过 DNS 的地址
    return direct_opener(_CheckedRedirect())


def _get(url: str, *, accept_html: bool = True) -> tuple[int, str, str]:
    url = ascii_url(url)
    check_url_allowed(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.8",
                                                   "Accept-Language": "en,*;q=0.5"})
    try:
        with _opener().open(request, timeout=TIMEOUT) as response:
            ctype = response.headers.get("Content-Type", "")
            if accept_html and "html" not in ctype.lower() and "text/plain" not in ctype.lower():
                raise ProviderError("NOT_HTML", f"不是网页（{ctype or '未知类型'}）")
            data = response.read(MAX_BYTES + 1)
            charset = response.headers.get_content_charset() or "utf-8"
            return response.status, response.geturl(), data[:MAX_BYTES].decode(charset, errors="replace")
    except ProviderError:
        raise
    except urllib.error.HTTPError as exc:
        raise ProviderError("HTTP_ERROR", f"网站返回 {exc.code}") from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        code = "TIMEOUT" if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in str(reason) else "UNREACHABLE"
        raise ProviderError(code, f"网站打不开：{reason}"[:200]) from None


class WebPageFetcher:
    """真实网页读取。每个域名的 robots.txt 在这个对象里缓存（一次核验用一个对象）。"""

    def __init__(self):
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def _robots_allow(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            parser = urllib.robotparser.RobotFileParser()
            try:
                status, _, text = _get(base + "/robots.txt", accept_html=False)
                parser.parse(text.splitlines()) if status == 200 else parser.parse([])
            except ProviderError as exc:
                if exc.code in ("DEV_WEB_HOST_NOT_ALLOWED", "PRIVATE_ADDRESS", "BAD_URL"):
                    raise
                parser.parse([])  # 没有 robots.txt 视为允许
            self._robots[base] = parser
        return self._robots[base].can_fetch(USER_AGENT, url)

    def fetch(self, url: str) -> FetchedPage:
        url = ascii_url(url)
        check_url_allowed(url)
        if not self._robots_allow(url):
            raise ProviderError("ROBOTS_DISALLOWED", "网站的 robots.txt 不允许读取")
        status, final_url, html = _get(url)
        return FetchedPage(url=final_url, status=status, text=html, fetched_at=timezone.now())


def same_site_links(base_url: str, links: list[tuple[str, str]]) -> list[tuple[str, str]]:
    host = (urlsplit(base_url).hostname or "").lower().removeprefix("www.")
    found, seen = [], set()
    for href, label in links:
        absolute = urljoin(base_url, href.strip()).split("#", 1)[0]
        parts = urlsplit(absolute)
        if parts.scheme not in ("http", "https") or (parts.hostname or "").lower().removeprefix("www.") != host:
            continue
        if absolute.rstrip("/") in seen or absolute.rstrip("/") == base_url.rstrip("/"):
            continue
        seen.add(absolute.rstrip("/"))
        found.append((absolute, label))
    return found
