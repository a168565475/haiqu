import hashlib
import json
from uuid import uuid4

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.audit import write_audit_log
from apps.workshop_config.models import Craft, CraftType, OutsourcingCode, RecordStatus

from .models import FactoryStatus, OutsourcingFactory, OutsourcingFactoryCraft


def _factory_number():
    return f"JG-{uuid4().hex[:12].upper()}"


def _snapshot(factory):
    links = getattr(factory, "prefetched_craft_links", None)
    if links is None:
        links = factory.craft_links.select_related("craft").all()
    return {
        "factory_number": factory.factory_number,
        "name": factory.name,
        "craft_ids": [str(link.craft_id) for link in links],
        "processing_type": factory.processing_type,
        "estimated_output": str(factory.estimated_output) if factory.estimated_output is not None else None,
        "estimated_output_unit": factory.estimated_output_unit,
        "estimated_output_period": factory.estimated_output_period,
        "contact_name": factory.contact_name,
        "contact_phone": factory.contact_phone,
        "address": factory.address,
        "remark": factory.remark,
        "payment_cycle": factory.payment_cycle,
        "status": factory.status,
        "version": factory.version,
    }


def _json_hash(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validated_crafts(craft_ids):
    unique_ids = list(dict.fromkeys(craft_ids))
    crafts = list(Craft.objects.select_for_update().filter(pk__in=unique_ids))
    if len(crafts) != len(unique_ids):
        raise ValidationError({"craft_ids": "存在无效工艺。"})
    for craft in crafts:
        if craft.craft_type != CraftType.EXTERNAL or craft.status != RecordStatus.ACTIVE:
            raise ValidationError({"craft_ids": f"工艺“{craft.name}”不是可用厂外工艺。"})
        if craft.outsourcing_code not in OutsourcingCode.values:
            raise ValidationError({"craft_ids": f"工艺“{craft.name}”不在本期委外范围。"})
    return crafts


def _apply_fields(factory, data):
    for field in (
        "name", "processing_type", "estimated_output", "estimated_output_unit",
        "estimated_output_period", "contact_name", "contact_phone", "address",
        "remark", "payment_cycle",
    ):
        setattr(factory, field, data.get(field, getattr(factory, field, "")))


@transaction.atomic
def create_factory(*, validated_data, actor_employee, request=None):
    craft_ids = validated_data.pop("craft_ids")
    crafts = _validated_crafts(craft_ids)
    factory = OutsourcingFactory(
        factory_number=_factory_number(),
        created_by_employee=actor_employee,
        updated_by_employee=actor_employee,
        **validated_data,
    )
    factory.full_clean()
    factory.save()
    OutsourcingFactoryCraft.objects.bulk_create([
        OutsourcingFactoryCraft(factory=factory, craft=craft, craft_name_snapshot=craft.name)
        for craft in crafts
    ])
    write_audit_log(
        object_type="OUTSOURCING_FACTORY", object_id=factory.pk, action="CREATED",
        actor_employee=actor_employee, after_data=_snapshot(factory), request=request,
    )
    return factory


@transaction.atomic
def update_factory(*, factory_id, validated_data, actor_employee, request):
    factory = OutsourcingFactory.objects.select_for_update().get(pk=factory_id)
    require_matching_etag(request, factory)
    before = _snapshot(factory)
    craft_ids = validated_data.pop("craft_ids")
    crafts = _validated_crafts(craft_ids)
    _apply_fields(factory, validated_data)
    factory.version += 1
    factory.updated_by_employee = actor_employee
    factory.full_clean()
    factory.save()
    factory.craft_links.all().delete()
    OutsourcingFactoryCraft.objects.bulk_create([
        OutsourcingFactoryCraft(factory=factory, craft=craft, craft_name_snapshot=craft.name)
        for craft in crafts
    ])
    write_audit_log(
        object_type="OUTSOURCING_FACTORY", object_id=factory.pk, action="UPDATED",
        actor_employee=actor_employee, before_data=before, after_data=_snapshot(factory), request=request,
    )
    return factory


@transaction.atomic
def disable_factory(*, factory_id, actor_employee, request):
    factory = OutsourcingFactory.objects.select_for_update().get(pk=factory_id)
    require_matching_etag(request, factory)
    if factory.status == FactoryStatus.DISABLED:
        return factory
    before = _snapshot(factory)
    factory.status = FactoryStatus.DISABLED
    factory.version += 1
    factory.updated_by_employee = actor_employee
    factory.full_clean()
    factory.save()
    write_audit_log(
        object_type="OUTSOURCING_FACTORY", object_id=factory.pk, action="DISABLED",
        actor_employee=actor_employee, before_data=before, after_data=_snapshot(factory), request=request,
    )
    return factory
