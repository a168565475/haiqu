"""审批单上的格子：从钉钉读来的样子、每个格子填 ERP 的什么、填出来的值。"""
import json

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import BuyerCompany, PaymentKind
from .order_text import delivery_sentence
from .payment_terms import payment_label
from .pricing import order_totals
from .shared_files import shared_url

TEXT, NUMBER, DATE = {"TextField", "TextareaField"}, {"NumberField", "MoneyField"}, {"DDDateField"}
SELECT, MULTI, TABLE = {"DDSelectField"}, {"DDMultiSelectField"}, {"TableField"}
PERSON, DEPARTMENT, PHOTO = {"InnerContactField"}, {"DepartmentField"}, {"DDPhotoField"}
FILLABLE = TEXT | NUMBER | DATE | SELECT | MULTI | PERSON | DEPARTMENT | PHOTO
NOT_FIELDS = {"TextNote"}
SUITE = "DDBizSuite"  # 付款、请假这些成套的格子，钉钉不让从外面发
FIXED, BY_KIND, BY_BUYER, ME, MY_DEPARTMENT, SIGNED = "fixed", "by_kind", "by_buyer", "me", "my_department", "signed_contract"
# 键: (页面上的叫法, 是什么)
SOURCES = {
    "order_no": ("订单编号", "text"), "kind": ("款项（定金或尾款）", "text"), "amount": ("这次申请的金额", "number"),
    "total": ("采购总额", "number"), "paid": ("已经付了多少", "number"), "owing": ("申请前还欠多少", "number"),
    "supplier": ("供应商全称", "text"), "account": ("收款账户（户名、开户行、账号写在一起）", "text"),
    "holder": ("收款户名", "text"), "bank": ("开户行", "text"), "number": ("收款账号", "text"),
    "buyer": ("购货单位", "text"), "product": ("品名", "text"), "quantity": ("数量", "number"),
    "terms": ("付款方式", "text"), "delivery": ("交期", "text"), "signed_on": ("签约日期", "date"), "today": ("申请日期", "date"),
    "applicant": ("申请人", "text"), "note": ("申请时写的说明", "text"), "warnings": ("提醒（比如还没登记出货）", "text"),
    "link": ("ERP 里这张订单的网址", "text"),
}


def _options(props):
    """选项可能是文字，也可能是写成文字的 {"key","value"}。"""
    found = []
    for row in props.get("options") or props.get("objOptions") or []:
        if isinstance(row, str):
            try:
                parsed = json.loads(row)
            except ValueError:
                parsed = row
            row = parsed if isinstance(parsed, dict) else str(row)
        value = str(row.get("value") or "") if isinstance(row, dict) else row
        if value:
            found.append(value)
    return found


def _field(item):
    component, props = str(item.get("componentName") or ""), item.get("props") or {}
    if component == SUITE:
        inside = [str((child.get("props") or {}).get("label") or "") for child in item.get("children") or [] if (child.get("props") or {}).get("required")]
        return {"key": str(props.get("id") or SUITE), "name": "、".join(filter(None, inside)) or "成套的格子", "component": component, "required": True,
                "options": [], "format": "", "fillable": False}
    if component in NOT_FIELDS or not props.get("id"):
        return None
    row = {"key": str(props["id"]), "name": str(props.get("label") or ""), "component": component, "required": bool(props.get("required")),
           "options": _options(props), "format": str(props.get("format") or ""), "fillable": component in FILLABLE | TABLE}
    if component in TABLE:
        row["children"] = [child for child in map(_field, item.get("children") or []) if child]
    return row


def read_fields(items):
    return [row for row in map(_field, items) if row]


def allowed_sources(component):
    """这种格子能填什么。"""
    if component in TEXT:
        return [*SOURCES, FIXED]
    if component in NUMBER:
        return [*(key for key, (_label, kind) in SOURCES.items() if kind == "number"), FIXED]
    if component in DATE:
        return [key for key, (_label, kind) in SOURCES.items() if kind == "date"]
    if component in SELECT | MULTI:
        return [FIXED, BY_KIND, BY_BUYER]
    if component in PHOTO:
        return [SIGNED]
    return [ME] if component in PERSON else [MY_DEPARTMENT] if component in DEPARTMENT else []


def _pairs(fields):
    """（格子在对照表里的键，格子，外面那张表格）"""
    for field in fields:
        if field["component"] in TABLE:
            for child in field["children"]:
                yield f"{field['key']}/{child['key']}", child, field
        else:
            yield field["key"], field, None


def _choices_wanted(source):
    return {kind.value: kind.label for kind in (PaymentKind.DEPOSIT, PaymentKind.BALANCE)} if source == BY_KIND else {
        str(row.pk): row.short_name or row.full_name for row in BuyerCompany.objects.filter(is_disabled=False)}


def clean_mapping(fields, mapping):
    """只留还在的格子；填法和格子对不上的不收。"""
    result = {}
    for key, field, _table in _pairs(fields):
        rule = mapping.get(key)
        if not isinstance(rule, dict) or not rule.get("source"):
            continue
        source, text, choices = rule["source"], str(rule.get("text") or "").strip()[:500], rule.get("choices") or {}
        if source not in allowed_sources(field["component"]):
            raise ValidationError(f"“{field['name']}”不能这样填，请重新选。")
        clean = {"source": source}
        if source == FIXED:
            if text and field["options"] and text not in field["options"]:
                raise ValidationError(f"“{field['name']}”里没有“{text}”这个选项。")
            if text and field["component"] in NUMBER and not text.replace(".", "", 1).isdigit():
                raise ValidationError(f"“{field['name']}”要填数字。")
            clean["text"] = text
        elif source in (BY_KIND, BY_BUYER):
            clean["choices"] = {str(name): str(option) for name, option in choices.items() if option in field["options"]}
        result[key] = clean
    return result


