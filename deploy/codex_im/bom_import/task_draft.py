"""Create owner-requested production drafts through the release's normal ERP contract."""
import json
import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from django.db import transaction
from django.utils.datastructures import MultiValueDict
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.permissions import BusinessActionPermission
from apps.core.audit import write_audit_log
from apps.organizations.selectors import active_department_employees, active_role_employees
from apps.production_tasks.api.serializers import ProductionTaskWriteSerializer
from apps.production_tasks.api.views import ProductionTaskViewSet
from apps.production_tasks.models import DeliveryMethod, OrderSource, ProductionTask
from apps.production_tasks.services import create_production_task, reserve_contract_number
from apps.reference_data.models import Currency, ProductionUnit
from erp_draft import _context


LABELS = {"task_number": "生产任务单号", "order_date": "下单日期", "delivery_date": "交货日期", "order_source": "订单来源",
          "salesperson_id": "业务员", "follower_ids": "跟单员", "currency_id": "币种", "includes_tax": "是否含税",
          "tax_rate": "税率", "order_tolerance_percent": "订单数量误差", "is_repeat_order": "是否翻单",
          "preproduction_sample_required": "是否需产前样", "delivery_method": "交货方式", "products": "产品明细",
          "freight_amount": "运费", "other_fee_amount": "其他费用", "customer_product_name": "客户产品名称",
          "customer_specification": "客户规格", "quantity": "数量", "unit_id": "单位", "unit_price": "单价",
          "details": "生产要求", "description": "要求说明", "product_id": "产品", "detail_type": "明细类型",
          "is_selected": "是否选用", "product_catalog_id": "产品目录", "delivery_batches": "交货批次"}
NUMBER_FIELDS = {"unit_price", "quantity", "tax_rate", "order_tolerance_percent", "freight_amount", "other_fee_amount"}
BOOL_ALIASES = {"includes_tax": ("不含税", "含税"), "is_repeat_order": ("新下单", "翻单"),
                "preproduction_sample_required": ("不需要产前样", "需要产前样")}


def can_create(request):
    view = ProductionTaskViewSet()
    view.action = "create"
    request.method = "POST"
    return BusinessActionPermission().has_permission(request, view)


def task_options(actor):
    if not can_create(_context(actor)):
        return {}
    def rows(query, *names):
        return [{key: str(value) for key, value in zip(names, row)}
                for row in query.values_list(*names)]
    return {
        "salespeople": rows(active_department_employees("DEPT_BUSINESS"), "id", "employee_code", "display_name"),
        "followers": rows(active_role_employees("MERCHANDISER"), "id", "employee_code", "display_name"),
        "currencies": rows(Currency.objects.filter(archived_at__isnull=True, status="ACTIVE", code="CNY"),
                           "id", "code", "chinese_name"),
        "units": rows(ProductionUnit.objects.filter(archived_at__isnull=True, status="ACTIVE"),
                      "id", "unit_code", "unit_name"),
    }


def label(path):
    return ".".join(LABELS.get(part, str(int(part) + 1) if part.isdigit() else part) for part in path.split("."))


def leaves(obj, prefix=""):
    if isinstance(obj, (dict, list)):
        pairs = obj.items() if isinstance(obj, dict) else enumerate(obj)
        for key, value in pairs:
            yield from leaves(value, f"{prefix}.{key}" if prefix else str(key))
    elif obj is not None and obj != "":
        yield prefix, obj


def source_value(ref, cells, dialogue, key):
    if not isinstance(ref, dict):
        return None, None
    if set(ref) == {"quote"} and isinstance(ref["quote"], str) and ref["quote"].strip():
        quote = ref["quote"].strip()
        # A reference cannot cut a different number, SKU or negated phrase out of a trusted reply.
        for answer, question in dialogue:
            if quote == answer.strip() or quote in [v.strip() for v in re.split(r"[，,；;。\n]", answer)]:
                if key in NUMBER_FIELDS and LABELS[key] not in quote and not re.search(r"[:：=]", quote):
                    # A bare reply like "0" is only evidence for a single, identified numeric question.
                    mentioned = [name for name in NUMBER_FIELDS if LABELS[name] in question]
                    if mentioned != [key]:
                        continue
                return quote, None
        return None, None
    if set(ref) != {"source", "sheet", "cell"} or not all(isinstance(v, str) for v in ref.values()):
        return None, None
    item = cells.get((ref["source"], ref["sheet"], ref["cell"].upper()))
    if not item:
        return None, None
    cell, epoch = item
    return cell.get("cache") if cell.get("formula") else cell.get("text"), (cell, epoch)


