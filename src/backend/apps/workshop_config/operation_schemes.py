"""工价方案：同一工艺下同名的一组工序，整张读、整张存。"""
import hashlib

from django.db import transaction
from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import ValidationError

from apps.access_control.resource_scopes import require_workshop
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from .constants import METAL_WORKSHOP_NAME
from .models import Craft, Operation, RecordStatus
from .services import _save_new_config, _snapshot

PRICE_FIELDS = ("unit_price", "times_per_product")
CHANGED = "这个方案刚被别人改过，请刷新后再保存。"


def scheme_rows(craft_id, name):
    return Operation.objects.filter(craft_id=craft_id, product_name=name, status=RecordStatus.ACTIVE)


def scheme_version(rows):
    """没有工序时是空的，新建方案就用它防止覆盖同名方案。"""
    if not rows:
        return ""
    text = "|".join(f"{row.pk}:{row.updated_at.isoformat()}:{row.line_order}" for row in sorted(rows, key=lambda row: str(row.pk)))
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def scheme_payload(craft_id, name):
    rows = list(scheme_rows(craft_id, name))
    return {"craft": str(craft_id), "name": name, "version": scheme_version(rows), "rows": [{
        "id": str(row.pk), "name": row.name, "times_per_product": row.times_per_product,
        "unit_price": f"{row.unit_price:.4f}" if row.unit_price is not None else None,
    } for row in rows]}


def _locked_craft(craft, request, permissions):
    craft = Craft.objects.select_for_update(of=("self",)).select_related("workshop").get(pk=craft.pk)
    for permission in permissions:
        require_workshop(request, permission, craft.workshop_id)
    if craft.status != RecordStatus.ACTIVE:
        raise Conflict("该工艺已停用，请刷新后重试。")
    return craft


def _update(row, values, actor, request):
    if all(getattr(row, field) == value for field, value in values.items()):
        return
    before = _snapshot(row)
    for field, value in values.items():
        setattr(row, field, value)
    row.updated_by_employee = actor
    row.full_clean(validate_unique=False, validate_constraints=False)
    row.save()
    write_audit_log(object_type="WORKSHOP_OPERATION", object_id=row.pk, action="UPDATED", actor_employee=actor,
                    before_data=before, after_data=_snapshot(row), request=request)


def _remove(row, actor, request):
    """工价用过的工序删不掉，改为停用，以前的工价和报工不受影响。"""
    before, pk = _snapshot(row), row.pk
    try:
        with transaction.atomic():
            row.delete()
    except ProtectedError:
        row.pk = pk
        _update(row, {"status": RecordStatus.INACTIVE}, actor, request)
        return
    write_audit_log(object_type="WORKSHOP_OPERATION", object_id=pk, action="DELETED", actor_employee=actor,
                    before_data=before, request=request)


@transaction.atomic
def save_scheme(*, craft, name, version, rows, actor_employee, request):
    craft = _locked_craft(craft, request, ("workshop_config.add_operation", "workshop_config.change_operation"))
    metal = craft.workshop.name == METAL_WORKSHOP_NAME
    if metal and name:
        raise ValidationError({"name": "管材工序不分方案，不用填方案名称。"})
    if not metal and not name:
        raise ValidationError({"name": "请填写方案名称。"})
    current = {row.pk: row for row in scheme_rows(craft.pk, name).select_for_update()}
    if version != scheme_version(list(current.values())):
        raise Conflict(CHANGED if version else "已有同名方案，请换一个名称，或打开原方案修改。")
    if any(item.get("id") and item["id"] not in current for item in rows):
        raise Conflict(CHANGED)
    kept = {item["id"] for item in rows if item.get("id")}
    for pk, row in current.items():
        if pk not in kept:
            _remove(row, actor_employee, request)
    retired = {row.name: row for row in Operation.objects.select_for_update().filter(
        craft=craft, product_name=name, status=RecordStatus.INACTIVE)}
    names = {item["id"]: item["name"] for item in rows if item.get("id")}
    renamed = {pk: value for pk, value in names.items() if current[pk].name != value}
    if blocked := [value for value in renamed.values() if value in retired]:
        raise ValidationError({"rows": f"“{blocked[0]}”以前用过，请删掉这一行，另加一行填这个名字。"})
    # 几道工序互换名字时，先让出原名，避免中途撞上唯一约束。
    for pk in renamed:
        Operation.objects.filter(pk=pk).update(name=f"~{pk}")
    for number, item in enumerate(rows, 1):
        values = {"name": item["name"], "status": RecordStatus.ACTIVE, **{field: item.get(field) for field in PRICE_FIELDS}}
        row = current.get(item.get("id")) or retired.get(item["name"])
        if row is None:
            row = _save_new_config(
                model_class=Operation, validated_data={"craft": craft, "product_name": name, **values},
                actor_employee=actor_employee, request=request)
        else:
            _update(row, values, actor_employee, request)
        if row.line_order != number:
            Operation.objects.filter(pk=row.pk).update(line_order=number)
    return scheme_payload(craft.pk, name)


@transaction.atomic
def save_scheme_prices(*, craft, rows, actor_employee, request):
    """新建工价时改过的单价和次数存回方案，只动这两项。"""
    craft = _locked_craft(craft, request, ("workshop_config.change_operation",))
    current = {row.pk: row for row in Operation.objects.select_for_update().filter(craft=craft, pk__in=[item["id"] for item in rows])}
    if len(current) != len(rows):
        raise Conflict(CHANGED)
    for item in rows:
        _update(current[item["id"]], {field: item.get(field) for field in PRICE_FIELDS}, actor_employee, request)
    return len(rows)
