"""把一台机器上已经配好的获客设置搬到另一台（开发机 → 正式服务器），不用在页面上重填。

搬的内容：AI 模型设置和全部 OpenAI Key、全球猎手渠道（含 Hunter / Snov 密钥）和搜索设置、发信设置、发件邮箱（含授权码）。
密钥怎么走：导出时用本机密钥解开，再用一把一次性的「搬家密钥」加密写进文件；搬家密钥另存一个文件。
导入时用搬家密钥解开，再用服务器自己的 OUTREACH_MAILBOX_FERNET_KEYS 加密入库。全程不打印任何密钥或授权码。
两个文件分开传、用完删掉。

导入规则：
- AI 设置、搜索设置、发信设置：整份覆盖。
- OpenAI Key：按名称对，有就更新，没有就新建。
- 渠道：按代号对（内置渠道服务器上本来就有），没有就新建。
- 发件邮箱：服务器上已有的地址不动；新导入的发信、收信都先关着（旧 CRM 停发后再在页面打开）。
  负责人按员工编号对上；对不上的用 --map 邮箱=员工编号 指定，否则先不设负责人。测试地址（.test 等）不搬。
"""
import json
import os
from datetime import datetime, timezone as dt_timezone

from cryptography.fernet import Fernet, InvalidToken
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from apps.ai_gateway.models import AIKey, AIModule, AISettings
from apps.mailer.credentials import decrypt_password, encrypt_password
from apps.mailer.models import Mailbox, SendSettings
from apps.organizations.models import Employee

from .models import SearchChannel, SearchSettings

FORMAT = "outreach-config-1"
TEST_SUFFIXES = (".test", ".example", ".invalid", ".localhost")
SKIP = {"id", "created_at", "updated_at", "singleton"}
# 运行状态，不搬
STATE = {
    AIKey: {"last_used_at", "last_error_code", "last_error_at", "api_key_encrypted"},
    SearchChannel: {"paused_at", "pause_reason", "last_ok_at", "last_error_at", "last_error", "api_credentials"},
    Mailbox: {"imap_last_uid", "imap_uidvalidity", "imap_checked_at", "imap_next_check_at", "imap_error_code",
              "imap_error_detail", "next_send_at", "paused_at", "pause_reason", "password_ciphertext"},
}
SECRET_FIELD = {AIKey: "api_key_encrypted", SearchChannel: "api_credentials", Mailbox: "password_ciphertext"}


class TransferError(Exception):
    pass


def _fields(model):
    skip = SKIP | STATE.get(model, set())
    return [f for f in model._meta.concrete_fields if f.name not in skip and not f.is_relation]


def _row(obj) -> dict:
    return {f.name: f.value_from_object(obj) for f in _fields(type(obj))}


def _code(employee) -> str:
    return employee.employee_code if employee else ""


@sensitive_variables()
def _wrap(box: Fernet, ciphertext: str) -> str:
    return box.encrypt(decrypt_password(ciphertext).encode()).decode() if ciphertext else ""


@sensitive_variables()
def _unwrap(box: Fernet, token: str) -> str:
    if not token:
        return ""
    try:
        return encrypt_password(box.decrypt(token.encode()).decode())
    except InvalidToken as exc:
        raise TransferError("搬家密钥和文件对不上。") from exc


def is_test_address(email: str) -> bool:
    return email.lower().rstrip(".").endswith(TEST_SUFFIXES)


@sensitive_variables()
def export(output: str, key_output: str) -> dict:
    """写两个文件（权限 600）；返回只有名称和数量的摘要。"""
    for path in (output, key_output):
        if os.path.exists(path):
            raise TransferError(f"{path} 已存在，不覆盖。")
    key = Fernet.generate_key()
    box = Fernet(key)
    search = SearchSettings.load()
    data = {
        "format": FORMAT, "exported_at": datetime.now(dt_timezone.utc).isoformat(),
        "ai_settings": _row(AISettings.load()),
        "ai_keys": [{**_row(k), "secret": _wrap(box, k.api_key_encrypted)} for k in AIKey.objects.filter(module=AIModule.OUTREACH).order_by("priority", "name")],
        "channels": [{**_row(c), "secret": _wrap(box, c.api_credentials)} for c in SearchChannel.objects.order_by("sort_order")],
        "search_settings": {**_row(search), "owner": _code(search.owner_employee)},
        "send_settings": _row(SendSettings.load()),
        "mailboxes": [{**_row(m), "owner": _code(m.owner_employee), "secret": _wrap(box, m.password_ciphertext)}
                      for m in Mailbox.objects.select_related("owner_employee").order_by("email_address")
                      if not is_test_address(m.email_address)],
    }
    for path, content in ((output, json.dumps(data, cls=DjangoJSONEncoder, ensure_ascii=False, indent=1)),
                          (key_output, key.decode())):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
    return summary(data)


