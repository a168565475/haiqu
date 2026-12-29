"""品名与可选属性在同一事务内维护。"""

from uuid import uuid4

from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.audit import write_audit_log
from apps.inventory.models import Warehouse

from .definitions import packaging_box_colors, CATEGORY_TEMPLATES, SPRAY_FIELDS, TEMPLATES
from .places import resolve_place
from .models import MaterialAllowedUnit, MaterialAttributeValue, MaterialCatalog, MaterialScope
from .selectors import catalog_detail
from .writing import display_value
from .services import (_finish_change, _locked_catalog, _restore, catalog_value_fields, delete_unused_private_units,
                       delete_values, frozen_purchase_sources, resolve_catalog_unit, same_writing)


def _raise_write_conflict(exc):
    constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
    errors = {
        "mat_catalog_active_category_name_uniq": {"name": "该类别下已存在相同品名。"},
        "mat_catalog_value_uniq": {"values": "属性值与已有记录重复，请重新读取后修改。"},
        "mat_catalog_color_uniq": {"values": "该普通颜色已关联当前品名，请保留已有记录。"},
        "mat_catalog_unit_uniq": {"units": "可用单位与已有记录重复，请重新读取后修改。"},
        "material_catalog_attribute_value_pkey": {"values": "属性标识已被占用，请重新读取后修改。"},
        "material_catalog_allowed_unit_pkey": {"units": "单位标识已被占用，请重新读取后修改。"},
    }
    if constraint in errors:
        raise ValidationError(errors[constraint]) from exc
    raise exc


def _validate_settings(catalog, data):
    if MaterialCatalog.objects.filter(category_key=catalog.category_key, name=data["name"], archived_at__isnull=True).exclude(pk=catalog.pk).exists():
        raise ValidationError({"name": "该类别下已存在相同品名。"})
    if data["spray_enabled"] and not TEMPLATES[catalog.template_key]["supports_spray"]:
        raise ValidationError({"spray_enabled": "该品名不支持半成品属性。"})
    for field in ("base_warehouse_id", "semi_warehouse_id"):
        warehouse_id = data[field]
        if warehouse_id is not None and not Warehouse.objects.filter(pk=warehouse_id, status="ACTIVE").exists():
            raise ValidationError({field: "请选择现有且启用的仓库。"})
        if field == "semi_warehouse_id" and warehouse_id and catalog.category_key not in {"TUBE", "HARDWARE", "FABRIC_SEMI"}:
            raise ValidationError({field: "该类别没有现有半成品入口。"})


def _draft_fields(catalog, scope):
    if scope == MaterialScope.BASE:
        return CATEGORY_TEMPLATES[catalog.category_key][catalog.template_key]["fields"]
    # 开关只决定是否提供半成品入口，关闭时仍可完整保存已经编辑的配置。
    if scope == MaterialScope.SPRAY and TEMPLATES[catalog.template_key]["supports_spray"]:
        return SPRAY_FIELDS
    raise ValidationError({"scope": "该品名模板不支持所选属性组。"})


def _validate_ids(values, units, existing_values, existing_units):
    ids = [row["id"] for row in [*values, *units]]
    if len(ids) != len(set(ids)):
        raise ValidationError({"values": "属性与单位的标识不可重复。"})
    value_ids = {row["id"] for row in values}
    unit_ids = {row["id"] for row in units}
    if (MaterialAttributeValue.objects.filter(pk__in=value_ids - existing_values.keys()).exists()
            or MaterialAllowedUnit.objects.filter(pk__in=value_ids).exists()):
        raise ValidationError({"values": "属性标识不属于当前品名，或已被其他记录占用。"})
    if (MaterialAllowedUnit.objects.filter(pk__in=unit_ids - existing_units.keys()).exists()
            or MaterialAttributeValue.objects.filter(pk__in=unit_ids).exists()):
        raise ValidationError({"units": "单位标识不属于当前品名，或已被其他记录占用。"})


