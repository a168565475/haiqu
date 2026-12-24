from django.apps import AppConfig
from django.conf import settings


class OutreachConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.outreach"
    verbose_name = "获客开发信"

    def ready(self):
        from django.db.models.signals import post_save

        from apps.mailer.models import Suppression
        from apps.mailer.signals import inbound_received, message_finished

        from . import replies, sequences

        from apps.mailer import quoting

        quoting.register_source("outreach_draft", sequences.sent_before)  # 跟进信附上之前发过的几封
        message_finished.connect(sequences.on_message_finished, dispatch_uid="outreach_sequence_message_finished")
        inbound_received.connect(replies.on_inbound_received, dispatch_uid="outreach_inbound_received")
        post_save.connect(sequences.on_suppression_saved, sender=Suppression, dispatch_uid="outreach_sequence_suppressed")

        from apps.mailer import worker

        from . import verification

        # 常驻时每种任务各开线程同时跑（见 apps.mailer.worker）；要等 AI 的开 2 个（搜索默认 4 个），多人同时用时不用一个等一个。

        if "verify_companies" not in worker.registered_handlers():
            worker.register_handler("verify_companies", verification.process_next, threads=2)
        if "generate_sequences" not in worker.registered_handlers():
            from . import generation_queue

            worker.register_handler("generate_sequences", generation_queue.process_next, threads=2)
        if "search_companies" not in worker.registered_handlers():
            from . import search

            worker.register_handler("search_companies", search.process_next, threads=settings.OUTREACH_SEARCH_THREADS)
        if "assistant" not in worker.registered_handlers():
            from .assistant import service as assistant

            worker.register_handler("assistant", assistant.process_next, threads=2)
        if "find_contacts" not in worker.registered_handlers():
            from . import finders

            worker.register_handler("find_contacts", finders.process_next)
        if "research_cards" not in worker.registered_handlers():
            from . import research_card

            worker.register_handler("research_cards", research_card.process_next)
        if "find_pains" not in worker.registered_handlers():
            from . import super_letters

            worker.register_handler("find_pains", super_letters.process_pains)
        if "weekly_report" not in worker.registered_handlers():
            from . import weekly

            worker.register_handler("weekly_report", weekly.process_next)
