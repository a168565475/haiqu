"""导入以前的 Excel 合同。Excel 先在本机整理成一份 JSON（格式见 import_biz_contracts），这里只管建单。

旧合同没有付款和出货记录，一律算“已完成”：能复制返单、看上次价，不提醒、不算欠款。
条款用现在的，不用旧合同上的：旧的有一批把赔偿方向写反了，复制返单不能带过来。
"""
from datetime import datetime, time
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.audit import write_audit_log
from apps.organizations.models import Employee

from .models import (
    BizBatchQuantity, BizOrder, BizOrderBatch, BizOrderLine, BizOrderProduct, BizSupplier, BuyerCompany, DeliveryKind, OrderStatus,
)
from .orders import loaded
from .payment_terms import default_deposit
from .pricing import line_amount, order_totals
from .settings_services import PACKING, current_template


def _salesperson(name):
    """员工姓名后面常带英文名；对上一个人才算，重名的不猜。"""
    found = list(Employee.objects.filter(display_name__startswith=name, status="ACTIVE", archived_at__isnull=True)[:2]) if name else []
    return found[0] if len(found) == 1 else None


def check(rows):
    """返回（能导的, 不导的和原因, 对不上的业务员）。"""
    ready, skipped, unknown = [], [], set()
    for row in rows:
        supplier = BizSupplier.objects.filter(full_name=row["supplier"]).first()
        buyer = BuyerCompany.objects.filter(full_name=row["buyer"]).first()
        reason = ("；".join(row.get("problems") or [])
                  or ("" if row["order_no"] else "没有合同编号") or ("" if supplier else f"没有这家供应商：{row['supplier']}")
                  or ("" if buyer else f"没有这家购货单位：{row['buyer']}")
                  or ("以前导过" if BizOrder.objects.filter(imported_from=row["file"]).exists() else "")
                  or ("系统里已经有这张订单" if BizOrder.objects.filter(order_no=row["order_no"], supplier=supplier, imported_from="").exists() else ""))
        if reason:
            skipped.append((row["file"], reason))
            continue
        person = _salesperson(row.get("salesperson"))
        if person is None:
            unknown.add(row.get("salesperson") or "（没写）")
        ready.append((row, supplier, buyer, person))
    return ready, skipped, unknown


@transaction.atomic
def create(row, supplier, buyer, salesperson):
    template = current_template()
    clauses = [{**clause, **({"fill": row.get("packing", "")} if PACKING in clause["body"] else {})} for clause in (template.content["clauses"] if template else [])]
    order = BizOrder.objects.create(
        order_no=row["order_no"], status=OrderStatus.COMPLETED, imported_from=row["file"], buyer=buyer, supplier=supplier, salesperson=salesperson,
        signed_on=row["signed_on"], delivery_kind=row["delivery_kind"], delivery_on=row["delivery_on"], delivery_text=row.get("delivery_text", ""),
        payment_term=row["payment_term"], payment_text=row.get("payment_text", ""), taxed=row["taxed"], template_version=template, clauses=clauses,
        internal_note=row.get("remark", ""))
    batches = [BizOrderBatch.objects.create(order=order, position=position, delivery_on=batch["delivery_on"]) for position, batch in enumerate(row["batches"])]
    for position, data in enumerate(row["products"]):
        product = BizOrderProduct.objects.create(order=order, position=position, name=data["name"], specs=data["specs"], note=data["note"])
        for line_position, item in enumerate(data["lines"]):
            price = Decimal(item["unit_price"])
            line = BizOrderLine.objects.create(product=product, position=line_position, color=item["color"], quantity=item["quantity"], cartons=item["cartons"],
                                               unit_price=price, amount=line_amount(item["quantity"], price))
            for batch, source in zip(batches, row["batches"]):
                if quantity := item["batches"][source["index"]]:
                    BizBatchQuantity.objects.create(batch=batch, line=line, quantity=quantity)
    order = loaded(BizOrder.objects).get(pk=order.pk)
    order.deposit_amount = default_deposit(order.payment_term, order_totals(order)["amount"])
    if order.delivery_kind == DeliveryKind.BATCHES:
        order.delivery_on = min(batch.delivery_on for batch in order.batches.all())
    order.save()
    # 按签约那天排，不把旧合同顶到新订单前面
    signed_at = timezone.make_aware(datetime.combine(order.signed_on, time(12)))
    BizOrder.objects.filter(pk=order.pk).update(created_at=signed_at)
    write_audit_log(object_type="BIZ_ORDER", object_id=order.pk, action="IMPORT", after_data={"order_no": order.order_no, "file": row["file"]})
    return order
