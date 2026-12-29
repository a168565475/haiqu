"""从本机 JSON 文件导入购货单位、合同条款和常用内容。条款原文不进代码库。默认只检查，加 --execute 才写。"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.business_purchasing.api.serializers import PhraseSerializer
from apps.business_purchasing.models import BizPhrase, BuyerCompany
from apps.business_purchasing.settings_services import clean_content, save_template


class Command(BaseCommand):
    help = "导入业务采购的购货单位和合同条款（默认只预览）"

    def add_arguments(self, parser):
        parser.add_argument("--file", required=True)
        parser.add_argument("--execute", action="store_true")

    @transaction.atomic
    def handle(self, *args, file, execute, **options):
        try:
            data = json.loads(Path(file).read_text(encoding="utf-8"))
            content = clean_content(data["content"])
        except (OSError, ValueError, KeyError) as exc:
            raise CommandError(f"文件读不了：{exc}") from exc
        except ValidationError as exc:
            raise CommandError(str(exc.detail)) from exc
        checked = PhraseSerializer(data=data.get("phrases", []), many=True)
        if not checked.is_valid():
            raise CommandError(f"常用内容不对：{[row for row in checked.errors if row][:3]}")
        have = set(BizPhrase.objects.values_list("kind", "label", "text"))
        phrases = [BizPhrase(**row, used_count=raw.get("used_count", 0)) for row, raw in zip(checked.validated_data, data.get("phrases", []))
                   if (row["kind"], row["label"], row["text"]) not in have]
        existing = set(BuyerCompany.objects.values_list("full_name", flat=True))
        fresh = [row for row in data.get("buyers", []) if row["full_name"] not in existing]
        self.stdout.write(f"条款 {len(content['clauses'])} 条，新的购货单位 {len(fresh)} 家，新的常用内容 {len(phrases)} 条")
        if not execute:
            self.stdout.write("只是预览，没有写入。确认后加 --execute。")
            return
        for row in fresh:
            BuyerCompany.objects.create(**{name: row.get(name, "") for name in ("full_name", "short_name", "return_address")})
        BizPhrase.objects.bulk_create(phrases, ignore_conflicts=True)
        version = save_template(content, None)
        self.stdout.write(f"已写入，条款现在是第 {version.version_number} 版")
