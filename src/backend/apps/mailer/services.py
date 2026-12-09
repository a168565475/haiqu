"""发信设置、发件地址的修改（事务 + 版本检查由调用方的 ETag 保证）。"""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from rest_framework.exceptions import ValidationError

from .models import Mailbox, SendSettings


@transaction.atomic
def update_send_settings(*, data: dict) -> SendSettings:
    config = SendSettings.objects.select_for_update().get(pk=SendSettings.load().pk)
    for field, value in data.items():
        setattr(config, field, value)
    if config.window_start_hour >= config.window_end_hour:
        raise ValidationError({"window_end_hour": ["结束时间必须晚于开始时间。"]})
    if config.min_gap_seconds > config.max_gap_seconds:
        raise ValidationError({"max_gap_seconds": ["最大间隔不能小于最小间隔。"]})
    try:
        ZoneInfo(config.fallback_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError({"fallback_timezone": ["时区名称无效，例如 Europe/Berlin。"]}) from None
    config.save()
    return config


@transaction.atomic
def update_mailbox(*, mailbox: Mailbox, data: dict) -> Mailbox:
    mailbox = Mailbox.objects.select_for_update().get(pk=mailbox.pk)
    for field, value in data.items():
        setattr(mailbox, field, value)
    mailbox.save()
    return mailbox
