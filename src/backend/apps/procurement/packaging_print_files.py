import hashlib
import json
from pathlib import Path

from django.db.models import F
from django.http import FileResponse, Http404
from rest_framework.exceptions import ValidationError

from apps.files.cleanup import release_file_after_commit, safe_storage_path
from apps.files.models import BusinessFile, is_file_scan_usable
from apps.files.uploads import DEFAULT_MAX_IMAGE_BYTES, save_scanned_document, save_scanned_image

from .models import PackagingPrintAttachment


def packaging_payload(request):
    if not request.content_type.startswith("multipart/form-data"):
        return request.data
    try:
        return json.loads(request.data["payload"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValidationError({"payload": "采购数据格式无效。"}) from error


def bind_print_files(files, data):
    if not files:
        return {}
    rows = {str(row["purchase_group_line_id"]): row for row in data.get("batch", {}).get("lines", [])}
    uploads = {}
    for key, items in files.lists():
        line_id = key.removeprefix("print_")
        if key == line_id or line_id not in rows:
            raise ValidationError("唛头附件必须属于本次实际采购的明细。")
        signatures = []
        for upload in items:
            if not 0 < upload.size <= DEFAULT_MAX_IMAGE_BYTES:
                raise ValidationError("每份唛头附件须大于 0 字节且不超过 5 MB。")
            digest = hashlib.sha256()
            for chunk in upload.chunks():
                digest.update(chunk)
            upload.seek(0)
            signatures.append([upload.name, digest.hexdigest()])
        rows[line_id]["print_file_signatures"] = signatures
        uploads[line_id] = items
    return uploads


def _discard_rolled_back_file(file):
    # 提交回调可能在数据库已提交后报错，仍有文件记录时须保留下游可读的实物。
    if not BusinessFile.objects.filter(pk=file.pk).exists():
        path = safe_storage_path(file.storage_key)
        if path is None:
            raise ValueError("采购附件路径不在文件存储目录内。")
        path.unlink(missing_ok=True)


def release_print_file(sender, instance, **kwargs):
    release_file_after_commit(instance.business_file_id)


def save_print_files(order, uploads, actor, rollback):
    for line in order.lines.all():
        for upload in uploads.get(str(line.purchase_group_line_id), []):
            save = save_scanned_document if Path(upload.name).suffix.lower() == ".pdf" else save_scanned_image
            file = save(upload, actor, storage_folder="procurement/packaging-print", field_label="唛头附件",
                        max_bytes=DEFAULT_MAX_IMAGE_BYTES)
            rollback.callback(_discard_rolled_back_file, file)
            PackagingPrintAttachment.objects.create(purchase_line=line, business_file=file)


def print_file_list(line_ids):
    return list(PackagingPrintAttachment.objects.filter(purchase_line_id__in=line_ids).values(
        "id", "purchase_line_id", original_name=F("business_file__original_name"),
        content_type=F("business_file__content_type"), purchase_group_line_id=F("purchase_line__purchase_group_line_id"),
    ))


def print_file_response(item):
    file = item.business_file
    if file.archived_at or not is_file_scan_usable(file.scan_status):
        raise Http404("唛头附件暂不可读取。")
    path = safe_storage_path(file.storage_key)
    if path is None or not path.is_file():
        raise Http404("唛头附件文件不存在。")
    response = FileResponse(path.open("rb"), content_type=file.content_type, filename=file.original_name)
    response["Cache-Control"] = "private, no-store"
    response["Content-Security-Policy"] = "sandbox"
    response["X-Content-Type-Options"] = "nosniff"
    return response
