"""指令搜索（M8）：业务员选一套现成指令、点选组成一段指令，按搜索方向分几次搜。和普通搜索并存，普通搜索不走这里。

- 每个国家 × 每个方向排一次搜索（SearchRun，kind=GUIDED）；家数多就多排几次。
- 同一批、同一国家一次只跑一个（search.claim_next），后一次按还差几家算；找够了后面的不再搜。
- AI 说的出处、规模、线索都要给网页，网页必须是这次真的打开过的，否则不要。
- 「我们的条件」（起订量、交期）从知识库取客户确认过的说法，业务员不能改。
"""
import math
import re
from dataclasses import dataclass
from datetime import timedelta
from statistics import linear_regression
from uuid import uuid4

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.ai_gateway.money import yuan

from . import search_terms, unfit
from .countries import country_options
from .generation.service import kb_pages
from .guided_options import (
    COMPANY_SUFFIXES, DIRECTION_BY_CODE, DIRECTIONS, DIRECTORY_SITES, PACK_ALIASES, PACK_TERMS, PAINS, SIZES,
)
from .models import (
    Evidence, EvidenceSource, SearchChannel, SearchKind, SearchRun, SearchRunStatus, SearchSettings, SearchTrigger,
)
from .normalization import normalize_domain
from .search_options import BUYER_TYPE_NAMES, PRODUCT_NAMES

MAX_PER_COUNTRY = 100
MAX_TOTAL = 200
QUEUE_LIMIT = 40  # 一个人同时排着的搜索最多几次
KNOWN_LIMIT = 300  # 告诉 AI 这个国家已有哪些客户，最多带最近的几家
TOKENS_PER_COMPANY = 700
FACTS_PAGE = "对外事实使用规则"
FACT_ROWS = {"MOQ": "起订量", "交期": "交期"}
FACTS_CACHE = "outreach:guided:conditions"
DEFAULT_RATES = {"per_run": 0.25, "per_company": 0.03}  # 美元；2026-12 线上记录和试搜的大致水平
OPEN = [SearchRunStatus.QUEUED, SearchRunStatus.RUNNING]
FOUND_ENOUGH = "已经找够"


# ── 我们的条件 ──

def conditions() -> list[dict]:
    """[{label, text}]：知识库「对外事实使用规则」里客户确认过的起订量、交期。读不了就是空的。"""
    cached = cache.get(FACTS_CACHE)
    if cached is not None:
        return cached
    text, _refs, _warnings = kb_pages([FACTS_PAGE])
    rows = []
    for name, label in FACT_ROWS.items():
        match = re.search(rf"^\|\s*{re.escape(name)}\s*\|\s*(.+?)\s*\|\s*$", text, re.M)
        value = re.sub(r"（[^（）]*(?:（[^（）]*）[^（）]*)*）", "", match.group(1)).strip() if match else ""
        if value:
            rows.append({"label": label, "text": value[:200]})
    cache.set(FACTS_CACHE, rows, 3600 if rows else 60)
    return rows


# ── 页面要的内容 ──

def cost_rates(now=None) -> dict:
    """估算搜索费用的两部分（美元）：每次搜索的固定开销、每找一家。按最近 30 天的记录算，记录太少或算不出就用默认值。"""
    now = now or timezone.now()
    rows = [(int((counts or {}).get("found") or 0), float(cost)) for cost, counts in SearchRun.objects.filter(
        status=SearchRunStatus.DONE, cost_usd__isnull=False, created_at__gte=now - timedelta(days=30),
    ).values_list("cost_usd", "counts")]
    if len(rows) >= 5 and len({found for found, _ in rows}) > 1:
        per_company, per_run = linear_regression(*zip(*rows))
        if per_company > 0 and per_run > 0:
            return {"per_run": round(per_run, 4), "per_company": round(per_company, 4)}
    return dict(DEFAULT_RATES)


