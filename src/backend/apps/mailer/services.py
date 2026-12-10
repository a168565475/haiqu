"""发信设置、发件地址的修改（事务 + 版本检查由调用方的 ETag 保证）。"""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from rest_framework.exceptions import ValidationError

from .credentials import encrypt_password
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
def create_mailbox(*, data: dict, owner_employee=None) -> Mailbox:
    data = dict(data)
    password = data.pop("password")
    data["username"] = (data.get("username") or "").strip() or data["email_address"]
    mailbox = Mailbox(**data, owner_employee=owner_employee, is_active=False,
                      imap_enabled=bool(data.get("imap_host")), password_ciphertext=encrypt_password(password))
    mailbox.save()
    return mailbox


@transaction.atomic
def update_mailbox(*, mailbox: Mailbox, data: dict) -> Mailbox:
    mailbox = Mailbox.objects.select_for_update().get(pk=mailbox.pk)
    imap_changed = any(name in data and data[name] != getattr(mailbox, name) for name in ("imap_host", "imap_port", "imap_security"))
    data = dict(data)
    if "password" in data:
        mailbox.password_ciphertext = encrypt_password(data.pop("password"))
    if "username" in data and not data["username"].strip():
        data["username"] = mailbox.email_address
    if data.pop("resume", False):
        mailbox.paused_at, mailbox.pause_reason = None, ""
    for field, value in data.items():
        setattr(mailbox, field, value)
    if mailbox.imap_enabled and not mailbox.imap_host:
        raise ValidationError({"imap_host": ["打开收信前请先填收信服务器（IMAP）地址。"]})
    if imap_changed or data.get("imap_enabled"):
        mailbox.imap_next_check_at = None  # 马上读一次
        mailbox.imap_error_code = mailbox.imap_error_detail = ""
    mailbox.save()
    return mailbox
