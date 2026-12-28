"""已采购网布折成码。默认只出清单和指纹，不改任何数据。清单带真实单号，放 data/，不进 git。

执行要先备份，再带上清单给的指纹和经办人：
    convert_mesh_purchases_to_yards --apply --fingerprint <指纹> --operator <员工编号>
"""
import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.procurement.mesh_yard_conversion import ConversionStopped, build_plan, convert_purchases

COLUMNS = {"kind": "类别", "number": "单号", "task": "生产任务单号", "date": "日期", "status": "状态", "supplier": "供应商", "name": "品名",
           "specification": "规格", "meters": "原来（米）", "yards": "折算后（码）", "unit_price": "单价（不变）", "amount_before": "原金额",
           "amount_after": "新金额", "received_meters": "已收（米）", "payables": "几条应付", "problem": "要先处理的问题"}


class Command(BaseCommand):
    help = "列出按米记的网布采购和折成码以后的数量、金额。默认只读，--apply 才改。"

    def add_arguments(self, parser):
        parser.add_argument("--out", type=Path, help="把清单写成这个 csv 文件")
        parser.add_argument("--apply", action="store_true", help="按清单改数据")
        parser.add_argument("--fingerprint", default="", help="清单给出的指纹")
        parser.add_argument("--operator", default="", help="经办人的员工编号")

    def handle(self, *args, out=None, **options):
        if options["apply"]:
            if not options["fingerprint"] or not options["operator"]:
                raise CommandError("执行要同时给出指纹和经办人。")
            try:
                result = convert_purchases(fingerprint=options["fingerprint"], operator_code=options["operator"])
            except ConversionStopped as error:
                raise CommandError(f"没有改动任何数据。{error}") from error
            self.stdout.write("没有要改的了。" if result is None else json.dumps(result, ensure_ascii=False))
            return
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
            plan = build_plan()
        table = [list(COLUMNS.values()), *([row[key] for key in COLUMNS] for row in plan["rows"])]
        if out:
            with open(out, "w", newline="", encoding="utf-8-sig") as file:
                csv.writer(file).writerows(table)
        for row in table:
            self.stdout.write(" | ".join("" if value is None else str(value) for value in row))
        self.stdout.write(f"指纹 {plan['fingerprint']}\n只是出清单，没有改任何数据。")
