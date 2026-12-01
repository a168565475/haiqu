import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.access_control.tests.test_resource_scopes import ScopedActorMixin
from apps.inventory.models import PublicStockMovement
from apps.organizations.models import Employee
from .test_public_issue_services import PublicIssueFixture


@override_settings(PUBLIC_STOCK_ISSUES_ENABLED=True)
class MaterialReturnApiTests(ScopedActorMixin, PublicIssueFixture, APITestCase):
    root = "/api/v1/material-returns/"

    def setUp(self):
        super().setUp()
        self.raw_issue = self.confirm(self.submit(self.create("12")))
        self.semi_issue = self.confirm(self.submit(self.create("20", semi=True)))
        self.client.force_authenticate(self.reviewer_user)

    def candidates(self):
        response = self.client.get(self.root + "candidates/", {"task_id": self.task.pk})
        self.assertEqual(response.status_code, 200, response.data)
        return {row["line_type"]: row for row in response.data["data"]}, response["ETag"]

    def test_warehouse_return_preserves_the_issue_and_limits_further_processing(self):
        line = self.raw_issue.lines.get()
        metal = APIClient()
        metal.force_authenticate(self.user)
        url = f"/api/v1/metal-processing-sources/{line.pk}/"

        def record_completion(quantity):
            detail = metal.get(url)
            self.assertEqual(detail.status_code, 200, detail.data)
            return metal.post(url + "completions/", {"good_pieces": quantity, "request_id": str(uuid.uuid4()),
                "completion_date": str(timezone.localdate())}, format="json", HTTP_IF_MATCH=detail["ETag"])

        initial = record_completion(4)
        self.assertEqual(initial.status_code, 200, initial.data)
        old_etag = metal.get(url)["ETag"]
        rows, etag = self.candidates()
        self.assertEqual(Decimal(rows["RAW"]["available_quantity"]), 1)
        result = self.post(self.payload(rows, raw="1", semi="1"), etag)
        self.assertEqual(result.status_code, 201, result.data)
        detail = metal.get(url)
        self.assertNotEqual(detail["ETag"], old_etag)
        self.assertEqual(detail.data["data"]["issued_pieces"], 12)
        self.assertEqual(detail.data["data"]["remaining_completion_pieces"], 2)
        self.assertEqual(record_completion(3).status_code, 400)
        completed = record_completion(2)
        self.assertEqual(completed.status_code, 200, completed.data)
        self.assertEqual(completed.data["data"]["remaining_completion_pieces"], 0)

    def test_return_candidates_follow_the_current_public_warehouse_type(self):
        rows, original_etag = self.candidates()
        warehouse = self.public_pipe.zone.warehouse
        warehouse.warehouse_type = "FINISHED"
        warehouse.save(update_fields=["warehouse_type"])
        current, etag = self.candidates()
        self.assertEqual(Decimal(current["RAW"]["available_quantity"]), 0)
        self.assertEqual(current["SEMI"]["available_quantity"], rows["SEMI"]["available_quantity"])
        self.assertNotEqual(etag, original_etag)
        self.assertEqual(self.post(self.payload(rows), original_etag).status_code, 412)

    def payload(self, rows, raw="1", semi="3"):
        return {"task_id": str(self.task.pk), "request_id": str(uuid.uuid4()), "lines": [
            {"source_id": rows["RAW"]["source_id"], "quantity": raw},
            {"source_id": rows["SEMI"]["source_id"], "quantity": semi},
        ]}

    def post(self, payload, etag):
        return self.client.post(self.root, payload, format="json", HTTP_IF_MATCH=etag)

    def test_mix_raw_and_semi_in_one_return_and_replay(self):
        options = self.client.get(self.root + "tasks/", {"search": self.task.task_number})
        self.assertEqual(options.status_code, 200, options.data)
        self.assertEqual(options.data["data"][0]["id"], str(self.task.pk))
        rows, etag = self.candidates()
        self.assertEqual(rows["RAW"]["section_code"], "PROFILE")
        self.assertEqual(rows["SEMI"]["section_code"], "SEMI")
        self.assertEqual(Decimal(rows["RAW"]["available_quantity"]), 2)
        payload = self.payload(rows)
        result = self.post(payload, etag)
        self.assertEqual(result.status_code, 201, result.data)
        document = result.data["data"]
        self.assertEqual(len(document["lines"]), 2)
        self.assertEqual(document["actor_name"], self.reviewer.display_name)
        replay = self.post(payload, etag)
        self.assertEqual(replay.status_code, 201, replay.data)
        self.assertEqual(replay.data["data"]["id"], document["id"])
        self.public_pipe.refresh_from_db()
        self.public_semi.refresh_from_db()
        self.assertEqual((self.public_pipe.quantity, self.public_pipe.meter_quantity, self.public_semi.quantity),
                         (9, Decimal("27.45"), 83))
        self.assertEqual(PublicStockMovement.objects.filter(source_type="MATERIAL_RETURN").count(), 2)
        history = self.client.get(self.root, {"search": self.task.task_number})
        self.assertEqual(history.data["meta"]["total"], 1)
        self.assertEqual(history.data["data"][0], document)
        detail = self.client.get(f"/api/v1/material-issues/{self.raw_issue.pk}/").data["data"]["lines"][0]
        self.assertEqual(tuple(Decimal(detail[key]) for key in ("issued_quantity", "returned_quantity", "net_issued_quantity")),
                         (12, 6, 6))
        raw_req = self.raw_issue.lines.get().requirement
        self.assertEqual(raw_req.internal_issued_quantity, 6)
        self.assertEqual(self.semi_issue.lines.get().semi_requirement.internal_issued_quantity, 17)
        updated, new_etag = self.candidates()
        self.assertNotEqual(new_etag, etag)
        self.assertEqual(Decimal(updated["RAW"]["available_quantity"]), 1)
        stale = self.post(self.payload(updated), etag)
        self.assertEqual(stale.status_code, 412, stale.data)
        ledger = self.client.get("/api/v1/material-stock-records/", {
            "task_number": self.task.task_number, "direction": "IN", "section": "TUBE",
        })
        self.assertEqual(ledger.status_code, 200, ledger.data)
        self.assertTrue(any(row["voucher_number"] == document["return_number"] for row in ledger.data["data"]))

    def test_quantity_limits_and_bad_second_line_roll_back_entire_document(self):
        rows, etag = self.candidates()
        for raw, semi in (("1", "21"), ("0.5", "1"), ("0", "1")):
            with self.subTest(raw=raw, semi=semi):
                failed = self.post(self.payload(rows, raw=raw, semi=semi), etag)
                self.assertIn(failed.status_code, (400, 409), failed.data)
        self.public_pipe.refresh_from_db()
        self.public_semi.refresh_from_db()
        self.assertEqual((self.public_pipe.quantity, self.public_semi.quantity), (8, 80))
        self.assertEqual(self.client.get(self.root).data["meta"]["total"], 0)

    def test_warehouse_permission_and_session_csrf(self):
        rows, etag = self.candidates()
        payload = self.payload(rows)
        self.assertEqual(self.client.post(self.root, payload, format="json").status_code, 428)
        session = APIClient(enforce_csrf_checks=True)
        session.force_login(self.reviewer_user)
        self.assertEqual(session.post(self.root, payload, format="json", HTTP_IF_MATCH=etag).status_code, 403)
        outsider = get_user_model().objects.create_user(username="workshop_return_reader")
        Employee.objects.create(user=outsider, employee_code="WORKSHOP_RETURN", display_name="车间员工")
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(self.root).status_code, 403)
        self.assertEqual(self.client.get(self.root + "tasks/").status_code, 403)
        self.assertEqual(self.post(payload, etag).status_code, 403)

    @override_settings(ACCESS_MANAGEMENT_ENABLED=True, MODULE_ACCESS_ENABLED=True,
                       SALES_ACCESS_ENABLED=True, ACCESS_RESOURCE_SCOPES_ENABLED=True)
    def test_same_task_only_exposes_authorized_workshop_lines(self):
        rows, etag = self.candidates()
        created = self.post(self.payload(rows), etag)
        self.assertEqual(created.status_code, 201, created.data)
        self.scoped_actor()
        self.grant("material_issues.review_materialissue", "WORKSHOP", [self.assembly])
        visible, scoped_etag = self.candidates()
        self.assertEqual(set(visible), {"SEMI"})
        documents = self.client.get(self.root).data["data"]
        self.assertEqual([line["line_type"] for line in documents[0]["lines"]], ["SEMI"])
        foreign = self.post(self.payload(rows), scoped_etag)
        self.assertIn(foreign.status_code, (400, 403, 404), foreign.data)
        self.assertEqual(PublicStockMovement.objects.filter(source_type="MATERIAL_RETURN").count(), 2)
