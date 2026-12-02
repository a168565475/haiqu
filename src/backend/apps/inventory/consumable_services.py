from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log

from .consumable_selectors import consumable_stock
from .models import Consumable, ConsumableMovement, MaterialStockDirection


def _record_movement(*, consumable, actor, request, client_request_id, direction, quantity,
                     supplier_name="", unit_price=None, recipient_name=""):
    fields = {
        "consumable": consumable,
        "actor_employee": actor,
        "direction": direction,
        "quantity": quantity,
        "supplier_name": supplier_name,
        "unit_price": unit_price,
        "recipient_name": recipient_name,
    }
    movement, created = ConsumableMovement.objects.get_or_create(
        client_request_id=client_request_id, defaults={**fields, "actor_name": actor.display_name},
    )
    if not created:
        if any(getattr(movement, field) != value for field, value in fields.items()):
            raise Conflict("该次提交已记账，收发内容与原记录不一致。请查看收发记录。")
        return movement, False

    # 调用方持有耗材行锁。同一规格先记入本笔，再核验净额，失败时整笔回滚。
    if direction == MaterialStockDirection.OUT and consumable_stock().get(pk=consumable.pk).available_quantity < 0:
        raise ValidationError({"quantity": "耗材库存不足，请调整本次出库数量。"})
    write_audit_log(
        object_type="inventory.ConsumableMovement", object_id=movement.pk,
        action="CREATE", actor_employee=actor, request=request,
        after_data={"consumable_id": consumable.pk, "direction": direction, "quantity": quantity},
    )
    return movement, True


@transaction.atomic
def receive_consumable(*, name, specification, unit, actor, request, **movement_fields):
    consumable, _ = Consumable.objects.select_for_update(no_key=True).get_or_create(
        name=name, specification=specification, defaults={"unit": unit},
    )
    if consumable.unit != unit:
        raise ValidationError({"unit": f"该耗材规格的库存单位为「{consumable.unit}」，请按此单位登记。"})
    return _record_movement(
        consumable=consumable, actor=actor, request=request, direction=MaterialStockDirection.IN, **movement_fields,
    )


@transaction.atomic
def issue_consumable(*, consumable_id, actor, request, **movement_fields):
    consumable = Consumable.objects.select_for_update(no_key=True).filter(pk=consumable_id).first()
    if consumable is None:
        raise NotFound("该耗材规格不存在，请重新选择。")
    return _record_movement(
        consumable=consumable, actor=actor, request=request, direction=MaterialStockDirection.OUT, **movement_fields,
    )