def _incomplete(field, rule):
    if rule["source"] == FIXED:
        return not rule["text"]
    if rule["source"] in (BY_KIND, BY_BUYER):
        missing = [label for key, label in _choices_wanted(rule["source"]).items() if not rule["choices"].get(key)]
        return bool(missing)
    return False


def problems(fields, mapping):
    """还差什么才能打开。"""
    if not fields:
        return ["还没读取审批单。"]
    found = []
    for field in fields:
        if field["component"] == SUITE:
            found.append(f"“{field['name']}”在钉钉成套的格子里，这种审批单 ERP 发不了，请管理员另建一张用普通格子的。")
        elif field["component"] in TABLE:
            children = {f"{field['key']}/{child['key']}": child for child in field["children"]}
            used = field["required"] or any(key in mapping for key in children)
            for key, child in children.items():
                if used and child["required"] and not child["fillable"]:
                    found.append(f"“{field['name']}”里的“{child['name']}”必填，但 ERP 填不了这种格子，请管理员改成不必填。")
                elif used and child["required"] and key not in mapping:
                    found.append(f"“{field['name']}”里的“{child['name']}”必填，还没选填什么。")
        elif field["required"] and not field["fillable"]:
            found.append(f"“{field['name']}”必填，但 ERP 填不了这种格子，请管理员改成不必填。")
        elif field["required"] and field["key"] not in mapping:
            found.append(f"“{field['name']}”必填，还没选填什么。")
    found += [f"“{field['name']}”还没填完。" for key, field, _table in _pairs(fields) if key in mapping and _incomplete(field, mapping[key])]
    return found


def erp_values(order, payment, book, employee):
    from .review import signed_files
    origin = erp_origin()
    payee = payment.payee
    totals = order_totals(order)
    return {
        "order_no": order.order_no, "kind": payment.get_kind_display(), "amount": payment.amount, "total": totals["amount"], "paid": book.paid,
        "owing": book.owing, "supplier": payee.get("name", ""), "holder": payee.get("holder", ""), "bank": payee.get("bank", ""),
        "number": payee.get("number", ""), "account": "，".join(filter(None, (payee.get("holder"), payee.get("bank"), payee.get("number")))),
        "buyer": order.buyer.full_name if order.buyer else "", "product": "、".join(row.name for row in order.products.all() if row.name),
        "quantity": totals["quantity"], "terms": payment_label(order.payment_term, deposit=order.deposit_amount, total=totals["amount"]) or order.payment_text,
        "delivery": delivery_sentence(order, list(order.batches.all())), "signed_on": order.signed_on, "today": timezone.localdate(),
        "applicant": employee.display_name, "note": payment.note, "warnings": "；".join(payment.warnings),
        "link": f"{origin}/business-purchasing/orders/{order.pk}", SIGNED: [shared_url(row, origin) for row in signed_files(order)],
    }


def _value(field, rule, erp, order, payment):
    source, component = rule["source"], field["component"]
    if source in (ME, MY_DEPARTMENT):
        return {ME: "{{me}}", MY_DEPARTMENT: "{{department}}"}[source]
    if source == FIXED:
        value = rule["text"]
    elif source == BY_KIND:
        value = rule["choices"].get(payment.kind, "")
    elif source == BY_BUYER:
        value = rule["choices"].get(str(order.buyer_id), "")
    else:
        value = erp[source]
    if value in (None, "", []):
        return ""
    if component in PHOTO:
        return json.dumps(value)
    if component in MULTI:
        return json.dumps([value], ensure_ascii=False)
    if component in DATE:
        return f"{value:%Y-%m-%d} 09:00" if "HH" in field["format"] else f"{value:%Y-%m-%d}"
    return str(value)


def fill(fields, mapping, erp, order, payment):
    """照对照表填一张。必填的在订单上是空的，申请时就告诉他缺什么。"""
    values, empty, tables = [], [], {}
    for key, field, table in _pairs(fields):
        rule = mapping.get(key)
        value = _value(field, rule, erp, order, payment) if rule else ""
        if rule and not value and field["required"]:
            empty.append(field["name"])
        if not value:
            continue
        if table is None:
            values.append({"name": field["name"], "value": value})
        else:
            if table["key"] not in tables:
                tables[table["key"]] = []
                values.append({"name": table["name"], "value": tables[table["key"]]})
            tables[table["key"]].append({"name": field["name"], "value": value})
    if empty:
        raise ValidationError(f"钉钉审批单上“{'”“'.join(empty)}”必填，这张订单上还是空的，请先补上。")
    return values


def rendered(values, user, department):
    """变成钉钉要的样子；发的时候才知道申请人在钉钉里是谁。表格只填一行。"""
    people = {"{{me}}": json.dumps([user]), "{{department}}": department}
    result = []
    for row in values:
        value = row["value"]
        if isinstance(value, list):
            value = json.dumps([[{**cell, "value": people.get(cell["value"], cell["value"])} for cell in value]], ensure_ascii=False)
        result.append({"name": row["name"], "value": people.get(value, value)})
    return result


def erp_origin():
    from apps.wecom.models import WeComConfig
    return (WeComConfig.objects.first() or WeComConfig()).erp_origin.rstrip("/")
