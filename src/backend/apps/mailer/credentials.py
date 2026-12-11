"""获客模块密钥加密（发件邮箱密码、AI 模型 API Key）。写法与 apps.wecom.credentials 一致，密钥独立：OUTREACH_MAILBOX_FERNET_KEYS。"""
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.views.decorators.debug import sensitive_variables


class CredentialError(Exception):
    code = "MAILBOX_ENCRYPTION_UNAVAILABLE"

    def __init__(self, message="发件邮箱加密配置不可用，请检查 OUTREACH_MAILBOX_FERNET_KEYS。"):
        super().__init__(message)


@sensitive_variables()
def _fernet():
    keys = getattr(settings, "OUTREACH_MAILBOX_FERNET_KEYS", [])
    if isinstance(keys, str):
        keys = [key.strip() for key in keys.split(",") if key.strip()]
    if not keys:
        raise CredentialError()
    try:
        return MultiFernet([Fernet(key.encode("ascii") if isinstance(key, str) else key) for key in keys])
    except (ValueError, TypeError, UnicodeError) as exc:
        raise CredentialError() from exc


@sensitive_variables()
def encrypt_password(plaintext: str) -> str:
    if not isinstance(plaintext, str) or not plaintext:
        raise CredentialError("密码不能为空。")
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


@sensitive_variables()
def decrypt_password(ciphertext: str) -> str:
    if not isinstance(ciphertext, str) or not ciphertext:
        raise CredentialError("邮箱未保存密码。")
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError) as exc:
        raise CredentialError() from exc
