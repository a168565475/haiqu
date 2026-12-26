"""旧写法清理。默认只试跑：出清单和指纹，不改任何数据。清单带真实品名，放 data/，不进 git。

执行要先备份，再带上试跑给的指纹、用户同意的批次和经办人：
    normalize_material_writing --apply --batches 1234678 --fingerprint <指纹> --operator <员工编号>
"""
import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.material_catalog.writing_cleanup import build_plan
from apps.material_catalog.writing_apply import CleanupStopped, apply_cleanup


COLUMNS = ("批次", "大类", "品名", "属性", "现在的写法", "改成", "说明", "用在几张 BOM", "几条采购", "几条库存", "其他记录")


def table_row(row):
    uses = {table: len(pks) for table, pks in row["uses"].items()}
    uses.pop("boms.BomLine", None)
    purchases = uses.pop("procurement.PurchaseOrderLine", 0)
    stock = uses.pop("inventory.PublicStockBalance", 0)
    return (row["batch"], row["category"], row["name"], row["field"], row["before"], row["after"] or "（去掉）", row["note"],
            row["boms"], purchases, stock, sum(uses.values()))


class Command(BaseCommand):
    help = "列出写法不规范和只差写法的属性选项，以及改了以后影响哪些单据。默认只读，--apply 才改。"

    def add_arguments(self, parser):
        parser.add_argument("--out", type=Path, help="把清单写到这个目录")

        parser.add_argument("--apply", action="store_true", help="按试跑的清单改数据")
        parser.add_argument("--batches", default="", help="用户同意的批次，例如 1234678")
        parser.add_argument("--fingerprint", default="", help="试跑给出的指纹")
        parser.add_argument("--operator", default="", help="经办人的员工编号")

    def handle(self, *args, out=None, **options):
        if options["apply"]:
            return self.apply(options)
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
            plan = build_plan()
        if out:
            out.mkdir(parents=True, exist_ok=True)
            (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
            with open(out / "清单.csv", "w", newline="", encoding="utf-8-sig") as file:
                csv.writer(file).writerows([COLUMNS, *map(table_row, plan["rows"])])
        batches = {}
        for row in plan["rows"]:
            batches[row["batch"]] = batches.get(row["batch"], 0) + 1
        for batch, count in sorted(batches.items()):
            self.stdout.write(f"{batch}：{count}")
        for name, found in plan["clashes"].items():
            self.stdout.write(f"冲突检查 {name}：{len(found)}")
        self.stdout.write(f"指纹 {plan['fingerprint']}\n只是试跑，没有改任何数据。")

    def apply(self, options):
        batches = options["batches"]
        if not batches or set(batches) - set("12345678") or not options["fingerprint"] or not options["operator"]:
            raise CommandError("执行要同时给出批次、指纹和经办人。")
        try:
            result = apply_cleanup(batches=batches, fingerprint=options["fingerprint"], operator_code=options["operator"])
        except CleanupStopped as error:
            raise CommandError(f"没有改动任何数据。{error}") from error
        self.stdout.write("没有要改的了。" if result is None else json.dumps(result, ensure_ascii=False, indent=1))
