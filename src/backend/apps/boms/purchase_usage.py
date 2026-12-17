"""制造单耗取值规则。无数据库依赖，导入与离线回放共用。"""
import re
from decimal import Decimal, InvalidOperation


USAGE_SECTIONS = {"面料类", "辅料类"}
UNIT_ALIASES = {"m": "米", "pc": "个", "pcs": "个", "kg": "千克", "公斤": "千克", "g": "克"}
KNOWN_UNITS = {"米", "个", "件", "套", "只", "片", "张", "根", "条", "卷", "千克", "克", "块", "双", "对", "箱", "包", "颗", "粒"}


def non_purchase(text):
    text = re.sub(r"(?:非|不|不是|不属|无需)(?:外供|客供|客户供料|客户提供|(?:使用|用|消耗|领用)库存)", "", text)
    return bool(re.search(r"(?:客供|外供|客户供料|客户提供)(?!(?:的)?(?:样品|图纸|样图|色卡|色样|设计稿))|"
                          r"(?:使用|用|消耗|领用)库存|库存供料", text))


def unit_key(value):
    value = str(value or "").strip().casefold()
    return UNIT_ALIASES.get(value, value)


def usage_from_purchase(*, category, supply, unit, purchase_per_unit, purchase_total=None,
                        source_text="", target_unit="", has_loss=False, has_net=False):
    """仅在没有独立生产数量时调用。保留采购字段，不倒推整单分摊。"""
    if category not in USAGE_SECTIONS:
        return None, "请核实物料分区。"
    if supply != "自购" or non_purchase(source_text):
        return None, "非自购或供料方式待核，请单独确认生产单耗。"
    if has_net or has_loss or re.search(r"净(?:用量|耗|单耗|料量)|生产单耗|含损|加耗|损耗|损率|损失率|余量|另加\s*\d", source_text):
        return None, "另有净耗或损耗依据，请单独核实生产单耗。"
    source = unit_key(unit)
    if (source not in KNOWN_UNITS or (category == "面料类" and source != "米")
            or (target_unit and source != unit_key(target_unit))):
        return None, "单位缺失、异常或需换算，请核实生产单位及单耗。"
    try:
        rate = Decimal(str(purchase_per_unit))
        total = None if purchase_total in (None, "") else Decimal(str(purchase_total))
        if not rate.is_finite() or rate <= 0 or (total is not None and (not total.is_finite() or total <= 0)):
            return None, "采购量为零或异常，请核实供料方式和生产单耗。"
    except (ValueError, InvalidOperation):
        return None, "单采购量缺失或非有效数量，请核实生产单耗。"
    return rate, ""
