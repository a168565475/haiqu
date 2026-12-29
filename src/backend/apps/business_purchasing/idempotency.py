"""新建时防止连点两次建出两张。"""
import hashlib
import json
import uuid

from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict

from .models import BizMutationKey


def claim(request, action):
    """返回（本次的登记, 是否已经做过）。必须在事务里调用。"""
    try:
        key = uuid.UUID(request.headers.get("Idempotency-Key", ""))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError({"Idempotency-Key": "新建缺少提交标识，请刷新页面后重试。"}) from exc
    digest = hashlib.sha256(json.dumps(request.data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    row, created = BizMutationKey.objects.get_or_create(
        actor_employee=request.employee, action=action, key=key,
        defaults={"request_hash": digest, "resource_id": uuid.uuid4()})
    if not created and row.request_hash != digest:
        raise Conflict("这次提交的内容和刚才不一样，请刷新页面后重试。")
    return row, not created
