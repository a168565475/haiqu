"""激活沉睡老客户（M10-T5）：业务助手里的一个场景，点选组成一段指令，出两条消息和一张海报，业务员自己复制去发。

和新客户的写法不同：接着上次的合作说，不自我介绍。两个提醒由程序算，不靠 AI：最近 12 个月还下过单的不算沉睡；
这次价格低于上次成交价，会变成他下次砍价的底价。
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .. import posters, product_cards, super_letters
from ..generation.checks import banned_reasons

SCENARIO = "reactivate"
REASONS = {"PRICE": "嫌价格高", "MOQ": "起订量太高", "LEAD_TIME": "交期太长", "QUALITY": "质量问题", "SWITCHED": "换了供应商", "UNKNOWN": "不清楚"}
CHANNELS = {"EMAIL": "邮件", "WHATSAPP": "WhatsApp"}
SLEEPING_MONTHS = 12
TEXT_LIMITS = {"customer": 150, "last_product": 150, "change": 300, "note": 300}

OUTPUT = """【激活沉睡客户的写法】
- 他和我们做过生意，认识我们。不自我介绍，不写「冒昧打扰」「This time we are introducing」「Welcome to order」，不提我们来自中国。
- draft（第 1 条，纯文字，3～5 句）：先提上次买的产品和时间；接着一句说中他停下来的原因，或者此后的变化（只能用业务员写的和知识库里的）；再说这次推的产品和对应的特点；最后问一个容易回答的问题。
- second_draft（第 2 条，隔几天没回复再发，配海报）：一句接上第 1 条，一句说海报上是什么，一句提问。不超过 45 个词。
- 邮件的话两条各在第一行写「Subject: …」；WhatsApp 不写标题，更短、更口语。
- 停下来的原因是「不清楚」时，不要猜，直接问他当时为什么停。原因是质量问题时，先认下来，再说现在怎么做，不要保证。
- 价格、折扣、赠品、交货天数、认证、承重数字一律不写；业务员填的成交价只供你判断，不能出现在草稿里。起订量可以写知识库里的数。
- 换个客户名字也能发的句子要重写。对外的话里不出现型号（XY-118 之类）。
- poster（海报上的英文字）：kicker 最多 40 个字符，写给谁的系列；headline 正好两行，每行最多 19 个字符，用问句说出那个问题；sub 最多 80 个字符，写产品和对应的一个特点。大字、交期、认证、公司名由程序加，不要写。
- explanation：两条消息的中文意思。conclusion：先说这个客户值不值得现在激活、为什么这样切入。"""
TEXT = {"type": "string"}
EXTRA = {"second_draft": TEXT, "poster": {"type": "object", "additionalProperties": False, "required": ["kicker", "headline", "sub"],
                                          "properties": {"kicker": TEXT, "headline": {"type": "array", "items": TEXT}, "sub": TEXT}}}


def schema(base: dict) -> dict:
    return {**base, "required": [*base["required"], *EXTRA], "properties": {**base["properties"], **EXTRA}}


def options() -> dict:
    """页面上能选的内容。"""
    rows = lambda values: [{"value": code, "label": label} for code, label in values.items()]  # noqa: E731
    return {"products": [{"value": card.code, "label": card.label, "has_photo": bool(card.photos)} for card in product_cards.load().values()],
            "reasons": rows(REASONS), "channels": rows(CHANNELS), "hooks": rows(super_letters.HOOKS)}


def _price(value) -> Decimal | None:
    try:
        price = Decimal(str(value).strip()) if str(value or "").strip() else None
    except InvalidOperation:
        return None
    return price if price is not None and 0 < price < 100000 else None


def clean(raw: dict, company=None) -> dict:
    """核对业务员填的内容。"""
    raw, errors = raw if isinstance(raw, dict) else {}, {}
    details = {name: " ".join(str(raw.get(name) or "").split())[:limit] for name, limit in TEXT_LIMITS.items()}
    details |= {name: str(raw.get(name) or "") for name in ("last_month", "product", "reason", "channel", "hook")}
    if not details["last_product"]:
        errors["last_product"] = ["写上次买的产品。"]
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", details["last_month"]):
        errors["last_month"] = ["选上次成交的月份。"]
    if details["product"] not in product_cards.load():
        errors["product"] = ["选这次推的产品。"]
    for name, known in (("reason", REASONS), ("channel", CHANNELS), ("hook", super_letters.HOOKS)):
        if details[name] not in known:
            errors[name] = ["没有这个选项。"]
    for name in ("last_price", "now_price"):
        price = _price(raw.get(name))
        if price is None and str(raw.get(name) or "").strip():
            errors[name] = ["写数字。"]
        details[name] = str(price) if price is not None else ""
    if company is not None and super_letters.is_active_customer(company):
        errors["detail"] = ["这家在「在合作客户」名单里，不是沉睡客户，不要发促销。"]
    if errors:
        raise ValidationError(errors)
    return details


def warnings(details: dict, today: date | None = None) -> list[str]:
    today = today or timezone.localdate()
    year, month = map(int, details["last_month"].split("-"))
    months, found = (today.year - year) * 12 + today.month - month, []
    if months < SLEEPING_MONTHS:
        found.append(f"他 {max(months, 0)} 个月前还下过单，不算沉睡客户。先确认是不是还在合作，在合作的不要发促销。")
    last, now = _price(details["last_price"]), _price(details["now_price"])
    if last and now and now < last:
        found.append(f"这次的价格（{now}）比上次成交价（{last}）低，会变成他下次砍价的底价。价格不动，改送东西更稳。")
    return found


def instruction(details: dict, company=None) -> str:
    cards = product_cards.load()
    card = cards.get(details["product"])
    price = f"，成交价 {details['last_price']}" if details["last_price"] else ""
    text = (f"激活 {company.name if company else details['customer'] or '一个老客户'}。上次买 {details['last_product']}，时间 {details['last_month']}{price}。"
            f"停下来的原因：{REASONS[details['reason']]}。")
    if details["change"]:
        text += f"现在的变化：{details['change']}。"
    text += f"这次推{card.label if card else details['product']}，拿{super_letters.HOOKS[details['hook']]}吸引他，发{CHANNELS[details['channel']]}。"
    return text + (f"补充：{details['note']}" if details["note"] else "")


def material(details: dict) -> str:
    """给 AI 的产品资料和写法。"""
    card = product_cards.load().get(details["product"])
    if card is None:
        return OUTPUT
    facts = posters.our_facts(card.name_zh)
    return (f"【这次推的产品】\n{card.name_en}（{card.name_zh}）\n{card.source_note}\n" + "\n".join(card.features)
            + f"\n吸引点：{super_letters._hook(details['hook'], facts)[0]}\n\n{OUTPUT}")


def finish(details: dict, data: dict) -> dict:
    """整理 AI 的结果：第 2 条、海报上的字、提醒。海报的字不合格就不出图，并说明。"""
    notes = warnings(details)
    first, second = str(data.get("draft") or ""), str(data.get("second_draft") or "").strip()[:4000]
    if reasons := banned_reasons(f"{first}\n{second}"):
        notes.append(f"草稿里{'、'.join(reasons)}，发之前改掉。")
    words, card = data.get("poster") or {}, product_cards.load().get(details["product"])
    if card and card.outsourced and super_letters.OWN_MAKE.search(f"{first}\n{second}\n{words.get('sub', '')}"):
        notes.append("这款是外采的，草稿里写成了我们自己生产，发之前改掉。")
    result = {"second_draft": second, "poster": None}
    if card and card.photos and words:
        issues = posters.problems(words)
        if issues:
            notes.append("海报没出图：" + " ".join(issues))
        else:
            texts = super_letters._poster_texts(words, details["hook"], posters.our_facts(card.name_zh))
            result["poster"] = {"photo": card.photos[0].id, "product": card.code, "texts": texts}
    return {**result, "warnings": notes}


def poster_image(result: dict, tall: bool = False) -> bytes | None:
    poster = result.get("poster") or {}
    card = product_cards.load().get(poster.get("product", ""))
    path = next((photo.path for photo in card.photos if photo.id == poster["photo"]), "") if card else ""
    return posters.render(poster["texts"], path, tall=tall) if path else None
