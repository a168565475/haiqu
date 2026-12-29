from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import NotFound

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
