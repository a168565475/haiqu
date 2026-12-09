from django.conf import settings
from django.core.checks import Error, Warning, register

from .safety import ENVIRONMENTS


@register()
def outreach_settings_check(app_configs, **kwargs):
    messages = []
    env = getattr(settings, "OUTREACH_ENVIRONMENT", None)
    if env not in ENVIRONMENTS:
        messages.append(Error(
            f"OUTREACH_ENVIRONMENT 必须是 {ENVIRONMENTS} 之一，当前为 {env!r}。",
            id="outreach.E001",
        ))
    elif env != "production" and settings.OUTREACH_SEND_ENABLED:
        messages.append(Warning(
            "非生产环境打开了 OUTREACH_SEND_ENABLED；该开关在非生产环境不起作用，发信仍只允许到开发主机。",
            id="outreach.W001",
        ))
    if getattr(settings, "OUTREACH_LLM_PROVIDER", "") == "openai":
        missing = [name for name in ("OUTREACH_OPENAI_API_KEY", "OUTREACH_OPENAI_MODEL") if not getattr(settings, name, "")]
        if missing:
            messages.append(Error(f"OUTREACH_LLM_PROVIDER=openai 但没有配置 {', '.join(missing)}。", id="outreach.E002"))
    if env == "production":
        base = getattr(settings, "OUTREACH_PUBLIC_BASE_URL", "")
        if not base.startswith("https://") or "localhost" in base or "127.0.0.1" in base:
            messages.append(Warning(
                f"生产环境 OUTREACH_PUBLIC_BASE_URL 应为 https 正式域名，当前为 {base!r}；否则收件人打不开退订链接。",
                id="outreach.W003",
            ))
        fake = [name for name in ("OUTREACH_LLM_PROVIDER", "OUTREACH_KB_PROVIDER", "OUTREACH_MAIL_TRANSPORT")
                if getattr(settings, name) == "fake"]
        if fake:
            messages.append(Warning(
                f"生产环境仍在使用假实现：{', '.join(fake)}。获客功能启用前必须配置真实服务。",
                id="outreach.W002",
            ))
    return messages
