import hashlib
import json
import uuid
from decimal import Decimal

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.inventory.models import MaterialStockBalance, MaterialStockMovement, PublicStockBalance, PublicStockMovement, WarehouseZone
from apps.inventory.pipe_stock_services import credit_pipe_inbound
from apps.inventory.public_stock_services import credit_public_stock, debit_public_stock

from ..models import MaterialIssue, MaterialIssueLine, MaterialReturn
from . import test_catalog_issue_api as catalog_fixtures
from .test_public_issue_services import PublicIssueFixture
from .test_stock_limited_issue import OrdinaryStockFixture


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True)
class MaterialReturnRegistrationTests(ScopedActorMixin, PublicIssueFixture, APITestCase):
    root = "/api/v1/material-returns/"

    def setUp(self):
        super().setUp()
        self.raw = self.submit(self.create("12"))
        self.semi = self.submit(self.create("20", semi=True))
        self.client.force_authenticate(self.reviewer_user)

    def candidates(self):
        response = self.client.get(self.root + "candidates/", {"task_id": self.task.pk})
        self.assertEqual(response.status_code, 200, response.data)
        return {row["source_id"]: row for row in response.data["data"]}, response["ETag"]

    def registration(self, issue, zone, quantity):
        return {"source_id": str(issue.lines.get().pk), "quantity": quantity, "zone_id": str(zone.pk)}

    def payload(self, *lines):
        return {"task_id": str(self.task.pk), "request_id": str(uuid.uuid4()), "lines": list(lines)}

    def post(self, payload, etag):
        return self.client.post(self.root, payload, format="json", HTTP_IF_MATCH=etag)

    def drain(self, balance):
        return debit_public_stock(balance_id=balance.pk, quantity=balance.quantity, source_type="TEST_ISSUE",
            source_id=uuid.uuid4(), source_line_id=uuid.uuid4(), actor_employee=self.employee)

    def test_pending_only_task_lists_raw_and_semi_and_receives_above_both_requests(self):
        tasks = self.client.get(self.root + "tasks/", {"search": self.task.task_number})
        self.assertEqual(tasks.status_code, 200, tasks.data)
        self.assertEqual(tasks.data["data"], [{"id": str(self.task.pk), "task_number": self.task.task_number}])
        raw = self.registration(self.raw, self.zone, "15")
        semi = self.registration(self.semi, self.semi_zone, "25")
        rows, etag = self.candidates()
        self.assertCountEqual(rows, [raw["source_id"], semi["source_id"]])
        for item, zone, section in ((raw, self.zone, "PROFILE"), (semi, self.semi_zone, "SEMI")):
            row = rows[item["source_id"]]
            self.assertEqual((row["source_kind"], row["section_code"], row["available_quantity"]), ("REGISTER", section, None))
            option = next(z for z in row["receiving_zones"] if z["id"] == str(zone.pk))
            self.assertEqual((option["zone_name"], option["warehouse_name"], option["requires_weight"]),
                             (zone.zone_name, zone.warehouse.warehouse_name, False))
        payload = self.payload(raw, semi)
        result = self.post(payload, etag)
        self.assertEqual(result.status_code, 201, result.data)
        doc = result.data["data"]
        replay = self.post(payload, etag)
        self.assertEqual(replay.status_code, 201, replay.data)
        self.assertEqual(replay.data["data"]["id"], doc["id"])
        changed = dict(payload, lines=[dict(raw, quantity="16"), semi])
        self.assertEqual(self.post(changed, etag).status_code, 409)
        history = self.client.get(self.root, {"search": self.task.task_number})
        self.assertEqual(history.data["data"], [doc])
        movements = PublicStockMovement.objects.filter(source_id=doc["id"], direction="IN")
        self.assertCountEqual(movements.values_list("balance_id", "quantity", "production_task_id"),
                              [(self.public_pipe.pk, 15, self.task.pk), (self.public_semi.pk, 25, self.task.pk)])
        self.public_pipe.refresh_from_db()
        self.public_semi.refresh_from_db()
        self.assertEqual((self.public_pipe.quantity, self.public_pipe.meter_quantity, self.public_semi.quantity),
                         (25, Decimal("76.25"), 125))
        for issue, original_request in ((self.raw, 12), (self.semi, 20)):
            issue.refresh_from_db()
            line = issue.lines.get()
            requirement = line.semi_requirement if line.line_type == "SEMI" else line.requirement
            self.assertEqual((issue.status, line.requested_quantity, line.issued_quantity, requirement.internal_issued_quantity),
                             ("PENDING_REVIEW", original_request, None, 0))
        self.assertFalse(MaterialReturn.objects.get(pk=doc["id"]).lines.exclude(issue_line=None, issue_quantity=0).exists())
        current, _ = self.candidates()
        for item in (raw, semi):
            row = current[item["source_id"]]
            self.assertEqual(Decimal(row["returned_quantity"]), Decimal(item["quantity"]))
            self.assertIsNone(row["available_quantity"])

    def test_confirmed_and_unissued_lines_share_document_but_only_confirmed_return_reduces_issued(self):
        issued = self.confirm(self.raw)
        rows, etag = self.candidates()
        source = issued.lines.get().public_stock_allocations.get().movement
        self.assertEqual(Decimal(rows[str(source.pk)]["available_quantity"]), 2)
        payload = self.payload({"source_id": str(source.pk), "quantity": "1"},
                               self.registration(self.semi, self.semi_zone, "23"))
        result = self.post(payload, etag)
        self.assertEqual(result.status_code, 201, result.data)
        self.assertCountEqual([row["source_kind"] for row in result.data["data"]["lines"]], ["PUBLIC", "REGISTER"])
        self.assertEqual(issued.lines.get().requirement.internal_issued_quantity, 6)
        self.assertEqual(self.semi.lines.get().semi_requirement.internal_issued_quantity, 0)
        self.public_pipe.refresh_from_db()
        self.public_semi.refresh_from_db()
        self.assertEqual((self.public_pipe.quantity, self.public_semi.quantity), (9, 123))
        self.confirm(self.semi)
        self.assertEqual(self.semi.lines.get().semi_requirement.internal_issued_quantity, 20)
        current, _ = self.candidates()
        movement = self.semi.lines.get().public_stock_allocations.get().movement
        self.assertEqual(Decimal(current[str(movement.pk)]["available_quantity"]), 20)

    def test_can_receive_in_new_zone_with_zero_existing_material(self):
        self.drain(self.public_pipe)
        new_zone = WarehouseZone.objects.create(warehouse=self.zone.warehouse, zone_name="退回收货区")
        self.assertFalse(PublicStockBalance.objects.filter(zone=new_zone).exists())
        item = self.registration(self.raw, new_zone, "3")
        rows, etag = self.candidates()
        self.assertIn(str(new_zone.pk), [z["id"] for z in rows[item["source_id"]]["receiving_zones"]])
        result = self.post(self.payload(item), etag)
        self.assertEqual(result.status_code, 201, result.data)
        balance = PublicStockBalance.objects.get(zone=new_zone, identity_key=self.public_pipe.identity_key)
        self.assertEqual((balance.quantity, balance.meter_quantity), (3, Decimal("9.15")))
        self.public_pipe.refresh_from_db()
        self.assertEqual(self.public_pipe.quantity, 0)

    def test_approval_during_entry_requires_refresh_and_prevents_receipt_for_old_line(self):
        item = self.registration(self.raw, self.zone, "5")
        _, old_etag = self.candidates()
        self.confirm(self.raw)
        current, etag = self.candidates()
        self.assertNotIn(item["source_id"], current)
        self.assertNotEqual(etag, old_etag)
        self.assertEqual(self.post(self.payload(item), old_etag).status_code, 412)
        self.assertEqual(self.post(self.payload(item), etag).status_code, 400)
        self.public_pipe.refresh_from_db()
        self.assertEqual(self.public_pipe.quantity, 8)
        self.assertFalse(MaterialReturn.objects.exists())

    def test_invalid_receiving_zone_rolls_back_document_and_all_stock_movements(self):
        _, etag = self.candidates()
        raw = self.registration(self.raw, self.zone, "2")
        wrong_semi = self.registration(self.semi, self.zone, "5")
        for prospective in (wrong_semi, {"source_id": wrong_semi["source_id"], "quantity": "5"}):
            with self.subTest(line=prospective):
                result = self.post(self.payload(raw, prospective), etag)
                self.assertIn(result.status_code, (400, 409), result.data)
        self.assertFalse(MaterialReturn.objects.exists())
        self.assertFalse(PublicStockMovement.objects.filter(source_type="MATERIAL_RETURN").exists())
        self.public_pipe.refresh_from_db()
        self.public_semi.refresh_from_db()
        self.assertEqual((self.public_pipe.quantity, self.public_semi.quantity), (10, 100))

    def test_measured_stock_preserves_actual_weight_and_requires_weighing_again(self):
        self.drain(self.public_pipe)
        credit_public_stock(identity=self.pipe_identity, zone=self.zone, quantity=2, bar_weight_kg=Decimal("2"),
            weight_quantity=Decimal("4.2"), source_type="TEST_RECEIPT", source_id=uuid.uuid4(),
            source_line_id=uuid.uuid4(), actor_employee=self.employee)
        item = self.registration(self.raw, self.zone, "3")
        rows, etag = self.candidates()
        zones = rows[item["source_id"]]["receiving_zones"]
        self.assertTrue(next(zone["requires_weight"] for zone in zones if zone["id"] == str(self.zone.pk)))
        self.assertEqual(self.post(self.payload(item), etag).status_code, 400)
        item["weight_quantity"] = "6.1"
        result = self.post(self.payload(item), etag)
        self.assertEqual(result.status_code, 201, result.data)
        self.public_pipe.refresh_from_db()
        self.assertEqual((self.public_pipe.quantity, self.public_pipe.weight_quantity), (5, Decimal("10.3")))
        self.assertEqual(Decimal(result.data["data"]["lines"][0]["weight_quantity"]), Decimal("6.1"))

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, SALES_ACCESS_ENABLED=True,
                       ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_history_survives_normal_issue_edit_and_obeys_original_workshop_scope(self):
        raw_line = self.raw.lines.get()
        raw = self.registration(self.raw, self.zone, "1")
        semi = self.registration(self.semi, self.semi_zone, "2")
        _, etag = self.candidates()
        result = self.post(self.payload(raw, semi), etag)
        self.assertEqual(result.status_code, 201, result.data)
        doc = result.data["data"]
        url = f"/api/v1/material-issues/{self.raw.pk}/"
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200, detail.data)
        returned = self.client.post(url + "return/", {"reason": "调整申请数量"}, format="json", HTTP_IF_MATCH=detail["ETag"])
        self.assertEqual(returned.status_code, 200, returned.data)
        self.client.force_authenticate(self.user)
        edited = self.client.patch(url, {"lines": [{"requirement_id": str(raw_line.requirement_id),
            "requested_quantity": "6"}]}, format="json", HTTP_IF_MATCH=returned["ETag"])
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertFalse(MaterialIssueLine.objects.filter(pk=raw_line.pk).exists())
        self.client.force_authenticate(self.reviewer_user)
        self.assertEqual(self.client.get(self.root).data["data"], [doc])
        self.scoped_actor()
        self.grant("material_issues.review_materialissue", "WORKSHOP", [self.workshop])
        history = self.client.get(self.root).data["data"]
        self.assertEqual([line["source_id"] for line in history[0]["lines"]], [raw["source_id"]])
        visible, scoped_etag = self.candidates()
        self.assertNotIn(semi["source_id"], visible)
        forbidden = self.post(self.payload(semi), scoped_etag)
        self.assertIn(forbidden.status_code, (400, 403, 404), forbidden.data)
        self.assertEqual(PublicStockMovement.objects.filter(source_type="MATERIAL_RETURN").count(), 2)


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=False, PUBLIC_STOCK_ISSUES_ENABLED=False,
                   ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
