"""旧写法清理。默认只试跑：出清单和指纹，不改任何数据。清单带真实品名，放 data/，不进 git。"""
import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from apps.material_catalog.writing_cleanup import build_plan


COLUMNS = ("批次", "大类", "品名", "属性", "现在的写法", "改成", "说明", "用在几张 BOM", "几条采购", "几条库存", "其他记录")


def table_row(row):
    uses = {table: len(pks) for table, pks in row["uses"].items()}
    uses.pop("boms.BomLine", None)
    purchases = uses.pop("procurement.PurchaseOrderLine", 0)
    stock = uses.pop("inventory.PublicStockBalance", 0)
    return (row["batch"], row["category"], row["name"], row["field"], row["before"], row["after"], row["note"],
            row["boms"], purchases, stock, sum(uses.values()))


class Command(BaseCommand):
    help = "列出写法不规范和只差写法的属性选项，以及改了以后影响哪些单据。只读。"

    def add_arguments(self, parser):
        parser.add_argument("--out", type=Path, help="把清单写到这个目录")

    def handle(self, *args, out=None, **options):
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