def last_request(employee) -> dict | None:
    """这个人上次用的指令；里面已经没有的方向、痛点去掉。"""
    run = SearchRun.objects.filter(kind=SearchKind.GUIDED, requested_by_employee=employee).order_by("-created_at").first()
    request = dict((run.brief or {}).get("request") or {}) if run and employee else None
    if not request:
        return None
    request["directions"] = [code for code in request.get("directions", []) if code in DIRECTION_BY_CODE]
    request["pains"] = [code for code in request.get("pains", []) if code in PAINS]
    if request.get("size") not in SIZES:
        request["size"] = "ANY"
    return request


def page_options(employee) -> dict:
    rates = cost_rates()
    return {
        "directions": [{"value": item.code, "label": item.label} for item in DIRECTIONS],
        "sizes": [{"value": code, "label": label} for code, (label, _) in SIZES.items()],
        "pains": [{"value": code, "label": label, "group": group} for code, (label, _, group) in PAINS.items()],
        "conditions": conditions(), "last": last_request(employee), "cost_rates": rates,
        "cost_rates_cny": {name: round(float(yuan(value)), 4) for name, value in rates.items()},
        "max_per_country": MAX_PER_COUNTRY, "max_total": MAX_TOTAL,
    }


# ── 排队 ──

def _zh(words: list[str], names: dict) -> str:
    return "、".join(names.get(word.lower()) or word for word in words)


def describe(request: dict) -> str:
    """把点选的内容写成一段中文指令，存进搜索记录，结果里显示。"""
    countries = {item["value"]: item["zh"] for item in country_options()}
    parts = [f"帮我找 {request['count']} 家{'、'.join(countries.get(code, code) for code in request['markets'])}的"
             f"{_zh(request['buyer_types'], BUYER_TYPE_NAMES) or '买家'}",
             f"主推{_zh(request['products'], PRODUCT_NAMES)}"]
    if len(request["markets"]) > 1:
        parts[0] = parts[0].replace("帮我找 ", "每个国家帮我找 ", 1)
    if request["size"] != "ANY":
        parts.append(f"规模 {SIZES[request['size']][0]}")
    if request["pains"]:
        parts.append(f"客户痛点：{'、'.join(PAINS[code][0] for code in request['pains'])}")
    parts.append(f"从{'、'.join(DIRECTION_BY_CODE[code].label for code in request['directions'])}里找")
    if request["note"]:
        parts.append(f"补充：{request['note']}")
    return "，".join(parts) + "。"


def short(request: dict) -> str:
    """一句话说清搜什么：确认卡的标题、搜完的通知用。"""
    countries = [{item["value"]: item["zh"] for item in country_options()}.get(code, code) for code in request["markets"]]
    where = "、".join(countries[:3]) + (f" 等 {len(countries)} 国" if len(countries) > 3 else "")
    buyers = [BUYER_TYPE_NAMES.get(word.lower(), word) for word in request["buyer_types"]]
    return f"找{where}的{'、'.join(buyers[:2]) or '买家'}{'等' if len(buyers) > 2 else ''}"


def split(count: int, directions: list[str], limit: int) -> list[tuple[str, int]]:
    """[(方向, 找几家)]：家数平分给几次；方向比家数多时只用前面几个，家数多时方向轮着再来。"""
    times = max(min(len(directions), count), math.ceil(count / limit))
    base, extra = divmod(count, times)
    return [(directions[index % len(directions)], base + (index < extra)) for index in range(times)]


@dataclass(frozen=True)
class Plan:
    """一条指令怎么搜：哪个渠道、分成哪几次。只算不排队。"""

    channel: SearchChannel
    request: dict
    text: str  # 写成一段中文的指令
    pieces: tuple[tuple[str, int, str, int], ...]  # （国家, 第几次, 方向, 找几家）