class OrdinaryReturnRegistrationTests(ScopedActorMixin, OrdinaryStockFixture, APITestCase):
    def test_ordinary_raw_material_receives_into_previously_empty_zone(self):
        issue = self.create_api(8)
        self.action_api(issue, "submit")
        zone = WarehouseZone.objects.create(warehouse=self.warehouse, zone_name="辅料收货区")
        self.scoped_actor()
        self.grant("material_issues.review_materialissue")
        path = "/api/v1/material-returns/"
        options = self.client.get(path + "candidates/", {"task_id": self.task.pk})
        self.assertEqual(options.status_code, 200, options.data)
        row, = options.data["data"]
        self.assertEqual((row["source_kind"], row["source_id"], row["unit"], row["available_quantity"]),
                         ("REGISTER", str(issue.lines.get().pk), self.raw_material.unit.unit_name, None))
        self.assertIn(str(zone.pk), [option["id"] for option in row["receiving_zones"]])
        original = self.ordinary_balance().quantity
        result = self.client.post(path, {"task_id": str(self.task.pk), "request_id": str(uuid.uuid4()), "lines": [
            {"source_id": row["source_id"], "quantity": "11", "zone_id": str(zone.pk)}]},
            format="json", HTTP_IF_MATCH=options["ETag"])
        self.assertEqual(result.status_code, 201, result.data)
        movement = MaterialStockMovement.objects.get(source_id=result.data["data"]["id"])
        balance = MaterialStockBalance.objects.get(raw_material=self.raw_material, unit=self.raw_material.unit, zone=zone)
        self.assertEqual((movement.direction, movement.balance_id, movement.quantity, balance.quantity),
                         ("IN", balance.pk, 11, 11))
        self.assertEqual(self.ordinary_balance().quantity, original)
        self.assertFalse(PublicStockMovement.objects.filter(source_id=result.data["data"]["id"]).exists())


