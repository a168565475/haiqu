from decimal import Decimal
from uuid import uuid4

from apps.inventory import warehouse_workbench_internal as board
from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
from apps.inventory.models import PublicStockBalance, PublicStockMovement, WarehouseZone
from apps.inventory.public_stock_services import credit_public_stock
from apps.material_catalog.models import MaterialCatalog
from apps.reference_data.models import ProductionUnit
from apps.workshop_config.models import Craft, Workshop
from apps.workshop_config.tests.factories import production_employee

from ..models import MaterialIssue
from .test_task_cutting import TaskMaterialFixture
from .test_task_packaging import add_task_cartons


class TaskSewingAssemblyTests(TaskMaterialFixture):
    def prepare(self, category, *, second=True, second_spec=None, second_usage="2", split_zones=False):
        sewing = category == "SEWING"
        if sewing:
            craft = self.sewing_plan_craft
            category_key, template, name, section_type, title = "AUXILIARY", "TAPE", "包边带", "FABRIC", "辅料类"
            unit = self.stock.unit
        else:
            self.workshop = Workshop.objects.get(name="装配车间")
            self.recipient = production_employee(workshop=self.workshop, name="装配领料员", position="领料员")
            craft = Craft.objects.create(name="整单领料装配", craft_type="INTERNAL", workshop=self.workshop, plan_category=category)
            category_key, template, name, section_type, title = "HARDWARE", "HARDWARE", "铆钉", "ACCESSORY", "五金件"
            unit, _ = ProductionUnit.objects.get_or_create(unit_name="个", defaults={"unit_code": "TASK-EACH"})
        self.scope.update(issue_scope=f"TASK_{category}", workshop_id=str(self.workshop.pk))
        catalog = MaterialCatalog.objects.create(category_key=category_key, template_key=template, name=name)
        catalog.allowed_units.create(unit=unit, scope="BASE")
        self.materials = []
        for index, line in enumerate((self.bom_line, self.blue_line)):
            plan = self.schedule.products.get(product_line=line.section.bom.product_line)
            if not index or second:
                plan.crafts.get_or_create(craft=craft, defaults={"craft_type_snapshot": "INTERNAL",
                    "craft_name_snapshot": craft.name, "plan_category": category})
            spec = second_spec if index and second_spec else "2.5"
            saved = {
                "schema_version": 1, "catalog_id": str(catalog.pk), "catalog_version": catalog.updated_at.isoformat(),
                "category_key": category_key, "template_key": template, "name": name, "scope": "BASE",
                "processing_state": "RAW", "processing_stage": "RAW", "completed_craft": None, "semi_kind": None,
                "attributes": {"color": "黑色", "material": "丙纶" if sewing else "铁", "specification": spec},
                "unit_id": str(unit.pk), "unit_name": unit.unit_name, "display_name": name,
            }
            section = line.section.bom.sections.create(line_number=10, section_type=section_type, title=title)
            self.materials.append(section.lines.create(line_number=1, part_name=name, specification=spec,
                unit=unit.unit_name, unit_consumption=second_usage if index else "2",
                material_catalog=catalog, material_selection_snapshot=saved))
            if not index or second_spec:
                identity = build_catalog_stock_identity(material_catalog_id=catalog.pk, material_selection_snapshot=saved)
                zones = [self.zone]
                if split_zones:
                    zones.append(WarehouseZone.objects.create(warehouse=self.zone.warehouse, zone_name="二楼"))
                for zone in zones:
                    quantity = self.product_line.quantity * 2 if split_zones else 6000
                    credit_public_stock(identity=identity, zone=zone, quantity=Decimal(quantity), source_type="TASK_TEST",
                                        source_id=uuid4(), source_line_id=uuid4(), actor_employee=self.employee)

    def raw(self):
        return [row for row in self.choices()["items"] if row["line_type"] == "RAW"]

    def prepare_packaging(self):
        self.prepare("ASSEMBLY")
        self.cartons = add_task_cartons([self.bom, self.blue_line.section.bom],
            ProductionUnit.objects.get(unit_name="PCS"), self.zone, self.employee, stock=12)

    def mixed_payload(self, *, cartons="3", rivets="1002"):
        rows = self.raw()
        self.assertCountEqual([row["section_code"] for row in rows], ["HARDWARE", "PACKAGING"])
        items = {row["section_code"]: row for row in rows}
        payload = self.payload(items["HARDWARE"], rivets)
        payload["lines"].append({"requirement_id": items["PACKAGING"]["requirement_id"],
                                 "requested_quantity": cartons})
        return payload

    def test_assembly_mixed_draft_review_and_return_by_task(self):
        self.prepare_packaging()
        payload = self.mixed_payload()
        package = next(row for row in self.raw() if row["section_code"] == "PACKAGING")
        self.assertEqual((Decimal(package["required_quantity"]), Decimal(package["max_issue_quantity"])), (10, 10))
        self.assertCountEqual(package["conversion_snapshot"]["product_line_ids"],
                              [str(self.product_line.pk), str(self.blue.pk)])
        # 可先单领纸箱，编辑时再加普通材料。待审占用和确认出库只按最后保存的数量。
        draft = self.client.post(self.url, {**payload, "lines": [payload["lines"][1]]}, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)
        data = draft.data["data"]
        self.assertEqual((data["issue_scope"], data["line_count"]), ("TASK_ASSEMBLY", 1))
        self.assertEqual(data["lines"][0]["section_code"], "PACKAGING")
        draft_row, = self.client.get(self.url, {"production_task_id": self.task.pk}).data["data"]
        self.assertFalse(draft_row["is_warehouse_direct"])
        self.assertEqual([item["color"] for item in draft_row["product_summary"]],
                         [self.product_line.color_name_snapshot, self.blue.color_name_snapshot])
        path = self.url + data["id"] + "/"
        payload["lines"][1]["requested_quantity"] = "4"
        changed = self.client.patch(path, {"lines": payload["lines"]}, format="json", HTTP_IF_MATCH=draft["ETag"])
        self.assertEqual(changed.status_code, 200, changed.data)
        saved = self.client.get(path).data["data"]
        self.assertCountEqual([(row["requirement_id"], Decimal(row["requested_quantity"])) for row in saved["lines"]],
                              [(row["requirement_id"], Decimal(row["requested_quantity"])) for row in payload["lines"]])
        pending = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=changed["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        summary, = self.client.get(self.url, {"production_task_id": self.task.pk}).data["data"]
        self.assertEqual((summary["id"], summary["issue_scope"], summary["line_count"]), (data["id"], "TASK_ASSEMBLY", 2))
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())
        package = next(row for row in self.raw() if row["section_code"] == "PACKAGING")
        self.assertEqual((Decimal(package["pending_issue_quantity"]), Decimal(package["max_issue_quantity"])), (4, 6))
        preview = self.review.post(path + "preview-issue/", {}, format="json")
        self.assertTrue(preview.data["data"]["can_confirm"], preview.data)
        self.assertCountEqual([Decimal(row["max_issue_quantity"]) for row in preview.data["data"]["lines"]], [6000, 10])
        issued = self.confirm(path, pending)
        self.assertCountEqual([(row["section_code"], Decimal(row["issued_quantity"])) for row in issued],
                              [("HARDWARE", 1002), ("PACKAGING", 4)])
        self.assertCountEqual(PublicStockBalance.objects.values_list("quantity", flat=True), [4998, 8])
        self.assertCountEqual(PublicStockMovement.objects.filter(direction="OUT").values_list("quantity", flat=True),
                              [1000, 2, 4])
        for section, quantity in [("HARDWARE", 1002), ("PACKAGING", 4)]:
            ledger = self.review.get("/api/v1/material-stock-records/", {
                "section": section, "direction": "OUT", "q": data["issue_number"],
            })
            self.assertEqual(ledger.status_code, 200, ledger.data)
            issued_row, = ledger.data["data"]
            self.assertEqual(issued_row["outbound"]["workshop"], "装配车间")
            entry, = issued_row["outbound"]["lines"]
            self.assertEqual(Decimal(entry["quantity"]), quantity)
        endpoint = "/api/v1/material-returns/"
        params = {"task_id": self.task.pk, "grouped": True}
        candidates = self.review.get(endpoint + "candidates/", params)
        self.assertEqual(candidates.status_code, 200, candidates.data)
        sources = candidates.data["data"]
        self.assertCountEqual([(row["issue_number"], row["section_code"], Decimal(row["available_quantity"])) for row in sources],
            [(data["issue_number"], "HARDWARE", 1002), (data["issue_number"], "PACKAGING", 4)])
        carton = next(row for row in sources if row["section_code"] == "PACKAGING")
        returned = self.review.post(endpoint, {**params, "request_id": uuid4(),
            "lines": [{"source_id": carton["source_id"], "quantity": "2"}]}, format="json", HTTP_IF_MATCH=candidates["ETag"])
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertCountEqual(PublicStockBalance.objects.values_list("quantity", flat=True), [4998, 10])
        net = {r["section_code"]: Decimal(r["net_issued_quantity"]) for r in self.client.get(path).data["data"]["lines"]}
        self.assertEqual(net, {"HARDWARE": 1002, "PACKAGING": 2})
        package = next(row for row in self.raw() if row["section_code"] == "PACKAGING")
        self.assertEqual((Decimal(package["internal_issued_quantity"]), Decimal(package["max_issue_quantity"])), (2, 8))

    def test_assembly_changed_packaging_blocks_whole_confirmation_without_deducting_hardware(self):
        self.prepare_packaging()
        path, pending = self.submit(self.mixed_payload())
        self.cartons[0].raw_values = {"units_per_box": "50"}
        self.cartons[0].save(update_fields=["raw_values"])
        preview = self.review.post(path + "preview-issue/", {}, format="json")
        self.assertFalse(preview.data["data"]["can_confirm"])
        result = self.review.post(path + "confirm-issue/", {"request_id": uuid4()}, format="json", HTTP_IF_MATCH=pending["ETag"])
        self.assertEqual(result.status_code, 409, result.data)
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())
        self.assertCountEqual(PublicStockBalance.objects.values_list("quantity", flat=True), [6000, 12])
        self.assertFalse(MaterialIssue.objects.exclude(status="PENDING_REVIEW").exists())

    def check_issue(self, category, label):
        self.prepare(category)
        row, = self.raw()
        demand = self.product_line.quantity * 2
        self.assertEqual(Decimal(row["required_quantity"]), demand * 2)
        self.assertEqual(Decimal(row["quantity_per_set"]), 2)
        self.assertEqual(Decimal(row["available_stock"]), 6000)
        count = demand + 2
        payload = dict(self.payload(row, str(count)), reference_set_count=int(count / 2))
        path, pending = self.submit(payload)
        result = pending.data["data"]
        self.assertEqual((result["issue_scope"], result["plan_category"]), ("TASK_" + category, category))
        self.assertEqual(result["reference_set_count"], int(count / 2))
        self.assertEqual(len(result["lines"]), 1)
        self.assertEqual(MaterialIssue.objects.filter(assembly_root_id=result["id"]).count(), 2)
        self.assertEqual(Decimal(self.raw()[0]["pending_issue_quantity"]), count)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6000)
        request = pending.renderer_context["request"]
        self.assertEqual(board.detail(request, "issue", "issue", result["id"])["row"]["product"], label)
        preview = self.review.post(path + "preview-issue/", {}, format="json")
        self.assertTrue(preview.data["data"]["can_confirm"], preview.data)
        self.assertEqual(Decimal(preview.data["data"]["lines"][0]["max_issue_quantity"]), 6000)
        issued, = self.confirm(path, pending)
        self.assertEqual(Decimal(issued["issued_quantity"]), count)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6000 - count)
        self.assertEqual(sum(PublicStockMovement.objects.filter(direction="OUT").values_list("quantity", flat=True)), count)
        choices = self.review.get("/api/v1/material-returns/candidates/", {"task_id": self.task.pk})
        self.assertEqual(len(choices.data["data"]), 2)
        returned = self.review.post("/api/v1/material-returns/", {"task_id": self.task.pk, "request_id": uuid4(),
            "lines": [{"source_id": r["source_id"], "quantity": "1"} for r in choices.data["data"]]
        }, format="json", HTTP_IF_MATCH=choices["ETag"])
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6000 - count + 2)
        self.assertEqual(Decimal(self.client.get(path).data["data"]["lines"][0]["net_issued_quantity"]), count - 2)

    def test_sewing_combines_auxiliaries_and_returns_to_each_source(self):
        self.check_issue("SEWING", "车缝整单领料")

    def test_sewing_shared_auxiliary_keeps_color_counts_and_deducts_the_merged_quantity_once(self):
        self.prepare("SEWING", second_usage="0.82")
        self.materials[0].unit_consumption = "0.71"
        self.materials[0].save(update_fields=["unit_consumption"])
        row, = self.raw()
        # 与排产顺序相反，验证按产品归属。黑色 100 张用 71 米，蓝色从 10 张改为 50 张。
        counts = [{"product_line_id": str(self.blue.pk), "count": 10},
                  {"product_line_id": str(self.product_line.pk), "count": 100}]
        payload = dict(self.payload(row, "79.2"), reference_set_count=None, sewing_set_counts=counts,
                       sewing_piece_set_counts=[])
        draft = self.client.post(self.url, payload, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)
        root_id = draft.data["data"]["id"]
        path = self.url + root_id + "/"
        saved = self.client.get(path).data["data"]
        self.assertIsNone(saved["reference_set_count"])
        self.assertEqual(saved["sewing_piece_set_counts"], [])
        self.assertCountEqual(saved["sewing_set_counts"], [dict(counts[0], label="蓝色"), dict(counts[1], label="黑色")])
        members = MaterialIssue.objects.filter(assembly_root_id=root_id)
        self.assertCountEqual(members.values_list("product_line_id", "lines__requested_quantity"),
                              [(self.product_line.pk, 71), (self.blue.pk, Decimal("8.2"))])
        counts[0]["count"] = 50
        payload["lines"][0]["requested_quantity"] = "112"
        changed = self.client.patch(path, {"lines": payload["lines"], "sewing_set_counts": counts, "sewing_piece_set_counts": []},
                                    format="json", HTTP_IF_MATCH=draft["ETag"])
        self.assertEqual(changed.status_code, 200, changed.data)
        noted = self.client.patch(path, {"remark": "领共用包边带"}, format="json", HTTP_IF_MATCH=changed["ETag"])
        self.assertEqual(noted.status_code, 200, noted.data)
        saved = self.client.get(path).data["data"]
        self.assertCountEqual(saved["sewing_set_counts"], [dict(counts[0], label="蓝色"), dict(counts[1], label="黑色")])
        line, = saved["lines"]
        self.assertEqual(Decimal(line["requested_quantity"]), 112)
        pending = self.client.post(path + "submit/", {}, format="json", HTTP_IF_MATCH=noted["ETag"])
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertEqual(Decimal(self.raw()[0]["pending_issue_quantity"]), 112)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6000)
        preview = self.review.post(path + "preview-issue/", {}, format="json")
        self.assertTrue(preview.data["data"]["can_confirm"], preview.data)
        combined, = preview.data["data"]["lines"]
        self.assertEqual(Decimal(combined["requested_quantity"]), 112)
        issued, = self.confirm(path, pending)
        self.assertEqual(Decimal(issued["issued_quantity"]), 112)
        self.assertCountEqual(members.values_list("product_line_id", "lines__issued_quantity"),
                              [(self.product_line.pk, 71), (self.blue.pk, 41)])
        self.assertEqual(PublicStockBalance.objects.get().quantity, 5888)
        self.assertEqual(sum(PublicStockMovement.objects.filter(direction="OUT").values_list("quantity", flat=True)), 112)

    def test_sewing_manual_quantity_stays_on_the_selected_second_color(self):
        self.prepare("SEWING")
        row, = self.raw()
        # 允许手填，也允许把按张数带出的 20 米改为 23 米。不能先冲抵未选的黑色。
        for count in (None, 10):
            with self.subTest(count=count):
                counts = [{"product_line_id": str(self.blue.pk), "count": count}]
                path, pending = self.submit(dict(self.payload(row, "23"), reference_set_count=count,
                                                  sewing_set_counts=counts))
                detail = self.client.get(path).data["data"]
                self.assertEqual(detail["sewing_set_counts"], [dict(counts[0], label="蓝色")])
                self.confirm(path, pending)
                member = MaterialIssue.objects.get(assembly_root_id=detail["id"])
                self.assertEqual((member.product_line_id, member.lines.get().issued_quantity), (self.blue.pk, 23))
        self.assertEqual(PublicStockBalance.objects.get().quantity, 5954)

    def test_sewing_rejects_duplicate_unrelated_and_mismatched_colors(self):
        self.prepare("SEWING", second_spec="5.5")
        row = next(r for r in self.raw() if r["product_color_options"][0]["id"] == str(self.blue.pk))
        for ids in [(self.blue.pk, self.blue.pk), (uuid4(),), (self.product_line.pk,)]:
            with self.subTest(ids=ids):
                counts = [{"product_line_id": str(pk), "count": 2} for pk in ids]
                result = self.client.post(self.url, dict(self.payload(row, "4"), sewing_set_counts=counts), format="json")
                self.assertEqual(result.status_code, 400, result.data)
        self.assertFalse(MaterialIssue.objects.exists())
        self.assertFalse(PublicStockMovement.objects.filter(direction="OUT").exists())

    def test_assembly_combines_hardware_and_returns_to_each_source(self):
        self.check_issue("ASSEMBLY", "装配整单领料")

    def test_grouped_return_credits_each_original_source_once_and_checks_current_limits(self):
        self.prepare("ASSEMBLY")
        row, = self.raw()
        demand = self.product_line.quantity * 2
        count = demand + 2
        path, pending = self.submit(self.payload(row, str(count)))
        endpoint = "/api/v1/material-returns/"
        params = {"task_id": self.task.pk, "grouped": True}
        # 未出库的实收登记必须保留各自的收货库区/重量选择。
        registrations = self.review.get(endpoint + "candidates/", params).data["data"]
        self.assertEqual([r["source_kind"] for r in registrations], ["REGISTER", "REGISTER"])
        self.confirm(path, pending)
        detail = self.review.get(endpoint + "candidates/", {"task_id": self.task.pk}).data["data"]
        selected = self.review.get(endpoint + "candidates/", params)
        combined, = selected.data["data"]
        self.assertEqual(combined["issue_number"], pending.data["data"]["issue_number"])
        self.assertEqual(combined["source_issue_numbers"], [r["issue_number"] for r in detail])
        self.assertEqual(Decimal(combined["available_quantity"]), count)
        self.assertNotIn(combined["source_id"], {r["source_id"] for r in detail})

        def request(amount, request_id=None):
            return self.review.post(endpoint, {**params, "request_id": request_id or uuid4(), "lines": [
                {"source_id": combined["source_id"], "quantity": str(amount)}]}, format="json", HTTP_IF_MATCH=selected["ETag"])

        self.assertEqual(request(count + 1).status_code, 409)
        self.assertEqual(request("0.5").status_code, 400)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 6000 - count)
        token = uuid4()
        returned = request(count - 1, token)
        self.assertEqual(returned.status_code, 201, returned.data)
        self.assertEqual({r["source_id"]: Decimal(r["quantity"]) for r in returned.data["data"]["lines"]},
                         {detail[0]["source_id"]: demand, detail[1]["source_id"]: 1})
        self.assertEqual(request(count - 1, token).data["data"]["id"], returned.data["data"]["id"])
        self.assertEqual(request(1).status_code, 412)
        self.assertEqual(PublicStockBalance.objects.get().quantity, 5999)
        self.assertEqual(Decimal(self.client.get(path).data["data"]["lines"][0]["net_issued_quantity"]), 1)
        fresh, = self.review.get(endpoint + "candidates/", params).data["data"]
        self.assertEqual(Decimal(fresh["available_quantity"]), 1)
        self.assertEqual(Decimal(fresh["returned_quantity"]), count - 1)

    def test_grouped_return_keeps_different_original_zones_separate(self):
        self.prepare("ASSEMBLY", split_zones=True)
        row, = self.raw()
        demand = self.product_line.quantity * 2
        self.confirm(*self.submit(self.payload(row, str(demand * 2))))
        history = self.review.get("/api/v1/material-stock-records/", {"section": "HARDWARE", "direction": "OUT"})
        self.assertEqual(history.status_code, 200, history.data)
        issued, = history.data["data"]
        self.assertCountEqual([(line["zone"], Decimal(line["quantity"])) for line in issued["outbound"]["lines"]],
                              [(self.zone.zone_name, demand), ("二楼", demand)])
        endpoint = "/api/v1/material-returns/"
        params = {"task_id": self.task.pk, "grouped": True}
        selected = self.review.get(endpoint + "candidates/", params)
        rows = selected.data["data"]
        self.assertCountEqual([r["zone_name"] for r in rows], [self.zone.zone_name, "二楼"])
        source = next(r for r in rows if r["zone_name"] == "二楼")
        result = self.review.post(endpoint, {**params, "request_id": uuid4(), "lines": [
            {"source_id": source["source_id"], "quantity": "2"}]}, format="json", HTTP_IF_MATCH=selected["ETag"])
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(dict(PublicStockBalance.objects.values_list("zone__zone_name", "quantity")),
                         {self.zone.zone_name: 0, "二楼": 2})

    def test_reference_counts_must_match_assembly_groups(self):
        self.prepare("ASSEMBLY")
        row, = self.raw()
        payload = dict(self.payload(row, "4"), reference_set_count=3, assembly_set_counts={"pipe": 1})
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        payload["assembly_set_counts"] = {"pipe": None, "sewing": []}
        draft = self.client.post(self.url, payload, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)
        saved = self.client.get(self.url + draft.data["data"]["id"] + "/").data["data"]
        self.assertEqual(saved["reference_set_count"], 3)
        self.assertEqual(saved["assembly_set_counts"], payload["assembly_set_counts"])
        self.assertEqual(Decimal(saved["lines"][0]["requested_quantity"]), 4)

    def test_sewing_rejects_assembly_reference_counts(self):
        self.prepare("SEWING")
        row, = self.raw()
        payload = dict(self.payload(row, "4"), assembly_set_counts={"pipe": 2})
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        self.assertFalse(MaterialIssue.objects.exists())

    def test_assembly_different_specifications_and_missing_usage(self):
        self.prepare("ASSEMBLY", second_spec="5.5")
        rows = self.raw()
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["specification"], rows[1]["specification"])
        self.assertTrue(all(row["quantity_per_set"] is None for row in rows))
        bad = self.materials[1]
        bad.unit_consumption = ""
        bad.save()
        self.assertTrue(self.choices()["blockers"])
        remaining, = self.raw()
        path, pending = self.submit(self.payload(remaining, "4"))
        self.confirm(path, pending)
        self.assertEqual(sorted(PublicStockBalance.objects.values_list("quantity", flat=True)), [5996, 6000])

    def test_no_per_set_guess_or_direct_handoff_for_shared_raw(self):
        self.prepare("SEWING", second_usage="4")
        row, = self.raw()
        self.assertIsNone(row["quantity_per_set"])
        payload = self.payload(row, "3")
        payload["lines"][0]["source_kind"] = "CUTTING_DIRECT"
        self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        self.assertFalse(MaterialIssue.objects.exists())

    def test_assembly_excludes_unscheduled_products_and_rejects_wrong_workshop(self):
        self.prepare("ASSEMBLY", second=False)
        self.assertEqual([p["id"] for p in self.choices()["products"]], [str(self.product_line.pk)])
        row, = self.raw()
        self.assertEqual(Decimal(row["required_quantity"]), self.product_line.quantity * 2)
        self.assertEqual(self.client.get(self.url + "requirements/", dict(self.scope, issue_scope="TASK_SEWING")).status_code, 400)