def plan(*, markets: list[str], products: list[str], count: int, directions: list[str], buyer_types: list[str] | None = None,
         size: str = "ANY", pains: list[str] | None = None, note: str = "", preset: str = "") -> Plan:
    from . import search

    config = SearchSettings.load()
    codes = search.market_codes(markets, config)
    products, buyer_types = search._words(products), search._words(buyer_types)
    if not products:
        raise ValidationError({"products": ["请选主推品类。"]})
    if len(", ".join(products)) > 500 or len(", ".join(buyer_types)) > 500:
        raise ValidationError({"products": ["选得太多了，少选几个。"]})
    directions = list(dict.fromkeys(directions or []))
    if not directions or any(code not in DIRECTION_BY_CODE for code in directions):
        raise ValidationError({"directions": ["请选搜索方向。"]})
    if not 1 <= count <= MAX_PER_COUNTRY:
        raise ValidationError({"count": [f"每个国家最多找 {MAX_PER_COUNTRY} 家。"]})
    if count * len(codes) > MAX_TOTAL:
        raise ValidationError({"count": [f"一次最多找 {MAX_TOTAL} 家，现在是 {len(codes)} 个国家 × {count} 家。"]})
    channel = search.ready_channel()
    request = {"preset": preset, "markets": codes, "products": products, "buyer_types": buyer_types, "size": size,
               "pains": list(dict.fromkeys(pains or [])), "directions": directions, "note": " ".join(note.split())[:300], "count": count}
    pieces = tuple((code, step, direction, target) for code in codes
                   for step, (direction, target) in enumerate(split(count, directions, config.companies_per_search), 1))
    return Plan(channel, request, describe(request), pieces)


@transaction.atomic
def queue_guided(*, employee=None, **request) -> list[SearchRun]:
    planned, batch = plan(**request), uuid4()
    product, buyer_type = ", ".join(planned.request["products"]), ", ".join(planned.request["buyer_types"])
    return [SearchRun.objects.create(
        channel=planned.channel, kind=SearchKind.GUIDED, market=code, product=product, buyer_type=buyer_type, target_count=target,
        direction=direction, batch=batch, step=step, brief={"request": planned.request, "text": planned.text},
        trigger=SearchTrigger.MANUAL, requested_by_employee=employee) for code, step, direction, target in planned.pieces]


def waiting(employee) -> int:
    """他还有几次搜索没搜完。"""
    return SearchRun.objects.filter(status__in=OPEN, requested_by_employee=employee).count()


def check_queue(adding: int, already: int) -> None:
    if already + adding > QUEUE_LIMIT:
        raise ValidationError({"detail": [f"这条指令要搜 {adding} 次，加上排队的 {already} 次超过 "
                                          f"{QUEUE_LIMIT} 次。少选几个国家或方向，或等搜完再加。"]})


@transaction.atomic
def start(*, employee, **request) -> list[SearchRun]:
    """页面和智能体都从这里开始搜：连排队的一共不超过 ``QUEUE_LIMIT`` 次，超过就整批退回。"""
    already = waiting(employee)
    runs = queue_guided(**request, employee=employee)
    check_queue(len(runs), already)
    return runs


def plan_target(run: SearchRun, config: SearchSettings) -> int:
    """轮到这一次时该找几家：还差的家数 ÷ 还没跑的次数。0 = 已经找够，不用搜。"""
    siblings = list(SearchRun.objects.filter(batch=run.batch, market=run.market))
    found = sum(int((item.counts or {}).get("CREATED") or 0) for item in siblings if item.pk != run.pk)
    left = sum(1 for item in siblings if item.pk == run.pk or item.status in OPEN)
    missing = int(run.brief["request"]["count"]) - found
    return 0 if missing <= 0 else min(math.ceil(missing / left), config.companies_per_search)


# ── 交给 AI 的内容 ──

def terms_for_run(run: SearchRun, llm) -> dict:
    """当地词：词表里有的照用；没有的先用资料包的买家词，再没有才让 AI 翻。"""
    words = search_terms.split_words(f"{run.product}, {run.buyer_type}")
    result = {}
    for language in search_terms.COUNTRY_LANGUAGES.get(run.market, []):
        pack = PACK_TERMS.get(language, {})
        known = search_terms.lookup(language, words)
        packed = {}
        for word in words:
            name = search_terms.key(word)
            local = pack.get(PACK_ALIASES.get(name, name))
            if local and not known[word][1]:
                packed[word] = list(local)
        terms = {**search_terms.ensure(language, [word for word in words if word not in packed], llm), **packed}
        if terms:
            result[language] = {word: terms[word] for word in words if word in terms}
    return result


