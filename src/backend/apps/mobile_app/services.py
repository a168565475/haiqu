from django.conf import settings
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.access_control.services import audit
from apps.organizations.models import Employee

from .models import AppDevice


def register_device(request, data) -> AppDevice:
    """登记这台手机，并把当前会话的有效期重新算成 90 天。"""
    device, _ = AppDevice.objects.update_or_create(
        employee=request.employee, device_id=data["device_id"],
        defaults={**data, "session_key": request.session.session_key, "last_seen_at": timezone.now(),
                  "revoked_at": None},
    )
    request.session.set_expiry(settings.MOBILE_APP_SESSION_AGE)
    return device


def revoke_device(request, device_id) -> None:
    if not AppDevice.objects.filter(employee=request.employee, device_id=device_id).update(revoked_at=timezone.now()):
        raise NotFound()


@transaction.atomic
def change_password(request, current_password, new_password) -> None:
    """本人改密码：这台手机不掉线，这个账号别处的登录失效。"""
    # 和登录、停用账号一样，先锁员工再锁账号
    employee = Employee.objects.select_for_update(no_key=True).get(pk=request.employee.pk)
    user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
    if not user.check_password(current_password):
        raise ValidationError({"current_password": ["现在的密码不对"]})
    try:
        validate_password(new_password, user=user)
    except DjangoValidationError as exc:
        raise ValidationError({"new_password": exc.messages}) from exc
    user.set_password(new_password)
    user.save(update_fields=["password"])
    # 会换一个新的会话号，设备那一行跟着换
    session_key = request.session.session_key
    update_session_auth_hash(request, user)
    AppDevice.objects.filter(employee=employee, session_key=session_key).update(
        session_key=request.session.session_key)
    audit(request, employee, "ACCOUNT_PASSWORD_CHANGE", {}, {"password_changed": True}, "ACCESS_EMPLOYEE")
