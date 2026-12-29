from django.apps import AppConfig


class MobileAppConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.mobile_app"
    verbose_name = "手机 App"

    def ready(self):
        from . import features  # noqa: F401  登记工作台入口和待办来源
