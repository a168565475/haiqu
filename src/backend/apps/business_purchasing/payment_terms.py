"""六种付款方式：定金怎么算，合同第五条怎么写。"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .models import PaymentTerm

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Term:
    deposit_percent: int
    timing: str


TERMS = {
    PaymentTerm.FULL_MONTHLY: Term(0, "MONTHLY"),
    PaymentTerm.FULL_ON_DELIVERY: Term(0, "ON_DELIVERY"),
    PaymentTerm.D20_ON_DELIVERY: Term(20, "ON_DELIVERY"),
    PaymentTerm.D20_MONTHLY: Term(20, "MONTHLY"),
    PaymentTerm.D30_ON_DELIVERY: Term(30, "ON_DELIVERY"),
    PaymentTerm.D30_MONTHLY: Term(30, "MONTHLY"),
}


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def default_deposit(term, total):
    rule = TERMS.get(term)
    if rule is None or not rule.deposit_percent:
        return None
    return money(Decimal(total) * rule.deposit_percent / 100)


def payment_label(term, *, deposit, total):
    """列表和详情上的短写法。定金不是 20%、30% 的写实际比例，除不尽的写金额。"""
    if not term:
        return ""
    rule, paid = TERMS.get(term), money(deposit or 0)
    if rule is None or paid == (default_deposit(term, total) or 0):
        return PaymentTerm(term).label
    ending = "月结" if rule.timing == "MONTHLY" else "现结"
    if not paid:
        return f"全款{ending}"
    percent = int((paid * 100 / total).quantize(Decimal(1), rounding=ROUND_HALF_UP)) if total else 0
    if 0 < percent < 100 and money(Decimal(total) * percent / 100) == paid:
        return f"{percent}% 定金 + {100 - percent}% 尾款{ending}"
    return f"定金 {paid:,.2f} + 尾款{ending}"


def payment_clause(term, *, taxed, content, deposit, total, custom=""):
    """content 是条款模板里的内容。定金改过的不印比例，印金额，免得和付款申请对不上。"""
    if term == PaymentTerm.OTHER or term not in TERMS:
        return custom.strip()
    kind = "taxed" if taxed else "untaxed"
    expected = default_deposit(term, total)
    if (deposit or Decimal(0)) == (expected or Decimal(0)):
        return content["payment_sentences"][term][kind]
    paid = money(deposit or 0)
    sentence = content["overridden_sentences"][TERMS[term].timing][kind]
    return sentence.replace("{定金}", f"{paid:,.2f}").replace("{余款}", f"{money(total) - paid:,.2f}")
