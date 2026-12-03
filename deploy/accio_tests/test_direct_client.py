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

from apps.boms.maintenance import match_maintenance_configuration
from apps.boms.models import Bom, BomLine
from apps.boms.workbook_import import parse_bom_workbook
from apps.boms.tests import test_bom_api as bom_fixtures
from apps.product_catalog.models import ProductCatalog, ProductCatalogCategory, ProductCatalogColor, ProductCatalogName
from apps.production_tasks.models import ProductionTask
from apps.production_tasks.tests import test_production_task_api as fixtures
from apps.products.models import RawMaterialInformation
from apps.reference_data.models import ProductColor, TubeCoatingColor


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
            "view_productcatalog", "view_productinformation", "view_rawmaterialinformation", "view_tubecoatingcolor",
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
                product_options = request("GET", "/api/v1/products/options/")["data"]
                item = product_options["items"][0]
                variant = {
                    "category": item["category_id"], "product_item": item["id"], "unit": product_options["units"][0]["id"],
                    "product_name": "测试扶手椅", "specification": "62*62*104cm", "scale": "CUSTOM",
                    "product_number": "QA-ACCIO-310", "product_code": "QA-CHAIR-310",
                }
                self.assertEqual(request("POST", "/api/v1/products/", variant, success=False)["status"], 403)
                self.user.user_permissions.add(Permission.objects.get(codename="add_productinformation"))
                new_product = request("POST", "/api/v1/products/", variant)
                self.assertEqual(new_product["status"], 201)
                saved_product = request("GET", f"/api/v1/products/{new_product['data']['id']}/")["data"]
                self.assertEqual({key: saved_product[key] for key in variant}, variant)
                self.assertEqual(request("POST", "/api/v1/products/", variant, success=False)["status"], 400)
                self.assertEqual(request("GET", "/api/v1/products/?q=QA-CHAIR-310")["data"], [saved_product])
                opts = request("GET", "/api/v1/production-tasks/options/?scope=full")["data"]
                currency = next(x["id"] for x in opts["currencies"] if x["code"] == "CNY")
                salesperson = next(x["id"] for x in opts["salespeople"] if x["employee_code"] == self.employee.employee_code)
                follower = next(x["id"] for x in opts["employees"] if x["employee_code"] == self.follower.employee_code)
                raw_options = request("GET", "/api/v1/raw-materials/options/")["data"]
                hardware = next(c for c in raw_options["categories"] if c["item_type"] == "MATERIAL" and c["category_name"] == "五金")
                unit = next(u for u in raw_options["units"] if u["unit_name"] == "个")
                warehouse = raw_options["warehouses"][0]
                material = {
                    "item_type": "MATERIAL", "category": hardware["id"], "unit": unit["id"],
                    "material_name": "测试螺母", "specification": "M6",
                    "material": "铁", "warehouse_number": warehouse["warehouse_number"], "warehouse_name": warehouse["warehouse_name"],
                }
                self.assertEqual(request("POST", "/api/v1/raw-materials/", material, success=False)["status"], 403)
                self.user.user_permissions.add(Permission.objects.get(codename="add_rawmaterialinformation"))
                created_material = request("POST", "/api/v1/raw-materials/", material)
                self.assertEqual(created_material["status"], 201)
                self.assertNotIn("material_number", created_material["data"])
                material_id = created_material["data"]["id"]
                saved_material = request("GET", f"/api/v1/raw-materials/{material_id}/")["data"]
                self.assertNotIn("material_number", saved_material)
                self.assertEqual({key: saved_material[key] for key in material}, material)
                self.assertTrue(RawMaterialInformation.objects.filter(pk=material_id, item_type="MATERIAL").exists())
                aux_category = next(c for c in raw_options["categories"] if c["item_type"] == "MATERIAL" and c["category_name"] == "辅料")
                meter = next(u for u in raw_options["units"] if u["unit_name"] == "米")
                aux = request("POST", "/api/v1/raw-materials/", {
                    **material, "category": aux_category["id"], "unit": meter["id"],
                    "material_name": "测试珍珠棉", "material": "珍珠棉", "specification": "1.2米门幅/4mm厚",
                })["data"]
                raw_collection = "/api/v1/raw-materials/"
                categories = {r["category_name"]: r["id"] for r in raw_options["categories"] if r["item_type"] == "MATERIAL"}
                root_unit = next(u for u in raw_options["units"] if u["unit_name"] == "根")
                tube_specs = {"diameter": "19", "thickness": "0.7", "length": "6000mm"}
                pipe = request("POST", raw_collection, {**material, **tube_specs, "category": categories["管材"],
                    "unit": root_unit["id"], "material_name": "测试钢圆管", "specification": "Φ19*0.7*6000"})["data"]
                self.assertEqual({key: pipe[key] for key in tube_specs}, tube_specs)
                fabric = request("POST", raw_collection, {**material, "category": categories["面料"], "unit": meter["id"],
                    "material_name": "测试椅面布", "specification": "300*300D", "material": "PE", "width": "1.5"})["data"]
                fabric_url = raw_collection + fabric["id"] + "/"
                first = request("GET", fabric_url)
                self.assertEqual(first["data"]["width"], "1.5")
                self.assertIsNone(first["data"]["gram_weight_gsm"])
                self.assertEqual(request("PATCH", fabric_url, {"gram_weight_gsm": 180}, etag=first["etag"], success=False)["status"], 403)
                self.user.user_permissions.add(Permission.objects.get(codename="change_rawmaterialinformation"))
                self.assertEqual(request("PATCH", fabric_url, {"gram_weight_gsm": 180}, etag=first["etag"])["status"], 200)
                self.assertEqual(request("PATCH", fabric_url, {"gram_weight_gsm": 200}, etag=first["etag"], success=False)["status"], 412)
                self.assertEqual(Decimal(request("GET", fabric_url)["data"]["gram_weight_gsm"]), 180)
                self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="material_catalog",
                    codename__in=["view_materialcatalog", "add_materialcatalog", "change_materialcatalog"]))
                catalog_fabric = request("POST", "/api/v1/material-catalog/",
                    {"category_key": "FABRIC", "template_key": "COTTON", "name": fabric["material_name"]})
                self.assertEqual(catalog_fabric["status"], 201)
                catalog_url = f"/api/v1/material-catalog/{catalog_fabric['data']['id']}/"
                catalog_record = request("GET", catalog_url)
                added = request("POST", catalog_url + "values/", {"scope": "BASE", "field_key": "width", "value": "1.65"},
                                etag=catalog_record["etag"])
                self.assertEqual(added["status"], 200)
                gram = request("POST", catalog_url + "values/", {"scope": "BASE", "field_key": "gram_weight", "value": "160"},
                               etag=added["etag"])
                colors_url = "/api/v1/reference-data/product-colors/"
                self.user.user_permissions.add(*Permission.objects.filter(codename__in=[
                    "view_productcolor", "add_productcolor", "change_productcolor", "change_productcatalog"]))
                shade = request("POST", colors_url, {"color_card": "QA_色卡", "color_code": "23", "color_name": "初始灰"})["data"]
                shade_url = colors_url + shade["id"] + "/"
                self.assertEqual(request("POST", shade_url, {}, success=False)["status"], 0)
                request("PATCH", shade_url, {"color_name": "已核灰"}, etag=request("GET", shade_url)["etag"])
                shade = request("GET", shade_url)["data"]
                self.assertEqual(shade["color_name"], "已核灰")
                self.assertIn(shade["id"], [r["id"] for r in request("GET", colors_url + "?q=QA_色卡")["data"]])
                shade_fields = {k: shade[k] for k in ("color_card", "color_code", "color_name")}
                named_color = request("POST", catalog_url + "values/", {"scope": "BASE", "field_key": "color",
                    "value": shade["color_name"], "product_color_id": shade["id"], **shade_fields}, etag=gram["etag"])
                request("POST", catalog_url + "units/", {"scope": "BASE", "unit_id": meter["id"]}, etag=named_color["etag"])
                fabric_choice = request("GET", catalog_url)["data"]
                self.assertIn(("width", "1.65"), [(v["field_key"], v["value"]) for v in fabric_choice["values"]])
                semi_category = next(c for c in raw_options["categories"] if c["item_type"] == "SEMI_FINISHED")
                semi = request("POST", "/api/v1/raw-materials/", {
                    **material, "item_type": "SEMI_FINISHED", "category": semi_category["id"],
                    "material_name": "测试库存半成品", "specification": "M6", "material": "铁",
                })["data"]
                self.assertNotIn("material_number", semi)
                self.assertEqual(request("GET", f"/api/v1/raw-materials/{semi['id']}/")["data"], semi)
                semi_count = RawMaterialInformation.objects.filter(item_type="SEMI_FINISHED").count()
                excel = root / "测试源表.xlsx"
                book = Workbook()
                book.active.title = "生产任务"
                book.active.append(["任务单号", "订单数量", "颜色"])
                book.active.append(["HT-98765419-1", 120, "蓝色"])
                materials = book.create_sheet("用料")
                materials.append(["物料名称", "单件用量"])
                materials.append([saved_material["material_name"], 2])
                weights = book.create_sheet("实测重量")
                weights.append(["原管 kg/6米整根", "铆钉 g/颗"])
                weights.append([1.82, 4.8])
                finishes = book.create_sheet("用料颜色")
                finishes.append(["铆钉表面", "管材及五金喷塑"])
                finishes.append(["镀黑锌", "黑色哑光"])
                book.save(excel)
                book.close()
                book = load_workbook(excel, read_only=True, data_only=True)
                task_no, quantity, color = next(book["生产任务"].iter_rows(min_row=2, values_only=True))
                material_name, consumption = next(book["用料"].iter_rows(min_row=2, values_only=True))
                bar_weight, rivet_grams = next(book["实测重量"].iter_rows(min_row=2, values_only=True))
                rivet_finish, spray_finish = next(book["用料颜色"].iter_rows(min_row=2, values_only=True))
                book.close()
                ProductColor.objects.get_or_create(color_card="", color_code="", color_name="黑锌")
                TubeCoatingColor.objects.get_or_create(color_name="黑色")
                # Start with the near match only; migrations may already seed the exact coating.
                TubeCoatingColor.objects.filter(color_name=spray_finish).update(color_name="QA旧涂层")
                reference = root / "已识别的 BOM 模板.xlsx"
                template = load_workbook(bom_fixtures.BomApiTests.workbook_bytes(self, task_number=task_no.replace("HT-", "HT")))
                sheet = template["BOM数据"]
                for cell, value in {"A11": 2, "D11": "塑粉", "E11": spray_finish, "K11": "公斤"}.items():
                    sheet[cell] = value
                template.save(reference)
                template.close()
                parsed = parse_bom_workbook(reference, reference.name)
                powder, = [row for section in parsed["sections"] for row in section["lines"] if row["part_name"] == "塑粉"]
                self.assertEqual((powder["source_row_number"], powder["specification"], powder["unit"]), (11, spray_finish, "公斤"))
                missing_powder = {"field": "涂层颜色", "value": spray_finish}
                # Workbook maintenance uses substring matching; 黑色 alone suppresses the preview warning.
                self.assertNotIn(missing_powder, match_maintenance_configuration(parsed)["unmatched_values"])
                spray_command = ["bom-color", "spray", spray_finish]
                self.assertEqual(run([*spray_command, "--create"], success=False)["status"], 403)
                self.user.user_permissions.add(Permission.objects.get(codename="add_tubecoatingcolor"))
                verified = {}
                for kind, target, model in (("product", rivet_finish, ProductColor), ("spray", spray_finish, TubeCoatingColor)):
                    args = ["bom-color", kind, target]
                    self.assertEqual(run(args)["data"]["outcome"], "missing")
                    created = run([*args, "--create"])
                    self.assertEqual((created["status"], created["data"]["outcome"]), (201, "created"))
                    found = run([*args, "--create"])
                    self.assertEqual((found["status"], found["data"]["outcome"]), (200, "found"))
                    entry = found["data"]["color"]
                    self.assertEqual((entry["color_name"], entry["id"]), (target, created["data"]["color"]["id"]))
                    self.assertEqual(model.objects.filter(color_name=target).count(), 1)
                    verified[kind] = entry
                self.assertEqual((verified["product"]["color_card"], verified["product"]["color_code"]), ("", ""))
                self.assertNotIn(missing_powder, match_maintenance_configuration(parsed)["unmatched_values"])
                twin_shades = [request("POST", colors_url, {"color_card": card, "color_code": "1", "color_name": "同名灰样"})["data"]["id"]
                               for card in ("QA甲", "QA乙")]
                ambiguous = run(["bom-color", "product", "同名灰样", "--create"])["data"]
                self.assertEqual(ambiguous["outcome"], "ambiguous")
                self.assertCountEqual([c["id"] for c in ambiguous["candidates"]], twin_shades)
                self.assertEqual(ProductColor.objects.filter(color_name="同名灰样").count(), 2)
                selected = run(["bom-color", "product", "同名灰样", "--card", "QA乙", "--code", "1"])["data"]
                self.assertEqual(selected["color"]["id"], twin_shades[1])
                bar_weight = str(bar_weight)
                rivet_kg = str(Decimal(str(rivet_grams)) / 1000)
                rivet = request("POST", raw_collection, {**material, "material_name": "测试扁圆头半空心铆钉",
                    "specification": "Φ5×30", "weight_kg": rivet_kg, "color": verified["product"]["id"]})["data"]
                rivet_url = raw_collection + rivet["id"] + "/"
                stored_rivet = request("GET", rivet_url)["data"]
                self.assertEqual((stored_rivet["color"], stored_rivet["color_name"]), (verified["product"]["id"], rivet_finish))
                pipe_url = raw_collection + pipe["id"] + "/"
                request("PATCH", pipe_url, {"weight_kg": bar_weight}, etag=request("GET", pipe_url)["etag"])
                self.assertEqual(Decimal(request("GET", rivet_url)["data"]["weight_kg"]), Decimal(rivet_kg))
                self.assertEqual(Decimal(request("GET", pipe_url)["data"]["weight_kg"]), Decimal(bar_weight))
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
                self.assertEqual(request("POST", task_url, {}, success=False)["status"], 0)
                request("PATCH", task_url, {"order_tolerance_percent": "2.75"}, etag=res["etag"])
                updated_task = request("GET", task_url)["data"]
                self.assertEqual(Decimal(updated_task["order_tolerance_percent"]), Decimal("2.75"))
                self.assertEqual(updated_task["products"][0]["id"], product_id)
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
                valid_preview = request("POST", "/api/v1/boms/preview-import/", {"production_task_product_id":product_id},
                                        workbook=reference)["data"]
                self.assertEqual(valid_preview["file_name"], reference.name)
                self.assertEqual(valid_preview["sheet_name"], "BOM数据")
                self.assertGreater(valid_preview["line_count"],0)
                self.assertNotIn(missing_powder, valid_preview["maintenance"]["unmatched_values"])
                preview_powder, = [row for section in valid_preview["sections"] for row in section["preview_rows"]
                                   if row["material_name"] == "塑粉"]
                self.assertEqual((preview_powder["source_row_number"], preview_powder["specification"], preview_powder["unit"]),
                                 (11, spray_finish, "公斤"))
                candidates = request("GET", "/api/v1/boms/hardware-materials/?" + urlencode({"q": material_name}))["data"]
                mat, = [row for row in candidates if row["id"] == material_id]
                raw_rows = request("GET", "/api/v1/raw-materials/?" + urlencode({"item_type": "MATERIAL", "q": material_name}))["data"]
                raw, = [row for row in raw_rows if row["id"] == material_id]
                self.assertNotIn("material_number", raw)
                self.assertEqual(raw["material_name"], mat["material_name"])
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
                product_catalog_url = f"/api/v1/product-catalog/{catalog_row['id']}/"
                request("POST", product_catalog_url + "colors/", {"value": shade["color_name"]},
                        etag=request("GET", product_catalog_url)["etag"])
                catalog_detail = request("GET", product_catalog_url)["data"]
                self.assertIn(shade["color_name"], [c["value"] for c in catalog_detail["colors"]])
                choices = request("GET", "/api/v1/product-catalog/selection-options/")["data"]["products"]
                selected, = [p for p in choices if p["id"] == catalog_detail["id"]]
                self.assertEqual(catalog_detail["catalog_version"], selected["catalog_version"])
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
                cutting = example("bom.md", "cut_piece")
                source_key = str(uuid4())
                source = dict(cutting["source"], client_key=source_key, source_inventory_material_id=aux["id"],
                              part_name=aux["material_name"], unit=aux["unit_name"], specification=aux["specification"])
                by_title = {section["title"]: section["lines"] for section in payload["sections"]}
                for group in ("hardware", "plastic", "packaging", "semi-finished"):
                    self.assertEqual(request("GET", f"/api/v1/boms/{group}-material-groups/")["status"], 200)
                self.assertIn("crafts", request("GET", "/api/v1/boms/material-selection-options/")["data"])
                self.assertEqual(request("GET", "/api/v1/reference-data/tube-coating-colors/")["status"], 200)
                flow = request("POST", "/api/v1/boms/material-flow-preview/", {
                    "kind": "FABRIC", "order_quantity": str(quantity), "unit_consumption": "0.56"})["data"]
                self.assertEqual(Decimal(flow["suggested_purchase_meters"]), quantity * Decimal("0.56"))
                tube_input = {"tube_shape": "圆管", "tube_diameter": "19", "tube_thickness": "0.7",
                    "length_value": "500", "tube_cut_piece_count": "12", "source_raw_bar_length_m": "6"}
                tube = request("POST", "/api/v1/boms/tube-calculation-preview/", tube_input)["data"]
                by_title["五金件"][0]["powder_coating_color"] = verified["spray"]["color_name"]
                pipe_line = {**tube_input, "tube_coating_color": verified["spray"]["color_name"], "material": pipe["material"], "source_inventory_material_id": pipe["id"],
                    "specification": pipe["specification"], "unit_consumption": "2"}
                by_title["管材类"].append({**pipe_line, "part_name": "后座管", "recalculate_tube_metrics": True,
                    "expected_tube_formula_version": tube["formula_version"]})
                by_title["管材类"].append({**pipe_line, "part_name": "实测原管", "manual_tube_metrics": True,
                    "purchase_unit_weight_kg": tube["purchase_unit_weight_kg"], "coating_unit_area_sqm": tube["coating_unit_area_sqm"],
                    "long_material_unit_weight_kg": bar_weight})
                rivet_input = {"kind": "RIVET_GB873_STEEL", "material": rivet["material"], "specification": rivet["specification"]}
                hardware_weight = request("POST", "/api/v1/boms/hardware-weight-preview/", rivet_input)["data"]
                self.assertEqual(hardware_weight["calculation_snapshot"]["method"], "STANDARD_TABLE")
                self.assertEqual(Decimal(hardware_weight["unit_weight_g"]), 1000 * Decimal(hardware_weight["unit_material_weight_kg"]))
                rivet_line = {"part_name": rivet["material_name"], "material": rivet["material"], "specification": rivet["specification"],
                    "source_inventory_material_id": rivet["id"], "hardware_color": stored_rivet["color_name"],
                    "unit": unit["unit_name"], "unit_consumption": "2"}
                by_title["五金件"].append({**rivet_line, "hardware_weight_mode": "AUTO", "hardware_weight_input": rivet_input})
                by_title["五金件"].append({**rivet_line, "hardware_weight_mode": "MANUAL", "unit_material_weight_kg": rivet["weight_kg"]})
                by_title["面料类"].append({"source_inventory_material_id": fabric["id"], "part_name": fabric["material_name"],
                    "unit": meter["unit_name"], "specification": fabric["specification"], "unit_consumption": "0.56"})
                face_key = str(uuid4())
                option, = [v for v in fabric_choice["values"] if v["field_key"] == "color" and v.get("product_color_id") == shade["id"]]
                color_identity = {k: option[k] for k in ("product_color_id", "color_card", "color_code", "color_name")}
                catalog_attributes = {"width": "1.65", "gram_weight": "160", "color": option["value"]}
                by_title["面料类"].append({"part_name": fabric_choice["name"], "client_key": face_key, "material_catalog_id": fabric_choice["id"], "material_selection": {
                    "catalog_version": fabric_choice["updated_at"], "scope": "BASE", "processing_state": "RAW",
                    "attributes": catalog_attributes, "unit_id": meter["id"], **color_identity}, "unit_consumption": "1"})
                by_title["辅料类"].append(source)
                expected_parents = {}
                for part_name, piece_count in (("椅面", 12), ("扶手", 7), ("外袋", 4)):
                    part_key = str(uuid4())
                    by_title["裁剪明细"].append(dict(cutting["sewn_part"], client_key=part_key, part_name=part_name,
                        fabric_source_client_key=face_key, specification="50×60cm"))
                    for n in range(1, piece_count + 1):
                        piece_name = f"{part_name}测试裁片{n}"
                        expected_parents[piece_name] = part_name
                        by_title["裁剪明细"].append(dict(cutting["cut_piece"], part_name=piece_name,
                            parent_part_client_key=part_key, fabric_source_client_key=source_key))
                selection = by_title["面料类"][-1]["material_selection"]
                selection["color_name"] = "与色档不符"
                for method, endpoint in (("POST", url + "material-save-preview/"), ("PATCH", url)):
                    rejected = request(method, endpoint, payload, etag=existing["etag"], success=False)
                    self.assertEqual(rejected["status"], 400)
                    self.assertIn("面料类第 2 行", rejected["error"]["field_errors"]["color_name"])
                self.assertEqual(request("GET", url)["etag"], existing["etag"])
                selection["color_name"] = color_identity["color_name"]
                plan = request("POST",url+"material-save-preview/",payload,etag=existing["etag"])["data"]
                self.assertEqual(plan["new_materials"], [])
                if plan["confirmation_token"]:
                    payload["confirmation_token"] = plan["confirmation_token"]
                self.assertEqual(request("PATCH",url,payload,etag=existing["etag"])["status"],200)
                detail = request("GET",url)["data"]
                self.assertEqual(detail["status"],"PENDING_CONFIRMATION")
                self.assertTrue(detail["product_information_confirmed"])
                saved_sections = {s["title"]: s["lines"] for s in detail["sections"]}
                line, = [row for row in saved_sections["五金件"] if row["source_inventory_material_id"] == material_id]
                self.assertEqual(line["source_inventory_material_id"], material_id)
                self.assertEqual(Decimal(line["unit_consumption"]),Decimal(2))
                self.assertEqual(line["powder_coating_color"], spray_finish)
                rivet_rows = {row["hardware_weight_mode"]: row for row in saved_sections["五金件"] if row["source_inventory_material_id"] == rivet["id"]}
                for mode, value, method in (("AUTO", hardware_weight["unit_material_weight_kg"], "STANDARD_TABLE"),
                                             ("MANUAL", rivet_kg, "MANUAL")):
                    self.assertEqual((rivet_rows[mode]["hardware_color"], rivet_rows[mode]["powder_coating_color"]), (rivet_finish, ""))
                    self.assertEqual(Decimal(rivet_rows[mode]["unit_material_weight_kg"]), Decimal(value))
                    self.assertEqual(rivet_rows[mode]["hardware_weight_snapshot"]["method"], method)
                saved_pipe, = [row for row in saved_sections["管材类"] if not row["manual_tube_metrics"]]
                manual_pipe, = [row for row in saved_sections["管材类"] if row["manual_tube_metrics"]]
                for row in (saved_pipe, manual_pipe):
                    self.assertEqual(row["tube_coating_color"], spray_finish)
                    for field in ("coating_unit_area_sqm", "purchase_unit_weight_kg"):
                        self.assertEqual(Decimal(row[field]), Decimal(tube[field]))
                    self.assertEqual(Decimal(row["tube_unit_weight_kg"]), Decimal(tube["purchase_unit_weight_kg"]))
                self.assertEqual(Decimal(saved_pipe["long_material_unit_weight_kg"]), Decimal(tube["long_material_unit_weight_kg"]))
                self.assertEqual(Decimal(manual_pipe["long_material_unit_weight_kg"]), Decimal(bar_weight))
                self.assertNotEqual(Decimal(bar_weight), Decimal(tube["long_material_unit_weight_kg"]))
                self.assertEqual(Decimal(request("GET", pipe_url)["data"]["weight_kg"]), Decimal(bar_weight))
                self.assertEqual(Decimal(request("GET", rivet_url)["data"]["weight_kg"]), Decimal(rivet_kg))
                self.assertEqual(saved_pipe["source_inventory_material_id"], pipe["id"])
                for key, value in tube_specs.items():
                    self.assertEqual(saved_pipe["inventory_specification_attributes"][key], value)
                catalog_line, = [r for r in saved_sections["面料类"] if r["material_catalog_id"]]
                self.assertEqual(catalog_line["material_catalog_id"], fabric_choice["id"])
                self.assertEqual({k: catalog_line["material_selection_snapshot"][k] for k in color_identity}, color_identity)
                self.assertEqual(catalog_line["material_selection_snapshot"]["attributes"], catalog_attributes)
                saved_fabric, = [r for r in saved_sections["面料类"] if r["source_inventory_material_id"]]
                self.assertEqual(saved_fabric["source_inventory_material_id"], fabric["id"])
                self.assertEqual(saved_fabric["inventory_specification_attributes"]["width"], "1.5")
                self.assertEqual(Decimal(saved_fabric["inventory_specification_attributes"]["gram_weight_gsm"]), 180)
                saved_aux, = saved_sections["辅料类"]
                sewn_parts = [row for row in saved_sections["裁剪明细"] if row["component_kind"] == "SEWN_PART"]
                parts = {row["id"]: row["part_name"] for row in sewn_parts}
                for row in sewn_parts:
                    self.assertEqual(row["fabric_source_line_id"], catalog_line["id"])
                    self.assertEqual(row["specification"], "50×60cm")
                pieces = [row for row in saved_sections["裁剪明细"] if row["component_kind"] == "CUT_PIECE"]
                self.assertEqual(len(pieces), 23)
                self.assertEqual({row["part_name"]: parts[row["parent_part_id"]] for row in pieces}, expected_parents)
                for row in pieces:
                    self.assertEqual(row["fabric_source_line_id"], saved_aux["id"])
                    self.assertEqual(row["specification"], cutting["cut_piece"]["specification"])
                    self.assertIsNone(row["source_cutting_material_id"])
                self.assertEqual(RawMaterialInformation.objects.filter(item_type="SEMI_FINISHED").count(), semi_count)
                self.assertEqual(ProductionTask.objects.filter(task_number=task_no).count(),1)
                self.assertEqual(BomLine.objects.count(), 34)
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
