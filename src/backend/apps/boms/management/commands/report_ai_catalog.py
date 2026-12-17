"""输出 JSON 清单，不归档、不合并、不删除。"""
import json

from django.core.management.base import BaseCommand

from apps.boms.ai_origins import usage_report


class Command(BaseCommand):
    help = "输出 AI 新建的原料品名和选项清单，按现有草稿和已确认 BOM 分别统计使用份数。"

    def handle(self, **options):
        self.stdout.write(json.dumps(list(usage_report()), ensure_ascii=False, indent=2))