def _value_key(scope, field_key, value, parent_id, product_color_id, color_card, color_code):
    return scope, field_key, ("color", str(product_color_id)) if product_color_id else ("text", value, color_card, color_code), parent_id


def _plan_values(catalog, rows, existing):
    existing_by_value = {
        _value_key(row.scope, row.field_key, row.value, row.parent_id, row.product_color_id, row.color_card, row.color_code): row
        for row in existing.values()
    }
    planned = []
    canonical_ids = {}
    planned_values = set()
    shapes = set()
    # 先规范形状标识，尺寸才能引用同次新增或恢复的形状。
    for row in sorted(rows, key=lambda item: item["field_key"] == "section_size"):
        fields = _draft_fields(catalog, row["scope"])
        definition = next((field for field in fields if field["key"] == row["field_key"] and field["kind"] != "unit"), None)
        if definition is None:
            raise ValidationError({"values": "属性不在当前模板及属性组的固定名单中。"})
        parent_id = canonical_ids.get(row["parent_id"], row["parent_id"])
        if definition["kind"] == "dimension":
            if parent_id not in shapes:
                raise ValidationError({"values": "截面尺寸必须引用本次草稿中保留的有效截面形状。"})
        elif parent_id is not None:
            raise ValidationError({"values": "只有截面尺寸可以关联截面形状。"})
        option = existing.get(row["id"])
        fields = catalog_value_fields(catalog, row["scope"], row["field_key"], row["value"], color=row, previous=option)
        key = _value_key(row["scope"], row["field_key"], parent_id=parent_id, **fields)
        if key in planned_values:
            raise ValidationError({"values": "同一属性组和形状下不可重复填写相同属性值。"})
        duplicate = existing_by_value.get(key)
        if option is not None:
            if (option.scope, option.field_key, option.parent_id) != (row["scope"], row["field_key"], parent_id):
                raise ValidationError({"values": "已有属性不可更换属性组、字段或所属形状。"})
            if option.archived_at is not None and any(getattr(option, k) != v for k, v in fields.items()):
                raise ValidationError({"values": "已移除属性只能按原值恢复，不能篡改历史记录。"})
            if duplicate is not None and duplicate.pk != option.pk:
                raise ValidationError({"values": "属性值已存在（含已移除记录），请使用其他值。"})
        elif duplicate is not None:
            if duplicate.archived_at is None:
                raise ValidationError({"values": "属性值已存在，请保留已有属性的标识。"})
            option = duplicate
        else:
            in_use = [item for item, _ in planned if (item.scope, item.field_key, item.parent_id) == (row["scope"], row["field_key"], parent_id)]
            if same := same_writing(in_use, fields, row["field_key"]):
                raise ValidationError({"values": f"“{row['value']}”和已有的“{same.value}”是同一个，不用再加。"})
            option = MaterialAttributeValue(
                id=row["id"], catalog=catalog, scope=row["scope"], field_key=row["field_key"],
                parent_id=parent_id, **fields,
            )
        canonical_ids[row["id"]] = option.pk
        if row["scope"] == MaterialScope.BASE and row["field_key"] == "shape":
            shapes.add(option.pk)
        planned_values.add(key)
        planned.append((option, fields))
    return planned


