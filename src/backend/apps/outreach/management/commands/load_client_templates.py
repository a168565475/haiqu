from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.outreach import templates as template_rules
from apps.outreach.client_templates import (
    CLIENT_DAY_OFFSETS, CLIENT_LETTERS, CLIENT_NAME, CLIENT_NOTES, CLIENT_VERSION,
)
from apps.outreach.generation.render import _source_hash
from apps.outreach.models import TemplateLetter, TemplateSet


class Command(BaseCommand):
    help = "导入客户 2026-12-16 的五封中英双语开发信，作为草稿（要在「开发信模板」里审定并启用）。已导入过就不动。"

    @transaction.atomic
    def handle(self, *args, **options):
        template_set, created = TemplateSet.objects.get_or_create(
            version=CLIENT_VERSION, defaults={"name": CLIENT_NAME, "day_offsets": CLIENT_DAY_OFFSETS, "notes": CLIENT_NOTES},
        )
        if created:
            for step, variant, subject, body, subject_zh, body_zh in CLIENT_LETTERS:
                letter = TemplateLetter(template_set=template_set, step_number=step, language_code="en", variant=variant,
                                        subject=subject, body=body, subject_zh=subject_zh, body_zh=body_zh)
                letter.zh_source_hash = _source_hash(letter)  # 中文对照用客户原文，不让 AI 重新翻译
                letter.save()
        issues = template_rules.check_template_set(template_set)
        if template_rules.has_errors(issues):
            raise CommandError("模板有错误：" + "；".join(i.message for i in issues if i.level == "error"))
        state = "使用中" if template_set.is_active else ("已审定" if template_set.approved_at else "草稿")
        self.stdout.write(f"{'已导入' if created else '已存在'}模板 {CLIENT_VERSION}：{template_set.letters.count()} 封，状态 {state}。")
