from django.apps import AppConfig


class MailerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.mailer"
    verbose_name = "获客邮件收发"

    def ready(self):
        from . import checks  # noqa: F401  注册系统检查
        from . import queue, worker

        if "send_queue" not in worker.registered_handlers():
            worker.register_handler("send_queue", queue.process_next)
