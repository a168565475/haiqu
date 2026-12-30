"""本模块的图片和文件：上传、能不能看、能不能挂到单子上。"""
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from rest_framework.exceptions import NotFound, ValidationError

from apps.files.models import is_file_scan_usable
from apps.files.uploads import save_scanned_document, save_scanned_image

from .models import AttachmentUse, BizOrder, BizOrderAttachment, BizPayment, BizSample, BizSupplierPhoto, BizUpload, BuyerCompany
from .permissions import MANAGE_SETTINGS, PAY, VIEW_SUPPLIER, can, is_approver, sees_supplier, visible_orders, visible_samples

FOLDER = "business_purchasing"


def upload(request, uploaded, kind):
    save = {"image": save_scanned_image, "document": save_scanned_document}.get(kind)
    if save is None:
        raise ValidationError({"kind": "文件类型只能是图片或文件。"})
    if uploaded is None:
        raise ValidationError({"file": "请选择文件。"})
    file = save(uploaded, request.employee, storage_folder=FOLDER)
    BizUpload.objects.create(file=file, uploaded_by=request.employee)
    return file


def file_payload(file):
    return {"id": str(file.pk), "name": file.original_name, "content_type": file.content_type,
            "url": f"/api/v1/business-purchasing/files/{file.pk}/"}


def _on_order(file_id, full):
    """盖章合同、发票、付款回单上印着供应商，看不到供应商的人也不能看。"""
    found = Q(products__images__file_id=file_id) | Q(products__lines__color_image_id=file_id)
    if full:
        return found | Q(attachments__file_id=file_id) | Q(invoices__files=file_id) | Q(payments__receipts=file_id)
    return found | Q(attachments__in=BizOrderAttachment.objects.filter(file_id=file_id).exclude(use=AttachmentUse.SIGNED))


def readable_upload(request, file_id):
    """看得到才返回：自己传的、挂在能看的订单上的、或者供应商照片。"""
    row = BizUpload.objects.select_related("file").filter(file_id=file_id).first()
    if row is None:
        return None
    if BuyerCompany.objects.filter(seal_id=file_id).exists():
        # 公章原图只有能改设置的人看得到，别人只能看到盖好章的合同
        return row.file if can(request, MANAGE_SETTINGS) else None
    if row.uploaded_by_id == request.employee.pk:
        return row.file
    if BizSupplierPhoto.objects.filter(file_id=file_id).exists() and can(request, VIEW_SUPPLIER):
        return row.file
    if BizPayment.objects.filter(receipts=file_id).exists() and (can(request, PAY) or is_approver(request)):
        return row.file
    full = sees_supplier(request)
    on_samples = BizSample.objects.filter(Q(images=file_id) | Q(payments__receipts=file_id) if full else Q(images=file_id)).values("pk")
    if visible_samples(request).filter(pk__in=on_samples).exists():
        return row.file
    on_orders = BizOrder.objects.filter(_on_order(file_id, full)).values("pk")
    return row.file if visible_orders(request).filter(pk__in=on_orders).exists() else None


def claim_file(request, file_id, label="图片", *, image=True, known=()):
    """known 是这张单子上本来就有的文件，不用再看是谁传的。"""
    if file_id in known:
        file = BizUpload.objects.select_related("file").get(file_id=file_id).file
    else:
        file = readable_upload(request, file_id)
    if file is None or not is_file_scan_usable(file.scan_status):
        raise ValidationError(f"{label}不能用，请重新上传。")
    if image and not file.content_type.startswith("image/"):
        raise ValidationError(f"{label}必须是图片。")
    return file


def order_file_ids(order):
    """订单上现有的全部文件。"""
    lines = order.products.values_list("lines__color_image_id", flat=True)
    images = order.products.values_list("images__file_id", flat=True)
    return {pk for pk in (*lines, *images, *order.attachments.values_list("file_id", flat=True)) if pk}


def file_path(file):
    """磁盘上的位置；文件丢了或不安全返回 None，合同照样能出。"""
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / file.storage_key).resolve()
    usable = root in path.parents and path.is_file() and is_file_scan_usable(file.scan_status)
    return path if usable else None


def open_for_download(request, file_id):
    file = readable_upload(request, file_id)
    path = file and file_path(file)
    if not path:
        raise NotFound("文件不存在。")
    return file, path
