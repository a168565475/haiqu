from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.outreach import services, templates as template_rules
from apps.outreach.models import TemplateLetter, TemplateSet
from apps.outreach.sample_templates import (
    SAMPLE_DAY_OFFSETS, SAMPLE_EMPHASIS, SAMPLE_LETTERS, SAMPLE_NAME, SAMPLE_NOTES, SAMPLE_VERSION,
)


class Command(BaseCommand):
    help = "导入示例开发信模板（英文，开发测试用）。正式环境拒绝执行。"

    def add_arguments(self, parser):
        parser.add_argument("--activate", action="store_true", help="同时审定并启用（只用于本机测试）")

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.OUTREACH_ENVIRONMENT == "production":
            raise CommandError("正式环境不能导入示例模板。")
        template_set, created = TemplateSet.objects.get_or_create(
            version=SAMPLE_VERSION,
            defaults={"name": SAMPLE_NAME, "day_offsets": SAMPLE_DAY_OFFSETS, "notes": SAMPLE_NOTES, "is_sample": True},
        )
        if created:
            for step, variant, subject, body in SAMPLE_LETTERS:
                TemplateLetter.objects.create(template_set=template_set, step_number=step, language_code="en",
                                              variant=variant, subject=subject, body=body,
                                              emphasis=SAMPLE_EMPHASIS.get((step, variant), []))
        issues = template_rules.check_template_set(template_set)
        if template_rules.has_errors(issues):
            raise CommandError("示例模板有错误：" + "；".join(i.message for i in issues if i.level == "error"))
        if options["activate"]:
            if not template_set.approved_at:
                services.approve_template_set(template_set=template_set, actor_employee=None)
            services.activate_template_set(template_set=template_set)
        template_set.refresh_from_db()
        state = "使用中" if template_set.is_active else ("已审定" if template_set.approved_at else "草稿")
        self.stdout.write(f"{'已导入' if created else '已存在'}示例模板 {SAMPLE_VERSION}：{template_set.letters.count()} 封，状态 {state}。")
