"""Contract test for Accio's HTTP client, run against a dedicated Django test DB."""
import http.client
from http.cookiejar import CookieJar
import importlib.util
import io
import json
import re
import sys
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.sessions.models import Session
from django.test import LiveServerTestCase
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from apps.boms.models import Bom, BomLine
from apps.boms.tests import test_bom_api as bom_fixtures
from apps.product_catalog.models import ProductCatalog, ProductCatalogCategory, ProductCatalogColor, ProductCatalogName
from apps.production_tasks.models import ProductionTask
from apps.production_tasks.tests import test_production_task_api as fixtures
from apps.products.models import RawMaterialInformation


SKILL = Path(__file__).resolve().parents[1] / "accio_import"


def example(document, required_field):
    source = (SKILL / document).read_text()
    for block in re.findall(r"```json\n(.+?)\n```", source, re.S):
        payload = json.loads(block)
        if required_field in payload:
            return payload
    raise AssertionError(f"{document} 缺少含 {required_field} 的请求示例")


class DirectErpClientTest(LiveServerTestCase):
    host = "127.0.0.1"

    def test_direct_session_task_and_bom(self):
        spec = importlib.util.spec_from_file_location("accio_client", SKILL / "scripts/erp.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        fixtures.ProductionTaskApiTests.setUp(self)
        test_password = uuid4().hex
        self.user.set_password(test_password)
        self.user.save()
        self.user.user_permissions.remove(Permission.objects.get(codename="confirm_productiontask"))
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="boms",
                                       codename__in=["view_bom", "add_bom", "change_bom"]))
        self.user.user_permissions.add(*Permission.objects.filter(codename__in=[
            "view_productcatalog", "view_productinformation", "view_rawmaterialinformation",
        ]))
        category = ProductCatalogCategory.objects.create(name="测试椅类")
        name = ProductCatalogName.objects.create(category=category, name="扶手椅")
        catalog = ProductCatalog.objects.create(name=name, product_code="ACCIO-CHAIR",
            specification="原表规格A", unit=self.unit.unit_name, materials=["铝"])
        ProductCatalogColor.objects.create(product=catalog, value="蓝色")
        pmc = get_user_model().objects.create_user("qa_accio_pmc", password=test_password)
        self.follower.user = pmc
        self.follower.save()
        pmc.user_permissions.add(*Permission.objects.filter(content_type__app_label="production_tasks",
            codename__in=["confirm_productiontask", "change_productiontask", "view_productiontask", "view_all_productiontask"]))
        self.assertFalse(self.user.is_superuser or pmc.is_superuser)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(cli, "ORIGIN", self.live_server_url), patch.object(cli, "state_dir", return_value=root / "session"):
                def run(args, *, stdin="", success=True):
                    output = io.StringIO()
                    with patch.object(sys, "stdin", io.StringIO(stdin)), redirect_stdout(output):
                        ret = cli.main(args)
                    self.assertNotIn(test_password, output.getvalue())
                    result = json.loads(output.getvalue())
                    self.assertEqual(ret == 0, success, result.get("error"))
                    return result

                def request(method, path, payload=None, *, etag=None, workbook=None, success=True):
                    args = ["request", method, path]
                    if payload is not None:
                        (root / "request.json").write_text(json.dumps(payload), encoding="utf-8")
                        args += ["--json-file", str(root / "request.json")]
                    if etag:
                        args += ["--if-match", etag]
                    if workbook:
                        args += ["--workbook", str(workbook)]
                    return run(args, success=success)

                def bind(user, password, success=True):
                    return run(["bind", "--username", user.username, "--password-stdin"], stdin=password + "\n", success=success)

                bind(self.user, test_password)
                before = {p.name: p.read_bytes() for p in (root / "session").iterdir() if p.is_file()}
                bind(pmc, uuid4().hex, success=False)
                self.assertEqual(before, {p.name: p.read_bytes() for p in (root / "session").iterdir() if p.is_file()})
                self.assertIn(self.user.username, json.dumps(run(["whoami"])))
                opts = request("GET", "/api/v1/production-tasks/options/?scope=full")["data"]
                currency = next(x["id"] for x in opts["currencies"] if x["code"] == "CNY")
                salesperson = next(x["id"] for x in opts["salespeople"] if x["employee_code"] == self.employee.employee_code)
                follower = next(x["id"] for x in opts["employees"] if x["employee_code"] == self.follower.employee_code)
                raw_material = RawMaterialInformation.objects.filter(category__category_name="五金", category__status="ACTIVE",
                     category__archived_at__isnull=True, archived_at__isnull=True, item_type="MATERIAL").select_related("unit").first()
                excel = root / "测试源表.xlsx"
                book = Workbook()
                book.active.title = "生产任务"
                book.active.append(["任务单号", "订单数量", "颜色"])
                book.active.append(["HT-98765419-1", 120, "蓝色"])
                materials = book.create_sheet("用料")
                materials.append(["物料编码", "单件用量"])
                materials.append([raw_material.material_number, 2])
                book.save(excel)
                book.close()
                book = load_workbook(excel, read_only=True, data_only=True)
                task_no, quantity, color = next(book["生产任务"].iter_rows(min_row=2, values_only=True))
                material_no, consumption = next(book["用料"].iter_rows(min_row=2, values_only=True))
                book.close()
                task_no = re.sub(r"^HT-(?=[0-9])", "HT", task_no)
                self.assertEqual(request("GET", "/api/v1/production-tasks/?search="+task_no)["data"], [])
                task = example("task.md", "products")
                reservation = request("POST", "/api/v1/production-tasks/reserve-contract-number/",
                                      {"order_date":task["order_date"]})["data"]
                task.update(task_number=task_no, contract_number=reservation["contract_number"],
                    contract_number_token=reservation["token"], salesperson_id=salesperson, currency_id=currency, follower_ids=[follower])
                task["products"][0].update(quantity=quantity, customer_color=color, unit_id=str(self.unit.pk), currency_id=currency)
                res = request("POST", "/api/v1/production-tasks/", task)
                self.assertEqual((res["status"],res["data"]["status"]), (201, "DRAFT"))
                task_url = "/api/v1/production-tasks/"+res["data"]["id"]+"/"
                product_id = res["data"]["products"][0]["id"]
                draft = {"production_task_product_id":product_id, "creation_method":"BLANK"}
                task_choices = request("GET", "/api/v1/boms/options/?" + urlencode({"task_q": task_no}))["data"]["production_task_products"]
                self.assertIn(product_id, [r["id"] for r in task_choices])
                # The employees use the ERP approval flow outside the Accio client.
                def staff_client(user):
                    staff = APIClient(enforce_csrf_checks=True)
                    staff.get("/api/auth/me/")
                    reply = staff.post("/api/auth/login/", {"username":user.username,"password":test_password},
                        format="json", HTTP_X_CSRFTOKEN=staff.cookies["csrftoken"].value)
                    self.assertEqual(reply.status_code,200)
                    return staff
                def approval(staff, action, body, tag):
                    return staff.post(task_url+action+"/",body,format="json",HTTP_IF_MATCH=tag,
                                      HTTP_X_CSRFTOKEN=staff.cookies["csrftoken"].value)
                # This is not an ERP template; the actual uploaded bytes must reach its parser and be rejected.
                preview = request("POST", "/api/v1/boms/preview-import/", {"production_task_product_id":product_id},
                                  workbook=excel, success=False)
                self.assertEqual(preview["status"],400,preview)
                reference = root / "已识别的 BOM 模板.xlsx"
                reference.write_bytes(bom_fixtures.BomApiTests.workbook_bytes(self, task_number=task_no).read())
                valid_preview = request("POST", "/api/v1/boms/preview-import/", {"production_task_product_id":product_id},
                                        workbook=reference)["data"]
                self.assertEqual(valid_preview["file_name"], reference.name)
                self.assertEqual(valid_preview["sheet_name"], "BOM数据")
                self.assertGreater(valid_preview["line_count"],0)
                candidates = request("GET","/api/v1/boms/hardware-materials/?"+urlencode({"q":material_no}))["data"]
                mat, = [r for r in candidates if r["material_number"] == material_no]
                raw_rows = request("GET", "/api/v1/raw-materials/?" + urlencode({"item_type": "MATERIAL", "q": material_no}))["data"]
                raw, = [r for r in raw_rows if r["material_number"] == material_no]
                self.assertEqual(raw["id"], mat["id"])
                # Lose the response after ERP has committed the real write.
                responses = []
                receive = http.client.HTTPConnection.getresponse
                def drop_create(conn):
                    response = receive(conn)
                    if response.status == 201:
                        responses.append(201)
                        response.read()
                        response.close()
                        raise http.client.RemoteDisconnected("test: response lost")
                    return response
                with patch.object(http.client.HTTPConnection,"getresponse",drop_create):
                    request("POST","/api/v1/boms/",draft,success=False)
                self.assertEqual(responses,[201])
                self.assertEqual(Bom.objects.count(),1)
                created, = request("GET","/api/v1/boms/?q="+task_no)["data"]
                url = "/api/v1/boms/"+created["id"]+"/"
                existing = request("GET",url)
                self.assertFalse(existing["data"]["product_information_confirmed"])
                product_rows = request("GET", "/api/v1/products/?" + urlencode({"q": self.product.product_number}))["data"]
                legacy_product, = [r for r in product_rows if r["product_number"] == self.product.product_number]
                self.assertEqual(request("GET", f"/api/v1/products/{legacy_product['id']}/")["data"]["id"], str(self.product.pk))
                catalog_row, = request("GET", "/api/v1/product-catalog/?q=ACCIO-CHAIR")["data"]
                catalog_detail = request("GET", f"/api/v1/product-catalog/{catalog_row['id']}/")["data"]
                choices = request("GET", "/api/v1/product-catalog/selection-options/")["data"]["products"]
                selected, = [p for p in choices if p["id"] == catalog_detail["id"]]
                selected_color, = [c for c in selected["colors"] if c["value"] == color]
                product_review = {"product_catalog_id": selected["id"], "product_selection": {
                    "catalog_version": selected["catalog_version"], "color_id": selected_color["id"], "material": selected["materials"][0]}}
                review_url = url + "confirm-product/"
                bind(pmc, test_password)
                self.assertEqual(request("POST", review_url, product_review, etag=existing["etag"], success=False)["status"], 403)
                bind(self.user, test_password)
                reviewed = request("POST", review_url, product_review, etag=existing["etag"])
                self.assertEqual(reviewed["status"], 200)
                self.assertNotEqual(reviewed["etag"], existing["etag"])
                self.assertEqual(request("POST", review_url, product_review, etag=existing["etag"], success=False)["status"], 412)
                existing = request("GET", url)
                self.assertEqual(existing["etag"], reviewed["etag"])
                self.assertTrue(existing["data"]["product_information_confirmed"])
                self.assertEqual(existing["data"]["status"], "PENDING_CONFIRMATION")
                self.assertEqual(existing["data"]["product_catalog_id"], selected["id"])
                self.assertEqual(existing["data"]["product_selection_snapshot"]["color_id"], selected_color["id"])
                payload = example("bom.md", "sections")
                payload["sections"][0]["id"] = existing["data"]["sections"][0]["id"]
                payload["sections"][1]["lines"][0].update(source_inventory_material_id=mat["id"],part_name=mat["material_name"],
                    unit=mat["unit_name"],specification=mat["specification"],unit_consumption=str(consumption))
                plan = request("POST",url+"material-save-preview/",payload,etag=existing["etag"])["data"]
                if plan["confirmation_token"]:
                    payload["confirmation_token"] = plan["confirmation_token"]
                self.assertEqual(request("PATCH",url,payload,etag=existing["etag"])["status"],200)
                detail = request("GET",url)["data"]
                self.assertEqual(detail["status"],"PENDING_CONFIRMATION")
                self.assertTrue(detail["product_information_confirmed"])
                line, = [line for section in detail["sections"] for line in section["lines"]]
                self.assertEqual(line["source_inventory_material_id"],mat["id"])
                self.assertEqual(Decimal(line["unit_consumption"]),Decimal(2))
                self.assertEqual(ProductionTask.objects.filter(task_number=task_no).count(),1)
                self.assertEqual(BomLine.objects.count(),1)
                current_task = request("GET", task_url)
                self.assertEqual(current_task["data"]["status"], "DRAFT")
                employee_client = staff_client(self.user)
                submitted = approval(employee_client, "submit", {}, current_task["etag"])
                self.assertEqual(submitted.status_code,200)
                decision = {"decision":"CONFIRM","follower_ids":[follower]}
                self.assertEqual(approval(employee_client, "pmc-decision", decision, submitted["ETag"]).status_code,403)
                approved = approval(staff_client(pmc), "pmc-decision", decision, submitted["ETag"])
                self.assertEqual(approved.data["data"]["status"],"READY")
                jar = CookieJar()
                cli.load(root / "session/session.json", jar)
                session, = [cookie for cookie in jar if cookie.name == "sessionid"]
                removed, _ = Session.objects.filter(session_key=session.value).delete()
                self.assertEqual(removed,1)
                self.assertEqual(request("GET","/api/v1/boms/",success=False)["status"],401)
                self.assertEqual(Bom.objects.count(),1)