def summary(data: dict) -> dict:
    return {
        "ai_model": data["ai_settings"].get("openai_model", ""),
        "ai_keys": [f"{k['name']}（…{k.get('api_key_hint', '')}）" for k in data["ai_keys"]],
        "channels_with_key": [c["code"] for c in data["channels"] if c.get("secret")],
        "channels_enabled": [c["code"] for c in data["channels"] if c.get("is_enabled")],
        "mailboxes": [f"{m['email_address']}（负责人 {m.get('owner') or '无'}，{'有' if m.get('secret') else '没有'}授权码）"
                      for m in data["mailboxes"]],
    }


def _assign(obj, row: dict):
    for f in _fields(type(obj)):
        if f.name in row:
            setattr(obj, f.name, f.to_python(row[f.name]))


def _employee(code: str):
    return Employee.objects.filter(employee_code=code).first() if code else None


@sensitive_variables()
def import_config(path: str, key_path: str, *, mapping: dict[str, str] | None = None, apply: bool = False) -> list[str]:
    """返回逐项说明（没有密钥）。apply=False 只预览，不写。"""
    mapping = {k.strip().lower(): v.strip() for k, v in (mapping or {}).items()}
    with open(key_path, encoding="utf-8") as handle:
        box = Fernet(handle.read().strip().encode())
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if data.get("format") != FORMAT:
        raise TransferError("文件格式不对。")
    lines = []
    with transaction.atomic():
        settings_obj = AISettings.load()
        _assign(settings_obj, data["ai_settings"])
        settings_obj.save()
        lines.append(f"AI 模型设置：覆盖（型号 {settings_obj.openai_model or '—'}）")

        for row in data["ai_keys"]:
            key = AIKey.objects.filter(module=AIModule.OUTREACH, name=row["name"]).first()  # 企业智能体自己的 Key 不搬也不改
            action = "更新" if key else "新建"
            key = key or AIKey()
            _assign(key, row)
            key.api_key_encrypted = _unwrap(box, row["secret"])
            key.save()
            lines.append(f"OpenAI Key「{row['name']}」…{row.get('api_key_hint', '')}：{action}")

        for row in data["channels"]:
            channel = SearchChannel.objects.filter(code=row["code"]).first()
            action = "更新" if channel else "新建"
            channel = channel or SearchChannel()
            _assign(channel, row)
            if row.get("secret"):
                channel.api_credentials = _unwrap(box, row["secret"])
            channel.paused_at, channel.pause_reason = None, ""
            channel.save()
            lines.append(f"渠道 {row['code']}：{action}，{'启用' if row.get('is_enabled') else '停用'}"
                         f"{'，带密钥' if row.get('secret') else ''}")

        if data.get("search_settings"):
            search = SearchSettings.load()
            _assign(search, data["search_settings"])
            owner = _employee(data["search_settings"].get("owner", ""))
            search.owner_employee = owner
            search.save()
            lines.append(f"搜索设置：覆盖（自动搜索负责人 {owner.employee_code if owner else '无，需在页面指定'}）")

        send = SendSettings.load()
        _assign(send, data["send_settings"])
        send.save()
        lines.append("发信设置：覆盖")

        for row in data["mailboxes"]:
            email = row["email_address"].lower()
            if Mailbox.objects.filter(email_address__iexact=email).exists():
                lines.append(f"邮箱 {email}：服务器上已有，不动")
                continue
            code = mapping.get(email) or row.get("owner", "")
            owner = _employee(code)
            box_obj = Mailbox()
            _assign(box_obj, row)
            box_obj.password_ciphertext = _unwrap(box, row["secret"])
            box_obj.owner_employee = owner
            box_obj.is_active = box_obj.imap_enabled = False
            box_obj.save()
            lines.append(f"邮箱 {email}：新建（发信、收信先关着），负责人 "
                         f"{owner.employee_code if owner else f'对不上（{code or "无"}），用 --map {email}=员工编号 指定或页面里改'}")
        if not apply:
            transaction.set_rollback(True)
    return lines
