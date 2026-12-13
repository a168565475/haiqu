"""官网核验时顺带找对外邮箱。

先看已经读过的页面（mailto 链接、正文里写出来的邮箱，包括 ＠、[at]、★ 这类写法和 Cloudflare 加密的写法）；
没找到再读最多 2 个联系 / 法律信息 / 公司信息页（如 お問い合わせ、特定商取引法に基づく表記、会社概要、Impressum）。
只收和官网同一个域名的邮箱；招聘、隐私、不回复这类地址不要。只有联系表单的，记下表单页。
"""
import re
import unicodedata
from urllib.parse import unquote

from .normalization import email_domain, normalize_domain, normalize_email
from .providers.web import same_site_links

MAX_CONTACT_PAGES = 2

# 按顺序挑：先联系页，再法律信息页，再公司信息页
CONTACT_PAGE_WORDS = (
    ("contact", "kontakt", "contatt", "contacto", "inquiry", "enquiry", "toiawase", "otoiawase",
     "お問い合わせ", "お問合せ", "問い合わせ", "問合せ", "联系"),
    ("impressum", "imprint", "legal", "mentions", "aviso-legal", "tokusho", "tokutei", "law",
     "特定商取引", "特商法"),
    ("company", "corporate", "about", "unternehmen", "会社概要", "会社情報", "企業情報", "運営会社", "profile"),
)

SKIP_LOCAL_PARTS = (
    "noreply", "no-reply", "donotreply", "do-not-reply", "privacy", "kojinjoho", "personal", "recruit", "saiyo", "jobs",
    "job", "career", "careers", "bewerbung", "press", "pr", "ir", "abuse", "postmaster", "hostmaster", "webmaster",
    "dpo", "datenschutz", "gdpr",
)
PREFERRED_LOCAL_PARTS = (
    "sales", "export", "import", "trade", "b2b", "wholesale", "oroshi", "business", "purchasing", "einkauf", "buying",
    "info", "contact", "inquiry", "office", "mail", "shop", "support",
)
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif")

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# 日本网站常把 @ 写成 ★ ☆ ◎ 或 [at]，防垃圾邮件
WRITTEN_AT = re.compile(
    r"([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\)|\{at\}|<at>|★|☆|◎|●|◆|■|\[@\]|\(@\))\s*([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)",
    re.I)
CLOUDFLARE = re.compile(r'data-cfemail="([0-9a-fA-F]+)"|/cdn-cgi/l/email-protection#([0-9a-fA-F]+)')
FORM = re.compile(r"<form\b", re.I)
TEXTAREA = re.compile(r"<textarea\b", re.I)


def _cloudflare(hex_value: str) -> str:
    try:
        data = bytes.fromhex(hex_value)
    except ValueError:
        return ""
    return "".join(chr(byte ^ data[0]) for byte in data[1:]) if len(data) > 1 else ""


def emails_on_page(html: str, text: str, links) -> list[str]:
    """一页里写出来的邮箱（已规范化、去重，按出现顺序）。"""
    found = []
    for href, _label in links:
        if href.lower().startswith("mailto:"):
            found.append(unquote(href[7:]).split("?", 1)[0])
    for match in CLOUDFLARE.finditer(html or ""):
        found.append(_cloudflare(match.group(1) or match.group(2)))
    plain = unicodedata.normalize("NFKC", text or "")
    found += EMAIL.findall(plain)
    found += [f"{local}@{domain}" for local, domain in WRITTEN_AT.findall(plain)]
    result = []
    for item in found:
        for part in re.split(r"[,;\s]+", item):
            email = normalize_email(part.strip(".:"))
            if email and email not in result and not email.endswith(IMAGE_SUFFIXES):
                result.append(email)
    return result


def has_contact_form(html: str) -> bool:
    return bool(FORM.search(html or "") and TEXTAREA.search(html or ""))


def belongs_to_site(email: str, website: str) -> bool:
    site, domain = normalize_domain(website), email_domain(email)
    if not site or not domain:
        return False
    return domain == site or domain.endswith("." + site) or site.endswith("." + domain)


def usable(emails: list[str], website: str) -> list[str]:
    """同域名、不是招聘 / 隐私 / 不回复的地址，按「销售 > 通用 > 其他」排好。"""
    keep = [email for email in emails if belongs_to_site(email, website)
            and email.split("@", 1)[0] not in SKIP_LOCAL_PARTS]

    def rank(email):
        local = email.split("@", 1)[0]
        for index, word in enumerate(PREFERRED_LOCAL_PARTS):
            if local == word or local.startswith(word + "-") or local.startswith(word + "_") or local.startswith(word + "."):
                return index
        return len(PREFERRED_LOCAL_PARTS)

    return sorted(keep, key=rank)


def contact_page_links(base_url: str, links, already: set[str]) -> list[str]:
    candidates = [(url, label) for url, label in same_site_links(base_url, links) if url.rstrip("/") not in already]
    chosen = []
    for words in CONTACT_PAGE_WORDS:
        for url, label in candidates:
            haystack = f"{unquote(url)} {label}".lower()
            if url not in chosen and any(word in haystack for word in words):
                chosen.append(url)
                break
        if len(chosen) >= MAX_CONTACT_PAGES:
            break
    return chosen
