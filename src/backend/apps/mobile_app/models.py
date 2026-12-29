from django.db import models

from apps.core.models import UUIDPrimaryKeyModel


class DevicePlatform(models.TextChoices):
    ANDROID = "ANDROID", "安卓"
    IOS = "IOS", "苹果"


class AppDevice(UUIDPrimaryKeyModel):
    """装了 App 的手机。每次打开 App 登记一次，退出登录时作废。"""

    employee = models.ForeignKey("organizations.Employee", on_delete=models.CASCADE, related_name="app_devices")
    device_id = models.CharField(max_length=64)
    platform = models.CharField(max_length=10, choices=DevicePlatform.choices)
    model = models.CharField(max_length=80, blank=True)
    app_version = models.CharField(max_length=20)
    push_token = models.CharField(max_length=255, blank=True)
    session_key = models.CharField(max_length=40, blank=True)
    last_seen_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_device"
        verbose_name = "手机 App 登记"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["employee", "device_id"], name="app_device_employee_device_unique"),
        ]