def matches(raw, metadata, value, key, aliases):
    if raw is None:
        return False
    original = str(raw).strip()
    parts = [original]
    if re.search(r"[:：=]", original):
        heading, text = re.split(r"[:：=]", original, maxsplit=1)
        if metadata is None and key in NUMBER_FIELDS and LABELS.get(key, key) not in heading:
            return False
        parts.append(text.strip())
    if key in NUMBER_FIELDS:
        labeled = re.fullmatch(r"(?:第\d+行)?\s*" + re.escape(LABELS[key]) +
                               r"\s*(?:为|是|[:：=])?\s*([+-]?\d+(?:\.\d+)?)\s*(%|元)?", original)
        if labeled:
            parts.append(labeled[1] + (labeled[2] or ""))
        for text in parts:
            try:
                if key in {"unit_price", "freight_amount", "other_fee_amount"}:
                    text = text.removesuffix("元")
                parsed = Decimal(text.removesuffix("%").strip())
                if metadata and key in {"tax_rate", "order_tolerance_percent"}:
                    cell = metadata[0]
                    if str(cell.get("num_format_id")) in {"9", "10"} or "%" in (cell.get("num_format") or ""):
                        parsed *= 100
                if parsed.is_finite() and parsed == Decimal(str(value)):
                    return True
            except InvalidOperation:
                pass
        return False
    if key.endswith("_date"):
        for text in parts:
            stamp = re.fullmatch(r"(\d{4})[./年-](\d{1,2})[./月-](\d{1,2})日?", text)
            if stamp:
                try:
                    if date(*map(int, stamp.groups())).isoformat() == value:
                        return True
                except ValueError:
                    return False
    if key.endswith("_date") and metadata:
        from openpyxl.styles.numbers import BUILTIN_FORMATS, is_date_format
        from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, from_excel
        cell, epoch = metadata
        fmt_id = str(cell.get("num_format_id") or "")
        fmt = cell.get("num_format") or BUILTIN_FORMATS.get(int(fmt_id) if fmt_id.isdigit() else 0, "")
        if (cell.get("type") == 3 or is_date_format(fmt)) and re.fullmatch(r"\d+(\.\d+)?", original):
            parsed = from_excel(float(original), CALENDAR_MAC_1904 if str(epoch).lower() in ("true", "1") else CALENDAR_WINDOWS_1900)
            if isinstance(parsed, date) and parsed.strftime("%Y-%m-%d") == str(value):
                return True
    candidates = [str(value), *aliases]
    if isinstance(value, bool):
        candidates += ["是", "需要", "√"] if value else ["否", "不需要", "×"]
        if metadata and metadata[0].get("type") in ("b", 4):
            candidates.append("1" if value else "0")
        if key in BOOL_ALIASES:
            candidates.append(BOOL_ALIASES[key][value])
    return any(part.casefold() == option.strip().casefold() for part in parts for option in candidates if option)


def unique_names(query, record, fields):
    """Evidence naming a master record must identify that record, even when labels repeat."""
    if record is None:
        return []
    names = []
    for name in fields:
        value = record
        for attr in name.split("__"):
            value = getattr(value, attr, None)
        if value and not query.filter(**{name + "__iexact": value}).exclude(pk=record.pk).exists():
            names.append(str(value))
    return names


def check_evidence(values, refs, job, validated):
    from apps.product_catalog.models import ProductCatalog
    from apps.production_tasks.api.serializers import ProductionTaskProductInputSerializer
    path = Path(os.environ.get("BOM_JOBS", "/jobs")) / UUID(job["id"]).hex / "evidence.json"
    bundle = json.loads(path.read_text(encoding="utf-8"))
    cells = {(source["id"], sheet["name"], cell["ref"]): (cell, source.get("date1904"))
             for source in bundle["sources"] for sheet in source["sheets"] for cell in sheet["cells"]}
    dialogue, question = [], ""
    for message in json.loads(job["history"]):
        if message["source"] in {"上传说明", "本人私聊答复"}:
            dialogue.append((message["text"], question))
        elif message["source"] == "ERP 或 Codex":
            question = message["text"]
    unsupported = []
    for path, value in leaves(values):
        parts = path.split(".")
        key = parts[-1]
        if key in {"client_key", "template_key"}:
            continue
        if len(parts) == 3 and parts[0] == "products" and key in {"currency_id", "exchange_rate"}:
            continue  # The normal serializer verifies CNY / exchange rate 1 on every row.
        aliases = []
        if key in {"order_source", "delivery_method"}:
            choices = OrderSource if key == "order_source" else DeliveryMethod
            aliases = [dict(choices.choices).get(value, "")]
        elif parts[0] == "follower_ids":
            employee = validated["followers"][int(parts[1])]
            aliases = unique_names(active_role_employees("MERCHANDISER"), employee, ("display_name", "employee_code"))
        elif key in {"salesperson_id", "currency_id", "unit_id", "product_id", "product_color_id", "product_category_id"}:
            record = validated["products"][int(parts[1])] if parts[0] == "products" else validated
            obj = record.get(key.removesuffix("_id"))
            attrs = {"salesperson_id": ("employee_code", "display_name"), "currency_id": ("code", "chinese_name"),
                     "unit_id": ("unit_code", "unit_name"), "product_id": ("product_number", "product_code", "product_name"),
                     "product_color_id": ("color_code", "color_name"), "product_category_id": ("category_name",)}
            if key == "salesperson_id":
                aliases = unique_names(active_department_employees("DEPT_BUSINESS"), obj, attrs[key])
            elif key in {"product_id", "product_color_id", "product_category_id"}:
                allowed = ProductionTaskProductInputSerializer().fields[key].get_queryset()
                aliases = unique_names(allowed, obj, attrs[key])
            else:
                aliases = [str(getattr(obj, name, "") or "") for name in attrs[key]]
        elif key == "product_catalog_id":
            allowed = ProductCatalog.objects.filter(archived_at__isnull=True, name__archived_at__isnull=True,
                                                    name__category__archived_at__isnull=True)
            product = allowed.select_related("name").filter(pk=value).first()
            aliases = unique_names(allowed, product, ("item_number", "product_code", "name__name"))
        raw, metadata = source_value(refs.get(path), cells, dialogue, key)
        if not matches(raw, metadata, value, key, aliases):
            unsupported.append(label(path))
    if unsupported:
        raise ValidationError("请补充或核对以下内容的原表位置或私聊原值：" + "、".join(unsupported) + "。")


