"""给还在待审核、还没有译文的开发信补上对方国家语言的译文（上线翻译功能前生成的那些）。默认只列出，加 --apply 才翻。"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.ai_gateway.registry import get_llm_client
from apps.outreach import sequences
from apps.outreach.generation import localize
from apps.outreach.models import Sequence, SequenceStatus


class Command(BaseCommand):
    help = "给待审核、没有译文的开发信补翻译"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, apply=False, **options):
        todo = []
        for sequence in Sequence.objects.filter(status=SequenceStatus.PENDING_REVIEW, local_language="").select_related("contact__company"):
            language = localize.sequence_language(sequence.contact, sequence.language_code)
            if language:
                todo.append((sequence, language))
        self.stdout.write(f"要翻译 {len(todo)} 组：" + "、".join(sorted({localize.language_name(lang) for _, lang in todo})))
        if not apply:
            return
        llm = get_llm_client()
        done = 0
        for sequence, _ in todo:
            with transaction.atomic():
                sequence = sequences._locked(sequence, SequenceStatus.PENDING_REVIEW)  # noqa: SLF001
                sequence = sequences.translate(sequence, llm)
            done += bool(sequence.local_language)
            self.stdout.write(f"  {sequence.contact.company.name}: {sequence.local_language or '没翻成，发英文'}")
        self.stdout.write(f"翻好 {done} / {len(todo)} 组")
