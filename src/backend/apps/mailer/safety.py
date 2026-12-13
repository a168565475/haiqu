"""外发安全闸门：所有发信必须先经过 ``check_outbound_allowed``。

规则：
- 非生产环境（development / test）只允许连接 ``OUTREACH_DEV_SMTP_HOSTS`` 里的主机
  （本机 Mailpit 等），与开关无关；
- 非生产环境做真实邮箱测试时，可以连 ``OUTREACH_DEV_REAL_SMTP_HOSTS`` 里的真实服务器，
  但收件人必须在 ``OUTREACH_TEST_RECIPIENTS`` 白名单里（完整地址，不按域名放行）；
- 生产环境必须显式打开 ``OUTREACH_SEND_ENABLED`` 才能发信。
"""
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

ENVIRONMENTS = ("development", "test", "production")


class OutboundBlocked(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def outreach_environment() -> str:
    env = settings.OUTREACH_ENVIRONMENT
    if env not in ENVIRONMENTS:
        raise ImproperlyConfigured(f"OUTREACH_ENVIRONMENT 必须是 {ENVIRONMENTS} 之一，当前为 {env!r}。")
    return env


def _lower_set(values) -> set[str]:
    return {item.strip().lower() for item in values if item and item.strip()}


def check_outbound_allowed(smtp_host: str, security: str = "", to_address: str = "") -> None:
    host = (smtp_host or "").strip().lower()
    if outreach_environment() != "production":
        allowed = _lower_set(settings.OUTREACH_DEV_SMTP_HOSTS)
        if host in _lower_set(settings.OUTREACH_DEV_REAL_SMTP_HOSTS):
            recipient = (to_address or "").strip().lower()
            if recipient not in _lower_set(settings.OUTREACH_TEST_RECIPIENTS):
                raise OutboundBlocked(
                    "TEST_RECIPIENT_NOT_ALLOWED",
                    f"非生产环境连真实邮件服务器时只能发给测试收件白名单，拒绝发给 {recipient or '（空）'}。",
                )
            if security == "NONE":
                raise OutboundBlocked("INSECURE_SMTP", "真实邮件服务器不允许不加密的 SMTP 连接。")
            return
        if host not in allowed:
            raise OutboundBlocked(
                "DEV_SMTP_HOST_NOT_ALLOWED",
                f"非生产环境只能发到 {sorted(allowed)}，拒绝连接 {host!r}。",
            )
        return
    if security == "NONE":
        raise OutboundBlocked("INSECURE_SMTP", "生产环境不允许不加密的 SMTP 连接。")
    if not settings.OUTREACH_SEND_ENABLED:
        raise OutboundBlocked("SEND_DISABLED", "生产环境外发开关 OUTREACH_SEND_ENABLED 未打开。")


def check_inbound_allowed(imap_host: str, security: str = "") -> None:
    """收信闸门：非生产环境只能连本机测试 IMAP 服务器（OUTREACH_DEV_IMAP_HOSTS）；生产环境必须加密。收信只读，不需要外发开关。"""
    host = (imap_host or "").strip().lower()
    if outreach_environment() != "production":
        allowed = _lower_set(settings.OUTREACH_DEV_IMAP_HOSTS) | _lower_set(settings.OUTREACH_DEV_REAL_IMAP_HOSTS)
        if host not in allowed:
            raise OutboundBlocked("DEV_IMAP_HOST_NOT_ALLOWED", f"非生产环境只能连 {sorted(allowed)} 收信，拒绝连接 {host!r}。")
        return
    if security == "NONE":
        raise OutboundBlocked("INSECURE_IMAP", "生产环境不允许不加密的 IMAP 连接。")

