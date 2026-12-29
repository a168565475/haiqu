"""合同：把订单里要印的内容定下来存一份，PDF 和 Excel 都从这一份出，旧版本随时能重下。"""
import hashlib
import json
import re

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.files.models import BusinessFile

from .emphasis import replace
from .files import claim_file, file_path
from .models import AttachmentUse, BizContractVersion, BizOrder, BizOrderAttachment, OrderStatus, StaffAlias
from .order_checks import contract_problems
from .order_text import chinese_date, delivery_sentence
from .orders import EDITABLE, _audit, loaded, lock_order
from .payment_terms import payment_clause
from .permissions import FOLLOW_ORDER, ORDER_ROLES
from .pricing import order_totals
from .settings_services import PACKING

ROLE_LABELS = {"salesperson": "业务", "purchaser": "采购员", "order_follower": "跟单员", "inspector": "验货员"}
NUMERALS = "一二三四五六七八九十"


def numeral(value):
    if value <= 10:
        return NUMERALS[value - 1]
    return ("" if value < 20 else NUMERALS[value // 10 - 1]) + "十" + (NUMERALS[value % 10 - 1] if value % 10 else "")


def _plain(value):
    if value is None:
        return ""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def contract_snapshot(order):
    """只放印在合同上的东西。内部备注、上次价、星级、收款账户一样都不能进来。"""
    totals = order_totals(order)
    batches = list(order.batches.all())
    aliases = dict(StaffAlias.objects.filter(employee_id__in=[getattr(order, f"{role}_id") for role in ORDER_ROLES if getattr(order, f"{role}_id")])
                   .values_list("employee_id", "alias"))
    people = [{"label": ROLE_LABELS[role], "name": aliases.get(getattr(order, f"{role}_id")) or getattr(getattr(order, role), "display_name", "")}
              for role in ORDER_ROLES]
    content = (order.template_version.content if order.template_version else None) or {}
    payment = payment_clause(order.payment_term, taxed=order.taxed, content=content, deposit=order.deposit_amount,
                             total=totals["amount"], custom=order.payment_text) if order.payment_term and (content or order.payment_text) else ""
    variables = {"{交期}": delivery_sentence(order, batches), "{付款方式}": payment}
    clauses = []
    # 留空的条款不印，后面的序号往前补
    for index, row in enumerate((row for row in order.clauses if row["body"] or row["key"] == "goods"), 1):
        body = replace(row["body"], {**variables, PACKING: row.get("fill", "")})
        clauses.append({"key": row["key"], "title": f"{numeral(index)}、{row['title']}", "body": body})
    products = [{
        "name": product.name, "images": [str(image.file_id) for image in product.images.all()],
        "specs": [row for row in product.specs if row["value"]], "note": product.note,
        "lines": [{
            "color": line.color, "color_image": str(line.color_image_id) if line.color_image_id else None,
            "quantity": line.quantity, "cartons": _plain(line.cartons), "is_sample": line.is_sample,
            "unit_price": _plain(line.unit_price), "amount": str(line.amount),
            "batches": [next((row.quantity for row in batch.quantities.all() if row.line_id == line.pk), None) for batch in batches],
        } for line in product.lines.all()],
    } for product in order.products.all()]
    return {
        "title": "购销合同", "order_no": order.order_no, "signed_on": chinese_date(order.signed_on) if order.signed_on else "",
        "people": people, "buyer": order.buyer.full_name if order.buyer else "", "supplier": order.supplier.full_name if order.supplier else "",
        "supplier_short": (order.supplier.short_name or order.supplier.full_name) if order.supplier else "",
        "taxed": order.taxed, "products": products,
        "batches": [f"{batch.delivery_on.month}月{batch.delivery_on.day}日" if batch.delivery_on else "" for batch in batches],
        "batch_notes": [batch.note for batch in batches],
        "totals": {"quantity": totals["quantity"], "cartons": _plain(totals["cartons"]), "amount": str(totals["amount"])},
        "clauses": clauses,
        "footer": content.get("footer", "").replace("{寄回地址}", order.buyer.return_address if order.buyer else ""),
        "seal": str(order.buyer.seal_id) if order.buyer and order.buyer.seal_id else None,
        "appendix": [str(row.file_id) for row in order.attachments.all() if row.use == AttachmentUse.APPENDIX],
    }


def snapshot_digest(order, snapshot):
    """负责人按人比，不按代号比：改了代号不算订单改过。寄回说明、公章、只用在文件名里的供应商简称也不算。"""
    data = {**snapshot, "footer": "", "supplier_short": "", "seal": None, "people": [str(getattr(order, f"{role}_id") or "") for role in ORDER_ROLES]}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def contract_outdated(order):
    latest = order.contracts.first()
    return bool(latest and latest.digest != snapshot_digest(order, contract_snapshot(order)))


@transaction.atomic
def generate_contract(request, pk):
    order = lock_order(request, pk)
    require_matching_etag(request, order)
    if order.status not in EDITABLE:
        raise Conflict(f"订单{order.get_status_display()}，不能再生成合同。")
    order = loaded(BizOrder.objects).get(pk=order.pk)
    if problems := contract_problems(order):
        raise ValidationError({"problems": [row["message"] for row in problems]})
    snapshot = contract_snapshot(order)
    digest = snapshot_digest(order, snapshot)
    latest = order.contracts.first()
    if latest and latest.digest == digest:
        return latest
    version = BizContractVersion.objects.create(
        order=order, version_number=(latest.version_number if latest else 0) + 1, snapshot=snapshot, digest=digest,
        created_by=request.employee)
    order.status = OrderStatus.ACTIVE
    order.original_received_on = order.original_version_number = None
    order.save()
    _audit(request, order, "GENERATE_CONTRACT", version_number=version.version_number)
    return version


@transaction.atomic
def save_original(request, pk, received_on, file_ids):
    """登记正本收到了；日期给空就是撤回。扫描件一直留着。"""
    order = lock_order(request, pk, FOLLOW_ORDER)
    require_matching_etag(request, order)
    latest = order.contracts.first()
    if order.status == OrderStatus.DRAFT or order.status == OrderStatus.CANCELLED:
        raise Conflict("合同还没生成，不能登记正本。" if order.status == OrderStatus.DRAFT else "订单已取消，不能登记正本。")
    if received_on and received_on > timezone.localdate():
        raise ValidationError({"received_on": "收到日期不能晚于今天。"})
    order.original_received_on = received_on
    order.original_version_number = latest.version_number if latest and received_on else None
    order.save()
    for file_id in file_ids:
        file = claim_file(request, file_id, "扫描件", image=False)
        BizOrderAttachment.objects.update_or_create(order=order, file=file, defaults={"use": AttachmentUse.SIGNED})
    _audit(request, order, "ORIGINAL", received_on=str(received_on or ""))
    return loaded(BizOrder.objects).get(pk=order.pk)


def snapshot_images(snapshot):
    """合同里要用到的图片：文件编号 → 磁盘位置。丢了的不在里面。"""
    ids = {pk for product in snapshot["products"] for pk in product["images"]} | set(snapshot["appendix"])
    ids |= {line["color_image"] for product in snapshot["products"] for line in product["lines"] if line["color_image"]}
    if snapshot.get("seal"):
        ids.add(snapshot["seal"])
    return {str(file.pk): path for file in BusinessFile.objects.filter(pk__in=ids) if (path := file_path(file))}


def contract_filename(snapshot, extension):
    first = snapshot["products"][0]["name"] if snapshot["products"] else ""
    more = "等" if len(snapshot["products"]) > 1 else ""
    parts = [snapshot["order_no"], f"{snapshot['totals']['quantity']}{first}{more}", snapshot["people"][0]["name"], snapshot["supplier_short"]]
    name = "-".join(re.sub(r'[\\/:*?"<>|\s]+', "", part) for part in parts if part)
    return f"{name[:120]}.{extension}"