def known_fields(spec, values):
    if isinstance(spec, serializers.ListSerializer) and isinstance(values, list):
        for row in values:
            known_fields(spec.child, row)
    elif isinstance(spec, serializers.Serializer) and isinstance(values, dict):
        for key, value in values.items():
            field = spec.fields.get(key)
            if field is None or field.read_only:
                raise ValidationError(f"当前 ERP 建单接口不接收字段 {key}，请核对原表。")
            known_fields(field, value)


def errors_text(detail, prefix=""):
    if isinstance(detail, dict):
        return "；".join(errors_text(v, f"{prefix}.{k}" if prefix else str(k)) for k, v in detail.items())
    if isinstance(detail, list):
        return "；".join(errors_text(v, f"{prefix}.{i}" if isinstance(v, dict) else prefix) for i, v in enumerate(detail) if v)
    return (label(prefix) + "：" if prefix else "") + str(detail)


@transaction.atomic
def save(actor, payload, job):
    request = _context(actor, writing=True)
    if not can_create(request):
        raise PermissionDenied("当前 ERP 账号没有新建生产任务单权限。")
    job_id = UUID(job["id"]).hex
    key = uuid5(NAMESPACE_URL, "haiqu:wecom:production-task:" + str(actor.employee_id) + ":" + job_id)
    saved = ProductionTask.objects.filter(source_request_key=key, created_by_employee=request.employee).first()
    if saved:
        if saved.archived_at:
            raise ValidationError("这次导入已经建过单，该单已归档，请在 ERP 核对。")
        return saved
    if not isinstance(payload, dict) or set(payload) != {"values", "evidence"} or not all(isinstance(x, dict) for x in payload.values()):
        raise ValidationError("请核对本次任务单的字段和对应来源。")
    values, refs = payload["values"], payload["evidence"]
    if set(values) & {"contract_number", "contract_number_token", "bom_sync_mode", "bom_sync_token"}:
        raise ValidationError("手动任务合同编号由 ERP 生成，请移除模型提供的合同编号。")
    # The release's optional freight/other fields default to zero and cannot store an unknown amount.
    missing = [LABELS[k] for k in ("freight_amount", "other_fee_amount", "includes_tax")
               if values.get(k) in (None, "")]
    products = values.get("products")
    if not isinstance(products, list) or not products or not all(isinstance(p, dict) for p in products):
        raise ValidationError("请提供任务单的产品明细和对应数量。")
    missing += [f"产品第 {i} 行单价" for i, p in enumerate(products, 1) if p.get("unit_price") in (None, "")]
    if missing:
        raise ValidationError("请提供" + "、".join(missing) + "。若确为零请注明，资料已保留。")
    if not values.get("order_date"):
        raise ValidationError("请补充原表下单日期。")
    order_date = serializers.DateField().run_validation(values["order_date"])
    number, token = reserve_contract_number(order_date=order_date, actor_employee=request.employee)
    serial = ProductionTaskWriteSerializer(data={**values, "contract_number": number, "contract_number_token": token},
                                          context={"request": request, "require_contract_number_token": True,
                                                   "accessible_customer_ids": set()})
    known_fields(serial, values)
    serial.is_valid(raise_exception=True)
    check_evidence(values, refs, job, serial.validated_data)
    task = create_production_task(validated_data=serial.validated_data, files=MultiValueDict(),
                                  actor_employee=request.employee, request=request)
    task.source_request_key = key
    task.save(update_fields=["source_request_key"])
    write_audit_log(object_type="PRODUCTION_TASK", object_id=task.pk, action="WECOM_IMPORT_DRAFT",
                    actor_employee=request.employee, request=request, context_type="PRODUCTION_TASK",
                    context_id=task.pk, after_data={"job": job_id,
                        "source_fields": {path: refs[path] for path, _ in leaves(values) if path in refs}})
    return task


def store_task(actor, payload, job):
    try:
        task = save(actor, payload, job)
    except ValidationError as exc:
        return "waiting", errors_text(exc.detail)
    return "done", f"生产任务单 {task.task_number} 已保存，可在 ERP 核对：\nhttps://erp.cnhitree.com/production-tasks/{task.pk}"
