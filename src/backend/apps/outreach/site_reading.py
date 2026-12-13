"""写开发信前多读几页客户官网：挑产品 / 品类页（不是新闻、联系、购物车），去掉每页都一样的菜单文字，存成证据。

核验只读首页 + 最多 2 页（常常是「关于我们」「新闻」，摘出来大半是菜单），AI 填空时看不出对方具体卖什么。
这里在研究之前补读最多 MAX_PAGES 页，同一家公司读过就不再读（看证据里有没有这些页）。读不到不影响生成。
"""
import logging
import time
from datetime import timedelta
from urllib.parse import unquote, urlsplit

from django.utils import timezone

from .models import Evidence, EvidenceSource, LeadCompany
from .providers.base import ProviderError
from .providers.web import html_to_text, same_site_links

logger = logging.getLogger(__name__)

MAX_PAGES = 4
EXCERPT_CHARS = 4000
MIN_CONTENT = 200  # 去掉菜单后少于这么多字的页面不存
FULL_TEXT = 400_000  # 有的网店菜单就几万字：整页读完再去菜单，不然剩下的全是菜单
FRESH_FOR = timedelta(days=30)  # 30 天内读过产品页的不再读

# 链接地址或文字里有这些词的，多半是我们关心的产品 / 品类页（权重 2：具体品类；权重 1：笼统的产品 / 目录）。
SPECIFIC_WORDS = (
    "chair", "stuhl", "stühle", "sedia", "sedie", "silla", "chaise", "стул", "кресл", "cadeira", "椅", "チェア",
    "camping", "kemping", "кемпинг", "туризм", "outdoor", "アウトドア", "キャンプ", "garden", "garten", "giardino", "jardin",
    "jardín", "jardim", "сад", "дач", "ガーデン", "beach", "strand", "spiaggia", "playa", "plage", "praia", "пляж",
    "table", "tisch", "tavol", "mesa", "стол", "tent", "zelt", "tenda", "tienda", "barraca", "палат", "テント",
    "gazebo", "pavillon", "шатер", "шатёр", "umbrella", "parasol", "sonnenschirm", "ombrellon", "sombrilla", "guarda-sol",
    "зонт", "bed", "liege", "lettino", "tumbona", "раскладушк", "wagon", "bollerwagen", "carrello", "тележк", "furniture",
    "möbel", "moebel", "mobili", "muebles", "meubles", "móveis", "мебел", "家具",
)
GENERAL_WORDS = ("product", "produkt", "prodott", "producto", "produit", "produto", "catalog", "katalog", "каталог",
                 "category", "kategorie", "categor", "collection", "kollektion", "sortiment", "assortment", "shop", "товар")
SKIP_WORDS = (
    "news", "blog", "aktuell", "novost", "новост", "press", "career", "karriere", "job", "vacanc", "вакан", "login",
    "account", "konto", "cart", "warenkorb", "корзин", "basket", "checkout", "privacy", "datenschutz", "impressum",
    "agb", "terms", "cookie", "contact", "kontakt", "контакт", "faq", "hilfe", "help", "delivery", "versand", "доставк",
    "oplata", "оплат", "payment", "zahlung", "return", "retour", "возврат", "wishlist", "compare", "vergleich", "search",
    "suche", "поиск", "sitemap", "about", "ueber", "über", "о-компании", "o-kompanii",
)
SKIP_SUFFIXES = (".pdf", ".jpg", ".jpeg", ".png", ".webp", ".zip", ".xml")


def _score(url: str, label: str) -> int:
    """只看路径和链接文字，不看域名（域名里有 garten 之类的词，每个链接都会沾光）。"""
    parts = urlsplit(url)
    path = unquote(parts.path).lower()
    haystack = f"{path} {unquote(parts.query).lower()} {label.lower()}"
    if path.endswith(SKIP_SUFFIXES) or any(word in haystack for word in SKIP_WORDS):
        return 0
    return 2 * sum(word in haystack for word in SPECIFIC_WORDS) + sum(word in haystack for word in GENERAL_WORDS)


def pick_product_links(base_url: str, links, *, skip: set[str] = frozenset()) -> list[str]:
    scored = []
    for order, (url, label) in enumerate(same_site_links(base_url, links)):
        if url.rstrip("/") in skip:
            continue
        points = _score(url, label)
        if points:
            scored.append((-points, order, url))
    picked: list[str] = []
    for _, _, url in sorted(scored):
        path = urlsplit(url).path.rstrip("/") + "/"
        # 不同品类各读一页：已选页的子页或上级页跳过（不要 4 页都是帐篷的子分类）
        if any(path.startswith(other) or other.startswith(path) for other in
               (urlsplit(chosen).path.rstrip("/") + "/" for chosen in picked)):
            continue
        picked.append(url)
        if len(picked) == MAX_PAGES:
            break
    return picked


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def main_content(text: str, shared: set[str]) -> str:
    """去掉在首页或其他页也出现的行（菜单、页脚），留下这一页自己的内容。"""
    return "\n".join(line for line in _lines(text) if line not in shared)


def deepen(company: LeadCompany, *, fetcher=None, pause: float = 1.0, now=None) -> int:
    """补读产品 / 品类页，存成官网证据。返回新存的页数。读不到就算了，不报错。"""
    from .verification import home_url

    url = home_url(company.website_url)
    if not url:
        return 0
    now = now or timezone.now()
    recent = Evidence.objects.filter(company=company, source_type=EvidenceSource.WEBSITE, retrieved_at__gte=now - FRESH_FOR)
    if sum(1 for row in recent.values_list("url", flat=True) if _score(row, "")) >= 2:
        return 0  # 已经有两页以上产品页（上次补读过），不再读
    if fetcher is None:
        from .providers.registry import get_page_fetcher

        fetcher = get_page_fetcher()
    try:
        home = fetcher.fetch(url)
    except ProviderError as exc:
        logger.info("补读官网失败（%s）：%s", company.pk, exc.code)
        return 0
    _, _, home_text, links = html_to_text(home.text, max_text=FULL_TEXT)
    known = {row.rstrip("/") for row in Evidence.objects.filter(company=company, source_type=EvidenceSource.WEBSITE)
             .values_list("url", flat=True)}
    targets = pick_product_links(home.url, links, skip=known)
    if not targets:
        return 0
    pages = []
    for target in targets:
        time.sleep(pause)
        try:
            page = fetcher.fetch(target)
        except Exception:  # noqa: BLE001 - 一页读不了就跳过，不影响其他页
            continue
        title, description, text, _ = html_to_text(page.text, max_text=FULL_TEXT)
        pages.append((page.url, title, description, text))
    shared = set(_lines(home_text))
    seen: dict[str, int] = {}
    for *_, text in pages:
        for line in set(_lines(text)):
            seen[line] = seen.get(line, 0) + 1
    shared |= {line for line, count in seen.items() if count > 1 and len(pages) > 2}
    stored = 0
    for page_url, title, description, text in pages:
        content = main_content(text, shared)
        if len(content) < MIN_CONTENT:
            continue
        excerpt = "\n".join(part for part in (title, description, content) if part)[:EXCERPT_CHARS]
        Evidence.objects.update_or_create(company=company, source_type=EvidenceSource.WEBSITE, url=page_url[:1000],
                                          defaults={"excerpt": excerpt, "retrieved_at": now})
        stored += 1
    return stored
