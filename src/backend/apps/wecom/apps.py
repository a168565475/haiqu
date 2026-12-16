from django.apps import AppConfig


class WecomConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.wecom"
    verbose_name = "企业微信"

    def ready(self):
        from apps.outreach.models import InboundLink
        from apps.outreach.signals import customer_replied
        from .outreach_notifications import register_customer_reply

        customer_replied.connect(
            register_customer_reply, sender=InboundLink, dispatch_uid="wecom.outreach.customer_replied",
        )
