import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.daily_numbering import next_daily_business_number
from apps.finance.opening_adjustment_models import OpeningBalancePayable
from apps.finance.payable_cut_off import close_covered_payables, counted_records, pending_payables
from apps.organizations.models import Employee
from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier

ZERO = Decimal("0.00")


class Command(BaseCommand):
    help = "按核准的期初切账清单（CSV/JSON）预检或幂等导入期初欠款/期初预付（默认只读预检，需 --apply 写入）。"

    def add_arguments(self, parser):
        parser.add_argument("input_path", help="核准的期初清单路径（.csv 或 .json）")
        parser.add_argument("--cut-off-date", required=True, help="切账基准日 YYYY-MM-DD（例如 2026-12-31）")
        parser.add_argument("--operator-code", required=True, help="经办员工工号（organizations.Employee.employee_code）")
        parser.add_argument("--apply", action="store_true", help="真正写入数据库（默认仅只读预检）")

    def _load_rows(self, path: Path):
        if not path.exists():
            raise CommandError(f"文件不存在：{path}")
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise CommandError("JSON 清单顶层必须为数组。")
            return data
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def handle(self, *args, **options):
        try:
            cut_off = date.fromisoformat(options["cut_off_date"])
        except ValueError as exc:
            raise CommandError(f"切账日期格式无效：{options['cut_off_date']}") from exc
        agreed = settings.FINANCE_PAYABLE_CUT_OFF_DATE
        if agreed and cut_off != agreed:
            raise CommandError(f"切账日须为 {agreed}，与系统设置一致。")

        operator = Employee.objects.filter(employee_code=options["operator_code"]).first()
        if operator is None:
            raise CommandError(f"未找到员工工号：{options['operator_code']}")

        raw_rows = self._load_rows(Path(options["input_path"]))
        if not raw_rows:
            raise CommandError("清单为空，未执行任何操作。")

        plan = []
        total_payable = ZERO
        total_prepayment = ZERO
        skipped_existing = 0
        listed = {}

        for idx, row in enumerate(raw_rows, start=1):
            party_type = (row.get("party_type") or "").strip().upper()
            party_number = (row.get("party_number") or "").strip()
            source_code = (row.get("source_code") or "").strip()
            note = (row.get("note") or "").strip()
            try:
                balance = Decimal(str(row.get("balance", "0")).strip()).quantize(Decimal("0.01"))
            except Exception as exc:
                raise CommandError(f"第 {idx} 行余额无效：{row.get('balance')}") from exc
            if balance == ZERO:
                continue

            if party_type == "SUPPLIER":
                party = Supplier.objects.filter(supplier_number=party_number).first()
                if party is None:
                    raise CommandError(f"第 {idx} 行未找到材料供应商编号：{party_number}")
                supplier, factory, party_name = party, None, party.supplier_name
            elif party_type == "FACTORY":
                party = OutsourcingFactory.objects.filter(factory_number=party_number).first()
                if party is None:
                    raise CommandError(f"第 {idx} 行未找到加工厂编号：{party_number}")
                supplier, factory, party_name = None, party, party.name
            else:
                raise CommandError(f"第 {idx} 行 party_type 须为 SUPPLIER 或 FACTORY：{party_type}")

            if party.pk in listed:
                raise CommandError(f"第 {idx} 行 {party_name} 与第 {listed[party.pk]} 行重复，一户只能一笔，请先合并。")
            listed[party.pk] = idx

            direction = OpeningBalancePayable.Direction.PAYABLE if balance > ZERO else OpeningBalancePayable.Direction.PREPAYMENT
            amount = abs(balance)
            if direction == OpeningBalancePayable.Direction.PAYABLE:
                total_payable += amount
            else:
                total_prepayment += amount

            exists_filter = {
                "cut_off_date": cut_off,
                "direction": direction,
                "status": OpeningBalancePayable.Status.ACTIVE,
                "supplier": supplier,
                "factory": factory,
            }
            existing = OpeningBalancePayable.objects.filter(**exists_filter).first()
            if existing is not None:
                if existing.amount != amount:
                    raise CommandError(
                        f"第 {idx} 行 {party_name} 在 {cut_off} 已有有效期初 {existing.number}（金额 {existing.amount} != {amount}），请先核对。",
                    )
                skipped_existing += 1
                continue

            plan.append({
                "supplier": supplier,
                "factory": factory,
                "party_name": party_name,
                "direction": direction,
                "amount": amount,
                "source_code": source_code,
                "note": note,
            })

        net_total = total_payable - total_prepayment
        self.stdout.write(
            f"切账日: {cut_off} | 清单非零家数: {len(plan) + skipped_existing} | 拟新增: {len(plan)} | 已存在跳过: {skipped_existing}"
        )
        self.stdout.write(
            f"期初欠款合计: {total_payable:.2f} 元 | 期初预付合计: {total_prepayment:.2f} 元 | 净额合计: {net_total:.2f} 元"
        )

        counted = counted_records(cut_off)
        closable, incomplete = pending_payables(cut_off)
        for kind, number, name, day, amount in counted:
            self.stdout.write(self.style.ERROR(f"会重复计算: {day} {kind} {number} {name} {amount:.2f} 元"))
        for payable in closable:
            self.stdout.write(f"计入期初后归档: {payable.material_inbound.inbound_date} {payable.number} {payable.supplier_name_snapshot}")
        for payable in incomplete:
            self.stdout.write(f"切账日未到齐或待核实的套餐，保留待核对: {payable.material_inbound.inbound_date} {payable.number} {payable.supplier_name_snapshot}")

        if not options["apply"]:
            self.stdout.write(self.style.WARNING("当前为只读预检模式，未写入任何数据。确认无误后请加 --apply 执行。"))
            return

        if counted:
            raise CommandError(f"切账日及以前已有 {len(counted)} 笔往来记在 ERP，再导期初会重复计算，请先核对，未写入任何数据。")

        with transaction.atomic():
            created = 0
            for item in plan:
                OpeningBalancePayable.objects.create(
                    number=next_daily_business_number("OPENING_PAYABLE", cut_off),
                    supplier=item["supplier"],
                    factory=item["factory"],
                    party_name=item["party_name"],
                    direction=item["direction"],
                    cut_off_date=cut_off,
                    amount=item["amount"],
                    source_code=item["source_code"],
                    note=item["note"],
                    recorded_by=operator,
                    recorded_by_name=operator.display_name,
                )
                created += 1
            closed = close_covered_payables(cut_off, operator)
        self.stdout.write(self.style.SUCCESS(f"已完成期初切账写入：新增 {created} 条，跳过已存在 {skipped_existing} 条，归档切账日及以前的待核对应付 {closed} 张。"))
