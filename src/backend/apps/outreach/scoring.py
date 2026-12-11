"""100 分客户评分（M7-T4，D25）：按知识库「客户评分标准」十个维度。

只给有证据的维度打分；证据不足的维度标「证据不足」，不算低分，也不计入「已评满分」。
- 官网能看出的 7 个维度：AI 在核验时按官网摘录打分，必须引用证据编号。
- 战略市场匹配：按国家直接算（美、德、日、俄、巴五大市场）。
- 决策人可触达：有具名联系人和个人邮箱就给满分，否则证据不足。
- 客户信用 / 付款质量：官网看不出，总是「待补充」，由业务员人工了解。
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Dimension:
    key: str
    label: str
    weight: int
    source: str  # ai / system / manual
    guide: str = ""  # 给 AI 的评分要点（英文）


DIMENSIONS = [
    Dimension("product_match", "产品匹配度", 20, "ai",
              "Do they sell folding chairs, camping/beach/director chairs, folding beds or camping cots, folding tables, recliners, "
              "or our supply-chain categories (blow-moulded tables, swings, parasols/gazebos)? Full points when these are a core line."),
    Dimension("purchase_potential", "年采购潜力", 15, "ai",
              "Scale visible on the site: number of countries, stores, SKUs, wholesale/distribution, import activity."),
    Dimension("credit", "客户信用 / 付款质量", 15, "manual"),
    Dimension("repeat", "复购可能", 10, "ai",
              "Do they sell matching products continuously (permanent range, seasonal collections, catalogue), not one-off?"),
    Dimension("expansion", "品类扩张空间", 10, "ai",
              "Do they also sell other categories we could supply later (tables + chairs + beds + shade etc.)?"),
    Dimension("margin", "毛利潜力", 10, "ai",
              "Price positioning from listed products: mid/upper price bands score higher; pure lowest-price discounters lower."),
    Dimension("decision_maker", "决策人可触达", 5, "system"),
    Dimension("supplier_switch", "供应商替换机会", 5, "ai",
              "Signs they source from Asia/China, use private label or OEM, or are looking for (additional) suppliers."),
    Dimension("strategic_market", "战略市场匹配", 5, "system"),
    Dimension("product_dev", "产品开发价值", 5, "ai",
              "New product launches, own brand, ODM/private label, design-led collections."),
]
BY_KEY = {item.key: item for item in DIMENSIONS}
AI_KEYS = [item.key for item in DIMENSIONS if item.source == "ai"]
STRATEGIC_MARKETS = {"US", "DE", "JP", "RU", "BR"}
BANDS = [(80, "A1/A2 重点开发"), (65, "B+ 有计划开发"), (50, "B/C 低成本培育"), (0, "低优先级")]

AI_PROMPT = "\n".join(f"- {item.key} (0-{item.weight}): {item.guide}" for item in DIMENSIONS if item.source == "ai")

SCORES_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": AI_KEYS,
    "properties": {key: {
        "type": "object", "additionalProperties": False, "required": ["points", "evidence_ids", "reason_zh"],
        "properties": {"points": {"type": "integer"}, "evidence_ids": {"type": "array", "items": {"type": "string"}},
                       "reason_zh": {"type": "string"}},
    } for key in AI_KEYS},
}


def band(score: int, assessed_max: int) -> str:
    """分数对应的等级（按知识库）：只在已评满分达到 70 时给，评得太少不下结论。"""
    if assessed_max < 70:
        return ""
    scaled = score * 100 / assessed_max
    return next(label for threshold, label in BANDS if scaled >= threshold)


def _decision_maker(company) -> tuple[int | None, str]:
    from .emailcheck import GENERIC_LOCAL_PARTS

    for contact in company.contacts.filter(archived_at__isnull=True):
        local = contact.email_normalized.split("@", 1)[0].split("+", 1)[0]
        if contact.full_name.strip() and contact.email_normalized and local not in GENERIC_LOCAL_PARTS:
            return 5, f"有具名联系人：{contact.full_name}{('（' + contact.title + '）') if contact.title else ''}"
    return None, "还没有具名联系人和个人邮箱"


def compute(company, ai_scores: dict | None, valid_refs: set[str]) -> dict:
    """合并 AI 维度和系统维度，返回 {total, assessed_max, band, dims:[…]}。ai_scores 为空（AI 失败）时只有系统维度。"""
    dims = []
    for item in DIMENSIONS:
        points, reason, refs = None, "", []
        if item.source == "ai" and ai_scores:
            raw = ai_scores.get(item.key) or {}
            refs = [ref for ref in raw.get("evidence_ids", []) if ref in valid_refs]
            reason = str(raw.get("reason_zh", ""))[:300]
            if refs and isinstance(raw.get("points"), int):
                points = max(0, min(item.weight, raw["points"]))
            else:
                reason = reason or "官网没有相关证据"
        elif item.key == "strategic_market":
            country = (company.country_code or "").upper()
            if country:
                points = item.weight if country in STRATEGIC_MARKETS else 0
                reason = f"{country}{'，属于' if points else '，不在'}美、德、日、俄、巴五大市场"
            else:
                reason = "不知道国家"
        elif item.key == "decision_maker":
            points, reason = _decision_maker(company)
        elif item.source == "manual":
            reason = "官网看不出，需要业务员了解（付款记录、主体、风险信号）"
        dims.append({"key": item.key, "label": item.label, "weight": item.weight, "points": points,
                     "reason": reason, "evidence_ids": refs})
    scored = [dim for dim in dims if dim["points"] is not None]
    total = sum(dim["points"] for dim in scored)
    assessed_max = sum(dim["weight"] for dim in scored)
    return {"total": total, "assessed_max": assessed_max, "band": band(total, assessed_max), "dims": dims}
