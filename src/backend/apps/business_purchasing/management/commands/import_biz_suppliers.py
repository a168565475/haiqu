"""导入业务部的供应商名单（xlsx）。默认只检查，加 --execute 才写。"""
from django.core.management.base import BaseCommand

from apps.business_purchasing.supplier_import import execute, plan


class Command(BaseCommand):
    help = "导入业务采购的供应商名单（默认只预览）"

    def add_arguments(self, parser):
        parser.add_argument("--file", required=True)
        parser.add_argument("--names", help="把表里的简写对到全称的 JSON")
        parser.add_argument("--list", action="store_true", help="逐家列出")
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        result = plan(options["file"], options["names"])
        self.stdout.write(f"新增 {len(result['fresh'])} 家，已经有的 {len(result['existing'])} 家，表里重复 {len(result['repeated'])} 家")
        for title, key in (("已经有，不动", "existing"), ("表里重复，合成一家", "repeated"), ("名字不是全称", "not_full")):
            if result[key]:
                self.stdout.write(f"{title}：{'、'.join(result[key])}")
        if options["list"]:
            for row in result["fresh"]:
                self.stdout.write(f"  {row['full_name']}　简称 {row['short_name']}")
        if not options["execute"]:
            self.stdout.write("只是预览，没有写入。确认后加 --execute。")
            return
        execute(result)
        self.stdout.write("已写入。")
