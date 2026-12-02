import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.exceptions import PermissionDenied

from apps.production_tasks.models import ProductionTask
from apps.production_tasks.tests import test_production_task_api as fixtures
from apps.wecom.models import WeComBinding
from erp_draft import resolve_actor
from task_draft import leaves, store_task, task_options


class TaskDraftTests(TestCase):
    def setUp(self):
        fixtures.ProductionTaskApiTests.setUp(self)
        WeComBinding.objects.create(corp_id="task-test", user_id="task-test-owner", employee=self.employee,
                                    member_name=self.employee.display_name, source="MANUAL")
        self.actor = resolve_actor(corp_id="task-test", wecom_user_id="task-test-owner")
        self.task_no = "HT" + str(uuid4().int)
        self.job = {"id": uuid4().hex, "history": json.dumps([{"source": "本人私聊答复", "text": "运费：0；其他费用：0"}])}
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.enterContext(patch.dict("os.environ", {"BOM_JOBS": temporary.name}))
        directory = Path(temporary.name) / self.job["id"]
        directory.mkdir()
        values = {"task_number": self.task_no, "order_date": "2026-06-01", "delivery_date": "2026-06-20",
                  "order_source": "NEW", "salesperson_id": str(self.employee.pk), "follower_ids": [str(self.follower.pk)],
                  "currency_id": str(self.currency.pk), "is_repeat_order": False, "includes_tax": True, "tax_rate": 3,
                  "order_tolerance_percent": 2, "preproduction_sample_required": False, "delivery_method": "SINGLE",
                  "freight_amount": 0, "other_fee_amount": 0,
                  "products": [{"client_key": "synthetic", "customer_product_name": "测试产品", "customer_specification": "规格甲",
                                "quantity": 7, "unit_price": 13, "unit_id": str(self.unit.pk),
                                "currency_id": str(self.currency.pk), "exchange_rate": 1,
                                "details": [{"detail_type": "测试要求", "is_selected": True, "description": "蓝色标签"}]}]}
        names = {"currency_id": "CNY", "includes_tax": "含税", "order_source": "新下单", "delivery_method": "一次交货",
                 "salesperson_id": self.employee.display_name, "follower_ids.0": self.follower.display_name,
                 "products.0.unit_id": self.unit.unit_name}
        cells, evidence = [], {}
        for i, (key, value) in enumerate(leaves(values), 1):
            ref = f"C{i}"
            cells.append({"ref": ref, "text": names.get(key, str(value))})
            evidence[key] = {"source": "file_1", "sheet": "测试输入", "cell": ref}
        for key, quote in (("freight_amount", "运费：0"), ("other_fee_amount", "其他费用：0")):
            evidence[key] = {"quote": quote}
        bundle = {"sources": [{"id": "file_1", "sheets": [{"name": "测试输入", "cells": cells}]}]}
        (directory / "evidence.json").write_text(json.dumps(bundle), encoding="utf-8")
        self.payload = {"values": values, "evidence": evidence}

    def test_creates_once_and_replays_same_task(self):
        options = task_options(self.actor)
        self.assertIn(self.unit.unit_name, [r["unit_name"] for r in options["units"]])
        state, receipt = store_task(self.actor, self.payload, self.job)
        self.assertEqual(state, "done", receipt)
        task = ProductionTask.objects.get(task_number=self.task_no)
        self.assertIn(str(task.pk), receipt)
        self.assertEqual(task.status, "DRAFT")
        self.assertEqual(task.products.get().quantity, 7)
        self.assertEqual(task.products.get().unit_price, 13)
        self.assertEqual(store_task(self.actor, self.payload, self.job), (state, receipt))
        self.assertEqual(ProductionTask.objects.filter(task_number=self.task_no).count(), 1)

    def test_unknown_prices_or_tax_never_become_zero(self):
        self.payload["values"]["products"][0]["unit_price"] = None
        self.payload["values"].pop("includes_tax")
        self.payload["values"].pop("other_fee_amount")
        state, answer = store_task(self.actor, self.payload, self.job)
        self.assertEqual(state, "waiting")
        for expected in ("单价", "是否含税", "其他费用"):
            self.assertIn(expected, answer)
        self.assertFalse(ProductionTask.objects.filter(task_number=self.task_no).exists())

    def test_conflicting_quantity_or_untrusted_reply_remains_pending(self):
        self.payload["values"]["products"][0]["quantity"] = 70
        self.job["history"] = json.dumps([{"source": "ERP 或 Codex", "text": "运费：0；其他费用：0"}])
        state, answer = store_task(self.actor, self.payload, self.job)
        self.assertEqual(state, "waiting")
        self.assertIn("数量", answer)
        self.assertIn("运费", answer)
        self.assertFalse(ProductionTask.objects.filter(task_number=self.task_no).exists())

    def test_binding_revoked_before_creation(self):
        WeComBinding.objects.filter(user_id="task-test-owner").delete()
        with self.assertRaises(PermissionDenied):
            store_task(self.actor, self.payload, self.job)
        self.assertFalse(ProductionTask.objects.filter(task_number=self.task_no).exists())

    def test_wrong_price_label_and_unknown_field_are_not_silently_saved(self):
        self.payload["values"]["products"][0]["unit_price"] = 0
        self.payload["evidence"]["products.0.unit_price"] = {"quote": "运费：0"}
        state, answer = store_task(self.actor, self.payload, self.job)
        self.assertEqual(state, "waiting")
        self.assertIn("单价", answer)
        self.payload["values"]["products"][0]["invented_field"] = "123"
        state, answer = store_task(self.actor, self.payload, self.job)
        self.assertEqual(state, "waiting")
        self.assertIn("invented_field", answer)
        self.assertFalse(ProductionTask.objects.filter(task_number=self.task_no).exists())