def _direction_words(direction, market: str) -> list[str]:
    lines = []
    for language in search_terms.COUNTRY_LANGUAGES.get(market, []):
        words = [word for name in direction.words for word in PACK_TERMS.get(language, {}).get(name, [])]
        if words:
            lines.append(f"Local words for this direction ({search_terms.LANGUAGES[language][0]}): {', '.join(dict.fromkeys(words))}")
    if direction.suffixes and COMPANY_SUFFIXES.get(market):
        lines.append(f"Company forms in this country: {COMPANY_SUFFIXES[market]}")
    return lines


def prompt_lines(run: SearchRun, count: int) -> list[str]:
    request, direction = run.brief["request"], DIRECTION_BY_CODE[run.direction]
    buyers = f"any of these kinds of buyer ({run.buyer_type})" if run.buyer_type else "B2B buyers"
    brief = ["CUSTOMER BRIEF (from our sales team):", f"- What we want to sell them: {run.product}"]
    if SIZES[request["size"]][1]:
        brief.append(f"- Preferred company size: {SIZES[request['size']][1]}. This is a preference: if you find no figure, still return the company.")
    if request["pains"]:
        brief.append(f"- Situations in which they buy from us: {'; '.join(PAINS[code][1] for code in request['pains'])}. "
                     "Do not drop a company because you see no sign of these.")
    facts = conditions()
    if facts:
        brief.append(f"- Our terms (Chinese): {'；'.join(item['label'] + ' ' + item['text'] for item in facts)}")
    if request["note"]:
        brief.append(f"- Extra wish of the salesperson (Chinese): {request['note']}")
    return [
        f"Find up to {count} companies in country {run.market} that are {buyers} selling {run.product} or closely related outdoor / camping / garden products.",
        *brief, direction.text, *_direction_words(direction, run.market),
        *unfit.prompt_lines(run),
        "found_on_url: the page where you found the company through this search direction.",
        "size_zh: number of employees with the year, only if you saw a figure on a page, and size_url: that page. Otherwise leave both empty; never estimate.",
        "pain_zh: a concrete sign of one of the situations above that you saw on a page (sold-out items, repeated complaints, a new range, looking for suppliers), and pain_url: that page. Otherwise leave both empty.",
        "found_on_zh, size_zh and pain_zh are in Simplified Chinese.",
        "Search in the local language of that country as well as English.",
        *search_terms.prompt_lines(run.search_terms),
    ]


PROOF_FIELDS = {"found": ("found_on_zh", "found_on_url"), "size": ("size_zh", "size_url"), "pain": ("pain_zh", "pain_url")}


def schema(base: dict) -> dict:
    item = base["properties"]["companies"]["items"]
    names = [name for pair in PROOF_FIELDS.values() for name in pair]
    item = {**item, "required": [*item["required"], *names],
            "properties": {**item["properties"], **{name: {"type": "string"} for name in names}}}
    return {**base, "properties": {**base["properties"], "companies": {**base["properties"]["companies"], "items": item}}}


def blocked(rules: list[str], run: SearchRun) -> list[str]:
    """不让 AI 打开的网站：找名录时，名录网站要能看。"""
    return [rule for rule in rules if not (run.direction == "DIRECTORY" and rule in DIRECTORY_SITES)]


# ── 结果 ──

def proof(item: dict, sources: list[str]) -> dict:
    """{found|size|pain: {text, url}}：只留网页真的打开过的。"""
    from . import search

    result = {}
    for name, (text_field, url_field) in PROOF_FIELDS.items():
        text = search.clean_reason(str(item.get(text_field) or ""))[:500]
        url = re.sub(r"[?&]utm_source=openai", "", str(item.get(url_field) or "").strip())[:1000]
        domain = normalize_domain(url)
        if text and re.match(r"https?://", url) and domain and search._seen(domain, sources):
            result[name] = {"text": text, "url": url}
    return result


def store_evidence(company, found: dict, now) -> None:
    """痛点线索存成证据，给写开发信用；规模和出处只在搜索结果里显示。"""
    if "pain" in found:
        Evidence.objects.create(company=company, source_type=EvidenceSource.SEARCH_SNIPPET, url=found["pain"]["url"],
                                excerpt=f"[搜索时看到] {found['pain']['text']}", retrieved_at=now)
