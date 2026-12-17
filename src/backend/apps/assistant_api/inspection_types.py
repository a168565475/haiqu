"""各业务来源仅返回当前员工可见的生产证据。缺失一条观测不代表问题已解决。"""
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Observation:
    rule: str
    key: str
    title: str
    severity: str
    evidence: dict
    task_number: str = ''
    href: str = ''
    active: bool = True


def quantity_progress(rule, evidence):
    """返回可核实的累计量、目标上限和单位。不同单位不合并，发料量不作回货上限。"""
    if rule == 'OUTSIDE_RETURN':
        totals = evidence.get('quantities_by_unit', [])
        if len(totals) != 1:
            return None
        row = totals[0]
        actual, limit, unit = row['received_quantity'], row['bom_quantity'], row['unit']
    elif rule == 'DELIVERY_GAP':
        actual, limit, unit = evidence.get('received'), evidence.get('required_to_date'), evidence.get('unit')
    elif rule == 'PURCHASE_OVERDUE':
        actual, limit, unit = evidence['received_quantity'], evidence['ordered_quantity'], evidence['unit']
    elif rule == 'MATERIAL_UNISSUED':
        actual, limit, unit = evidence['issued_quantity'], evidence['required_quantity'], evidence['unit']
    else:
        return None
    if not unit or actual is None or limit is None:
        return None
    return Decimal(str(actual)), Decimal(str(limit)), unit


def commitment(rule, evidence, target, unit):
    quantities = quantity_progress(rule, evidence)
    result = {'target': str(target), 'unit': unit, 'actual': None, 'missing': None, 'met': None}
    if quantities and quantities[2] == unit:
        actual = quantities[0]
        result.update(actual=str(actual), missing=format(max(Decimal(target) - actual, 0), 'f'),
                      met=actual >= Decimal(target))
    return result