def _plan_units(catalog, rows, existing):
    existing_by_unit = {(row.scope, row.unit_id): row for row in existing.values()}
    planned = []
    planned_units = set()
    for row in rows:
        _draft_fields(catalog, row["scope"])
        option = existing.get(row["id"])
        if option is not None:
            if option.scope != row["scope"]:
                raise ValidationError({"units": "已有可用单位不可更换属性组。"})
            if option.archived_at is not None and option.unit.unit_name != row["unit_name"]:
                raise ValidationError({"units": "已移除单位只能按原名称恢复，不能篡改历史记录。"})
        # 只变更本品名的单位关联；不修改共享 ProductionUnit 的名称。
        if option is not None and option.archived_at is None and option.unit.unit_name == row["unit_name"]:
            unit = option.unit
        else:
            unit = resolve_catalog_unit(catalog, row["scope"], {"unit_name": row["unit_name"]})
        key = row["scope"], unit.pk
        if key in planned_units:
            raise ValidationError({"units": "同一属性组不可重复填写相同可用单位。"})
        duplicate = existing_by_unit.get(key)
        if option is not None:
            if duplicate is not None and duplicate.pk != option.pk:
                raise ValidationError({"units": "可用单位已存在（含已移除记录），请选择其他单位。"})
        elif duplicate is not None:
            if duplicate.archived_at is None:
                raise ValidationError({"units": "可用单位已存在，请保留已有单位的标识。"})
            option = duplicate
        else:
            option = MaterialAllowedUnit(id=row["id"], catalog=catalog, scope=row["scope"], unit=unit)
        planned_units.add(key)
        planned.append((option, unit))
    return planned


def _apply_draft(catalog, data, request):
    existing_values = {row.pk: row for row in catalog.attribute_values.select_for_update()}
    existing_units = {row.pk: row for row in catalog.allowed_units.select_for_update(of=("self",)).select_related("unit")}
    _validate_ids(data["values"], data["units"], existing_values, existing_units)
    catalog.name = data["name"]
    values = _plan_values(catalog, data["values"], existing_values)
    units = _plan_units(catalog, data["units"], existing_units)
    detached_unit_ids = ({row.unit_id for row in existing_units.values() if row.archived_at is None}
                         - {unit.pk for _, unit in units})
    kept_values = {option.pk for option, _ in values}
    kept_units = {option.pk for option, _ in units}
    # 开关只决定入口；完整草稿中省略的在用选项才是本次删除目标。
    delete_values(catalog.attribute_values.filter(archived_at__isnull=True).exclude(pk__in=kept_values))
    catalog.allowed_units.filter(archived_at__isnull=True).exclude(pk__in=kept_units).delete()
    for option, fields in values:
        if option._state.adding:
            option.save(force_insert=True)
        elif option.archived_at is not None:
            _restore(option)
        elif any(getattr(option, k) != v for k, v in fields.items()):
            for key, value in fields.items():
                setattr(option, key, value)
            option.save(update_fields=[*fields, "updated_at"])
    for option, unit in units:
        if option._state.adding:
            option.save(force_insert=True)
        elif option.archived_at is not None:
            _restore(option)
        elif option.unit_id != unit.pk:
            option.unit = unit
            option.save(update_fields=["unit", "updated_at"])
    delete_unused_private_units(catalog, detached_unit_ids)
    for field in ("name", "spray_enabled", "base_warehouse_id", "base_zone_id", "semi_warehouse_id"):
        setattr(catalog, field, data[field])


def create_catalog(*, data, request):
    draft = {
        "spray_enabled": False, "base_warehouse_id": None, "semi_warehouse_id": None, "units": [], **data,
    }
    draft["name"] = display_value(draft["name"])
    catalog = MaterialCatalog(category_key=draft["category_key"], template_key=draft["template_key"], name=draft["name"])
    if "values" not in draft:
        # 简单旧调用继续获得默认颜色；显式提交 values=[] 表示不添加默认项。
        draft["values"] = []
        scopes = [MaterialScope.BASE, MaterialScope.SPRAY] if draft["spray_enabled"] else [MaterialScope.BASE]
        for scope in scopes:
            if any(field["key"] == "color" for field in _draft_fields(catalog, scope)):
                draft["values"].append({
                    "id": uuid4(), "scope": scope, "field_key": "color", "value": "无颜色", "parent_id": None,
                })
    existing_colors = {row["value"] for row in draft["values"] if row["scope"] == "BASE" and row["field_key"] == "color"}
    for color in packaging_box_colors(catalog.template_key, catalog.name):
        if color not in existing_colors:
            draft["values"].append({"id": uuid4(), "scope": "BASE", "field_key": "color", "value": color, "parent_id": None})
    try:
        with transaction.atomic():
            draft = resolve_place(catalog, draft)
            _validate_settings(catalog, draft)
            catalog.save(force_insert=True)
            _apply_draft(catalog, draft, request)
            return _finish_change(catalog, None, "CREATED", request)
    except IntegrityError as exc:
        _raise_write_conflict(exc)


