import logging
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import APIException

from .models import BusinessFile

logger = logging.getLogger(__name__)


class CommittedFileCleanupError(APIException):
    """业务事务已提交；调用方不能再按回滚处理本次上传的文件。"""


def safe_storage_path(storage_key):
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / storage_key).resolve()
    return path if root in path.parents else None


def delete_business_file_if_unreferenced(file_id):
    from apps.inquiries.models import InquiryDraftRevision
    from apps.quotations.models import QuotationEmailDispatchAttempt
    from apps.sales_orders.models import SalesOrderVersion

    with transaction.atomic():
        file = BusinessFile.objects.select_for_update().filter(pk=file_id).first()
        if file is None:
            return
        for field in file._meta.get_fields(include_hidden=True):
            if field.auto_created and not field.concrete and (field.one_to_many or field.one_to_one):
                if field.related_model._base_manager.filter(**{field.field.attname: file_id}).exists():
                    return
        # 这些业务版本按文件 ID 保存附件，而非通过外键关联。
        key = str(file_id)
        if (InquiryDraftRevision.objects.filter(snapshot__contains={"items": [{"product_image": key}]}).exists()
                or SalesOrderVersion.objects.filter(snapshot__change_control__change_evidence_file_id=key).exists()
                or QuotationEmailDispatchAttempt.objects.filter(attachment_snapshot__business_file_id=key).exists()):
            return
        path = safe_storage_path(file.storage_key)
        if path is None:
            raise ValueError("业务文件路径不在上传目录内。")
        try:
            file.delete()
        except ProtectedError:
            return
        # 删除失败时回滚文件记录，保留原存储路径供排查和重试。
        path.unlink(missing_ok=True)


def release_file_after_commit(file_id):
    if not file_id:
        return

    def cleanup():
        try:
            delete_business_file_if_unreferenced(file_id)
        except (OSError, ValueError) as exc:
            logger.exception("业务记录已保存，无法清理文件 %s", file_id)
            raise CommittedFileCleanupError(f"业务记录已保存，文件 {file_id} 尚未清理，请联系管理员。") from exc

    transaction.on_commit(cleanup)
