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
        if "read_inbox" not in worker.registered_handlers():
            from .inbound.service import process_inbox

            worker.register_handler("read_inbox", process_inbox)
        if "changyou_events" not in worker.registered_handlers():
            from .changyou import process_events

            worker.register_handler("changyou_events", process_events)
