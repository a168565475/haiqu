"""公司的领英 / Facebook / Instagram 主页。

- 官网核验时从官网页面的链接里找（来源「官网」，可信）。
- 「AI 找关键人」联网搜索时顺带找（来源「AI 搜索」，待核对）；官网上找到的会替换 AI 找到的，人工填的不动。
"""
import re
from urllib.parse import urljoin, urlsplit

NETWORKS = {"linkedin": "领英", "facebook": "Facebook", "instagram": "Instagram"}
SOURCE_SITE, SOURCE_AI = "官网", "AI 搜索"

_PATTERNS = {
    "linkedin": re.compile(r"^(?:[a-z]{2,3}\.)?linkedin\.com/(company|showcase|school)/([^/?#]+)", re.I),
    "facebook": re.compile(r"^(?:m\.|business\.)?facebook\.com/(?!sharer|share|dialog|plugins|tr\b|login|groups/?$|events|"
                           r"watch|hashtag|policies|help|privacy|photo|story|permalink)([A-Za-z0-9.\-_]{2,100})/?$", re.I),
    "instagram": re.compile(r"^instagram\.com/(?!p/|reel|explore|accounts|stories|share)([A-Za-z0-9._]{2,30})/?$", re.I),
}
_FB_PROFILE = re.compile(r"^(?:m\.)?facebook\.com/profile\.php$", re.I)


def normalize(network: str, url: str) -> str:
    """看起来是这个平台的公司主页就返回干净的网址，否则返回空。"""
    url = (url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url if "://" in url else "https://" + url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = re.sub(r"/{2,}", "/", parts.path).rstrip("/")
    target = f"{host}{path}"
    if network == "facebook" and _FB_PROFILE.match(target):
        page_id = re.search(r"(?:^|&)id=(\d{5,})", parts.query)
        return f"https://www.facebook.com/profile.php?id={page_id.group(1)}" if page_id else ""
    match = _PATTERNS[network].match(target)
    if not match:
        return ""
    if network == "linkedin":
        return f"https://www.linkedin.com/{match.group(1).lower()}/{match.group(2)}"
    return f"https://www.{network}.com/{match.group(1)}"


def from_links(base_url: str, links) -> dict[str, str]:
    """网页上的链接里挑出各平台的公司主页（每个平台取第一个）。"""
    found: dict[str, str] = {}
    for href, _ in links or []:
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        url = urljoin(base_url, href)
        for network in NETWORKS:
            if network not in found:
                clean = normalize(network, url)
                if clean:
                    found[network] = clean
    return found


def merge(current: dict | None, found: dict[str, str], source: str) -> dict:
    """把找到的合进公司的 social_links：{network: {url, source}}。人工填的不动；官网的替换 AI 的。"""
    result = {k: dict(v) for k, v in (current or {}).items() if isinstance(v, dict) and v.get("url")}
    for network, url in found.items():
        if network not in NETWORKS or not url:
            continue
        existing = result.get(network)
        if existing and (existing.get("source") not in (SOURCE_SITE, SOURCE_AI) or
                         (existing.get("source") == SOURCE_SITE and source == SOURCE_AI)):
            continue
        result[network] = {"url": url, "source": source}
    return result