@override_settings(PUBLIC_STOCK_FLOW_ENABLED=False, PUBLIC_STOCK_ISSUES_ENABLED=False)
class LegacyPipeRegistrationTests(PublicIssueFixture, APITestCase):
    def test_legacy_pipe_receives_into_selected_confirmed_inbound_batch(self):
        issue = self.submit(self.create("12"))
        self.assertEqual(issue.stock_mode, "LEGACY")
        different_length = self.make_batch(bars=4, length="4.25")
        credit_pipe_inbound(inbound_line_id=different_length.pk, actor_employee=self.employee)
        destination = WarehouseZone.objects.create(warehouse=self.warehouse, zone_name="旧管收货区")
        self.client.force_authenticate(self.reviewer_user)
        root = "/api/v1/material-returns/"
        candidate = self.client.get(root + "candidates/", {"task_id": self.task.pk})
        self.assertEqual(candidate.status_code, 200, candidate.data)
        row, = candidate.data["data"]
        options = row["receiving_zones"]
        self.assertEqual(row["unit"], "根")
        selected = next(z for z in options if z["id"] == str(destination.pk) and z["batch_id"] == str(self.batch.pk))
        self.assertIn(self.batch.inbound.inbound_number, selected["batch_label"])
        self.assertNotIn(str(different_length.pk), [z["batch_id"] for z in options])
        item = {"source_id": row["source_id"], "quantity": "5", "zone_id": selected["id"]}
        before = self.balance()
        initial = before.quantity
        for batch in ({}, {"batch_id": str(different_length.pk)}):
            result = self.client.post(root, {"task_id": str(self.task.pk), "request_id": str(uuid.uuid4()),
                "lines": [{**item, **batch}]}, format="json", HTTP_IF_MATCH=candidate["ETag"])
            self.assertIn(result.status_code, (400, 404, 409), result.data)
        result = self.client.post(root, {"task_id": str(self.task.pk), "request_id": str(uuid.uuid4()),
            "lines": [{**item, "batch_id": selected["batch_id"]}]}, format="json", HTTP_IF_MATCH=candidate["ETag"])
        self.assertEqual(result.status_code, 201, result.data)
        movement = MaterialStockMovement.objects.get(source_id=result.data["data"]["id"], direction="IN")
        before.refresh_from_db()
        received = movement.balance
        self.assertEqual((received.inbound_line_id, received.zone_id, received.quantity, received.meter_quantity),
                         (self.batch.pk, destination.pk, 5, 5 * before.raw_bar_length_m))
        self.assertEqual((before.quantity, before.meter_quantity), (initial, initial * before.raw_bar_length_m))
        self.assertIsNone(issue.lines.get().issued_quantity)


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True)
class HistoricalCatalogRegistrationTests(APITestCase):
    def test_frozen_catalog_tube_returns_to_existing_historical_key(self):
        # 重放早期单据和库存中已冻结的目录键；当前库存入口只能生成现行键。
        fixture = catalog_fixtures.CatalogIssueApiTests()
        fixture.setUp()
        balance = fixture.credit(10, identity=fixture.identity).balance
        draft = fixture.create("12")
        issue = MaterialIssue.objects.get(pk=draft.data["data"]["id"])
        submitted = fixture.client.post(f"/api/v1/material-issues/{issue.pk}/submit/", {}, format="json", HTTP_IF_MATCH=draft["ETag"])
        self.assertEqual(submitted.status_code, 200, submitted.data)
        line = issue.lines.get()
        current = line.conversion_snapshot["public_identity"]
        old_material_key = hashlib.sha256(b"previously-saved-material-key").hexdigest()
        frozen = {**current["identity_snapshot"], "material_key": old_material_key}
        dimensions = {"material_key": old_material_key, "raw_bar_length_m": frozen["raw_bar_length_m"]}
        historical_key = hashlib.sha256(json.dumps(dimensions, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        line.conversion_snapshot["public_identity"] = {**current, "identity_key": historical_key, "identity_snapshot": frozen}
        line.save(update_fields=["conversion_snapshot"])
        root = "/api/v1/material-returns/"
        client = fixture.reviewer_client
        before = client.get(root + "candidates/", {"task_id": fixture.task.pk})
        self.assertEqual(before.status_code, 200, before.data)
        self.assertFalse(before.data["data"][0]["receiving_zones"])
        balance.identity_key, balance.identity_snapshot = historical_key, frozen
        balance.save(update_fields=["identity_key", "identity_snapshot"])
        ready = client.get(root + "candidates/", {"task_id": fixture.task.pk})
        self.assertEqual(ready.status_code, 200, ready.data)
        row, = ready.data["data"]
        self.assertIn(str(fixture.zone.pk), [zone["id"] for zone in row["receiving_zones"]])
        result = client.post(root, {"task_id": str(fixture.task.pk), "request_id": str(uuid.uuid4()), "lines": [
            {"source_id": row["source_id"], "quantity": "3", "zone_id": str(fixture.zone.pk)}]},
            format="json", HTTP_IF_MATCH=ready["ETag"])
        self.assertEqual(result.status_code, 201, result.data)
        movement = PublicStockMovement.objects.get(source_id=result.data["data"]["id"])
        balance.refresh_from_db()
        self.assertEqual((movement.balance_id, balance.quantity, balance.identity_key), (balance.pk, 13, historical_key))
        self.assertFalse(PublicStockBalance.objects.filter(identity_key=current["identity_key"]).exists())
