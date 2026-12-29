"""外面工厂的资料。收款账户第一次谁都能录，录过以后只有有权限的人能改、能看全。"""
from django.db import IntegrityError, transaction
from django.db.models import Case, Q, When
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.audit import write_audit_log

from .files import claim_file
from .idempotency import claim
from .lookup import find_or_404
from .models import BizSupplier, BizSupplierPhoto
from .permissions import SUPPLIER_ACCOUNT, can

ACCOUNT_FIELDS = ("account_holder", "account_bank", "account_number")
PLAIN_FIELDS = ("full_name", "short_name", "address", "contact", "phone", "wechat", "factory_area", "strengths",
                "quality", "price", "delivery", "cooperation", "remark", "is_disabled")


def clean_name(value):
    return " ".join(str(value or "").split())


def mask(number):
    number = str(number or "")
    return f"****{number[-4:]}" if number else ""


def suppliers(filters=None):
    rows = BizSupplier.objects.select_related("recorded_by").prefetch_related("photos__file")
    filters = filters or {}
    if q := filters.get("q"):
        rows = rows.filter(Q(full_name__icontains=q) | Q(short_name__icontains=q)
                           | Q(contact__icontains=q) | Q(strengths__icontains=q) | Q(pinyin__contains=q.lower()))
    if filters.get("is_disabled") is not None:
        rows = rows.filter(is_disabled=filters["is_disabled"])
    # 电话还没补的排后面，不挡着常用的
    return rows.annotate(unfinished=Case(When(phone="", then=1), default=0)).order_by("unfinished", "-created_at", "-id")


def _snapshot(supplier):
    data = {name: getattr(supplier, name) for name in PLAIN_FIELDS}
    return {**data, "account_holder": supplier.account_holder, "account_bank": supplier.account_bank,
            "account_number": mask(supplier.account_number)}


def _audit(request, supplier, action, before=None):
    write_audit_log(object_type="BIZ_SUPPLIER", object_id=supplier.pk, action=action, actor_employee=request.employee,
                    before_data=before, after_data=_snapshot(supplier), request=request)


def _apply(request, supplier, data):
    account = {name: data.pop(name) for name in ACCOUNT_FIELDS if name in data}
    photos = data.pop("photo_ids", None)
    if "full_name" in data:
        data["full_name"] = clean_name(data["full_name"])
        if not data["full_name"]:
            raise ValidationError({"full_name": "请填写供应商名称。"})
    has_account = any(getattr(supplier, name) for name in ACCOUNT_FIELDS)
    if account and has_account and not can(request, SUPPLIER_ACCOUNT):
        raise PermissionDenied("收款账户已经录过，只有采购和财务能改。")
    for name, value in {**data, **account}.items():
        setattr(supplier, name, value)
    try:
        with transaction.atomic():
            supplier.save()
    except IntegrityError as exc:
        raise ValidationError({"full_name": "这家供应商已经有了，请直接选用。"}) from exc
    if photos is not None:
        current = {row.file_id for row in supplier.photos.all()}
        files = [claim_file(request, pk, "产品照片") for pk in photos]
        supplier.photos.exclude(file_id__in=[file.pk for file in files]).delete()
        for position, file in enumerate(files):
            if file.pk in current:
                supplier.photos.filter(file=file).update(position=position)
            else:
                BizSupplierPhoto.objects.create(supplier=supplier, file=file, position=position)


@transaction.atomic
def create_supplier(request, data):
    mutation, replayed = claim(request, "CREATE_SUPPLIER")
    if replayed:
        return find_or_404(suppliers(), "家供应商", pk=mutation.resource_id)
    supplier = BizSupplier(pk=mutation.resource_id, recorded_by=request.employee,
                           recorded_by_name=request.employee.display_name)
    _apply(request, supplier, dict(data))
    _audit(request, supplier, "CREATE")
    return suppliers().get(pk=supplier.pk)


@transaction.atomic
def update_supplier(request, pk, data):
    supplier = find_or_404(BizSupplier.objects.select_for_update(), "家供应商", pk=pk)
    require_matching_etag(request, supplier)
    before = _snapshot(supplier)
    _apply(request, supplier, dict(data))
    _audit(request, supplier, "UPDATE", before)
    return suppliers().get(pk=supplier.pk)


def set_first_account(request, supplier, account):
    """申请付款时顺手补上收款账户；已经有的不动。"""
    if any(getattr(supplier, name) for name in ACCOUNT_FIELDS):
        raise ValidationError({"account": "这家供应商已经有收款账户了，请刷新页面。"})
    before = _snapshot(supplier)
    for name in ACCOUNT_FIELDS:
        setattr(supplier, name, account[name.removeprefix("account_")].strip())
    supplier.save()
    _audit(request, supplier, "UPDATE", before)
