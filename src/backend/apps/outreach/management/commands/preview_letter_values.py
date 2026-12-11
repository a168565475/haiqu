import json

from django.core.management.base import BaseCommand, CommandError

from apps.outreach.generation.service import GenerationError, prepare_letter_values
from apps.outreach.models import LeadContact


class Command(BaseCommand):
    help = "给一个联系人试跑：研究摘要 + 填空 + 程序检查，打印结果（不生成草稿、不发信）。会调用当前配置的 AI。"

    def add_arguments(self, parser):
        parser.add_argument("email", help="联系人邮箱")
        parser.add_argument("--sender-name", default="Lily Chen")
        parser.add_argument("--force-research", action="store_true", help="不用缓存，重新研究")

    def handle(self, *args, **options):
        contact = LeadContact.objects.filter(email_normalized=options["email"].strip().lower(), archived_at__isnull=True).first()
        if contact is None:
            raise CommandError("找不到这个联系人。")
        try:
            result = prepare_letter_values(contact, sender_name=options["sender_name"], force_research=options["force_research"])
        except GenerationError as exc:
            raise CommandError(f"[{exc.code}] {exc}") from None
        summary = result.research.summary
        self.stdout.write(f"公司：{result.company.name}（证据 {len(result.evidence)} 条，研究{'复用缓存' if result.research_reused else '新生成'}，模型调用 {result.model_calls} 次）")
        self.stdout.write(f"研究摘要：{summary.get('summary_zh')}")
        self.stdout.write("品类：" + "; ".join(f"{p['name']} {p['evidence_ids']}" for p in summary.get("products", [])))
        self.stdout.write("需求：" + "; ".join(f"{n['need']} {n['evidence_ids']}" for n in summary.get("buyer_needs", [])))
        self.stdout.write(f"用哪个版本：{'标准版' if result.fill.variant == 'STANDARD' else '询问版'}{'（需要人工特别留意）' if result.fill.needs_attention else ''}")
        self.stdout.write("填空：" + json.dumps(result.values, ensure_ascii=False, indent=2))
        self.stdout.write("引用：" + json.dumps(result.fill.evidence, ensure_ascii=False))
        for line in result.fill.issues + result.warnings:
            self.stdout.write(f"  · {line}")
        if result.notes_zh:
            self.stdout.write(f"AI 说明：{result.notes_zh}")
