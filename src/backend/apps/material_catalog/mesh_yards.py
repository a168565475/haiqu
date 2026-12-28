"""网布跟供应商按码买、按码收，BOM、库存、领料按米。只在两处换算：BOM 需求变成采购需求，收货记进库存。

一行单据按哪种单位算，只看它自己存的单位，不看品名：老单据、打样采购存的是米，就还是米。
"""
from decimal import Decimal, ROUND_HALF_UP

METER, YARD = "米", "码"
METERS_PER_YARD = Decimal("0.9144")
PLACES = Decimal("0.0001")


def is_mesh(selected):
    """整卷买的网布原料。裁好的网片按片、按套，不算。"""
    return (isinstance(selected, dict) and selected.get("template_key") == "AUXILIARY_GENERAL"
            and selected.get("processing_state") == "RAW" and selected.get("unit_name") == METER
            and str(selected.get("name") or "").strip().endswith(("网", "网布")))


def yards(meters):
    return (Decimal(meters) / METERS_PER_YARD).quantize(PLACES, rounding=ROUND_HALF_UP)


def meters(quantity):
    return (Decimal(quantity) * METERS_PER_YARD).quantize(PLACES, rounding=ROUND_HALF_UP)


def purchase_need(selected, quantity, unit):
    """BOM 用量换成采购用量。"""
    if unit != METER or not is_mesh(selected):
        return quantity, unit
    return (None if quantity is None else yards(quantity)), YARD


def purchase_units(selected):
    """采购和收货单据上可以出现的单位。"""
    return {METER, YARD} if is_mesh(selected) else {selected["unit_name"]}


def stock_quantity(quantity, unit):
    """收货、退供应商的数量记进库存时用。"""
    return meters(quantity) if unit == YARD else quantity


def stock_unit(unit):
    return METER if unit == YARD else unit