def save_catalog(*, catalog_id, data, request):
    try:
        with transaction.atomic():
            catalog = _locked_catalog(catalog_id, request)
            if data["name"] != catalog.name:
                data = {**data, "name": display_value(data["name"])}
            data = resolve_place(catalog, data)
            _validate_settings(catalog, data)
            before = catalog_detail(catalog)
            _apply_draft(catalog, data, request)
            return _finish_change(catalog, before, "CATALOG_SAVED", request)
    except IntegrityError as exc:
        _raise_write_conflict(exc)


@transaction.atomic
def delete_catalog(*, catalog_id, request):
    catalog = _locked_catalog(catalog_id, request)
    if frozen_purchase_sources(catalog).exists():
        raise ValidationError({"name": "该品名已用于采购单，不能删除。"})
    before = {"category_key": catalog.category_key, "name": catalog.name,
              "value_count": catalog.attribute_values.count(), "unit_option_count": catalog.allowed_units.count()}
    try:
        delete_values(catalog.attribute_values.all())
        catalog.allowed_units.all().delete()
        # 仅清理本档案所属的私有单位；业务外键继续阻止删除已用单位。
        catalog.private_units(manager="all_objects").all().delete()
        catalog.delete()
    except ProtectedError as exc:
        modules = {"boms": "BOM", "material_issues": "生产领料", "inventory": "仓库库存",
                   "procurement": "采购", "outsourcing": "委外", "samples": "样品"}
        sources = sorted({modules.get(row._meta.app_label, str(row._meta.verbose_name)) for row in exc.protected_objects})
        raise ValidationError({"name": f"该品名或专用单位已被{'、'.join(sources)}引用，不能删除。"}) from exc
    write_audit_log(object_type="MATERIAL_CATALOG", object_id=catalog_id, action="DELETED",
                    actor_employee=getattr(request, "employee", None), before_data=before, request=request)


@transaction.atomic
def archive_catalog(*, catalog_id, request, replacement_catalog_id=None):
    # 同时归档两项或互相指定保留档时，始终按同一顺序锁定并复查有效状态。
    rows = MaterialCatalog.objects.select_for_update().filter(
        pk__in=[catalog_id, replacement_catalog_id], archived_at__isnull=True,
    ).order_by("pk")
    locked = {str(item.pk): item for item in rows}
    catalog = locked.get(str(catalog_id))
    if catalog is None:
        raise NotFound("未找到有效的原料档案。")
    require_matching_etag(request, catalog)
    replacement = locked.get(str(replacement_catalog_id))
    if replacement_catalog_id is not None and (
        replacement is None or replacement == catalog or replacement.category_key != catalog.category_key
    ):
        raise ValidationError({"replacement_catalog_id": "请在同一分区选择另一条未归档的原料档案。"})

    before = catalog_detail(catalog)
    catalog.replacement_catalog = replacement
    catalog.archived_at = timezone.now()
    catalog.archived_by_employee = getattr(request, "employee", None)
    catalog.archive_reason = "从原料管理归档品名"
    catalog.save(update_fields=["archived_at", "archived_by_employee", "archive_reason", "replacement_catalog", "updated_at"])
    write_audit_log(
        object_type="MATERIAL_CATALOG", object_id=catalog.pk, action="ARCHIVED",
        actor_employee=getattr(request, "employee", None), before_data=before,
        after_data={
            **catalog_detail(catalog), "archived_at": catalog.archived_at.isoformat(), "archive_reason": catalog.archive_reason,
            "replacement_catalog_id": str(replacement.pk) if replacement else None,
            "replacement_catalog_name": replacement.name if replacement else "",
        },
        request=request,
    )
