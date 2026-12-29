from django.test import SimpleTestCase
from django.urls import include, path
from drf_spectacular.generators import SchemaGenerator


ROOT = "/api/v1/material-catalog/"


class MaterialCatalogSchemaTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.schema = SchemaGenerator(patterns=[
            path("api/v1/", include("apps.material_catalog.api.urls")),
        ]).get_schema(public=True)

    def resolve(self, value):
        while "$ref" in value:
            value = self.schema["components"]["schemas"][value["$ref"].split("/")[-1]]
        return value

    def test_list_documents_actual_data_meta_envelope(self):
        operation = self.schema["paths"][ROOT]["get"]
        response = operation["responses"]["200"]
        body = self.resolve(response["content"]["application/json"]["schema"])
        self.assertEqual(set(body["properties"]), {"data", "meta"})
        self.assertEqual(body["properties"]["data"]["type"], "array")
        meta = self.resolve(body["properties"]["meta"])
        self.assertEqual(set(meta["properties"]), {"page", "page_size", "total", "total_pages"})
        self.assertEqual({parameter["name"] for parameter in operation["parameters"]}, {"category", "q", "page", "page_size"})

    def test_detail_writes_document_etag_and_required_if_match(self):
        paths = self.schema["paths"]
        for url, operations in paths.items():
            for method, operation in operations.items():
                if method not in {"get", "post", "put", "patch", "delete"}:
                    continue
                # 一批一起设位置不改单个档案的内容，不带版本号
                detail_response = url != f"{ROOT}places/" and (method != "get" or url == f"{ROOT}{{id}}/")
                if not detail_response:
                    continue
                with self.subTest(url=url, method=method):
                    success = "201" if url == ROOT and method == "post" else "200"
                    if (method, url) in {
                        ("delete", f"{ROOT}{{id}}/"), ("post", f"{ROOT}{{id}}/archive/"),
                    }:
                        success = "204"
                        self.assertIn("400", operation["responses"])
                    self.assertIn(success, operation["responses"])
                    if success != "204":
                        self.assertIn("ETag", operation["responses"][success].get("headers", {}))
                    if method != "get" and url != ROOT:
                        header = next(parameter for parameter in operation["parameters"] if parameter["name"] == "If-Match")
                        self.assertEqual(header["in"], "header")
                        self.assertTrue(header["required"])
                        self.assertIn("412", operation["responses"])
                        self.assertIn("428", operation["responses"])

    def test_archive_documents_optional_replacement_and_search_hint(self):
        operation = self.schema["paths"][f"{ROOT}{{id}}/archive/"]["post"]
        body = self.resolve(operation["requestBody"]["content"]["application/json"]["schema"])
        self.assertEqual(set(body["properties"]), {"replacement_catalog_id"})
        self.assertEqual(body["properties"]["replacement_catalog_id"]["format"], "uuid")
        self.assertNotIn("replacement_catalog_id", body.get("required", []))
        response = self.schema["paths"][ROOT]["get"]["responses"]["200"]
        listing = self.resolve(response["content"]["application/json"]["schema"])
        entry = self.resolve(listing["properties"]["data"]["items"])
        self.assertEqual(entry["properties"]["via_archived_name"]["type"], "boolean")

    def test_patch_documents_mandatory_boolean_and_structured_errors(self):
        operation = self.schema["paths"][f"{ROOT}{{id}}/"]["patch"]
        body = self.resolve(operation["requestBody"]["content"]["application/json"]["schema"])
        self.assertEqual(body["minProperties"], 1)
        self.assertEqual(set(body["properties"]), {"spray_enabled", "base_warehouse_id", "semi_warehouse_id"})
        self.assertEqual(body["properties"]["spray_enabled"]["type"], "boolean")
        self.assertFalse(body["additionalProperties"])
        for code in ("400", "401", "403", "404", "412", "428"):
            with self.subTest(code=code):
                error = self.resolve(operation["responses"][code]["content"]["application/json"]["schema"])
                self.assertIn("error", error["properties"])

    def test_unit_creation_documents_exclusive_id_or_name_and_required_scope(self):
        operation = self.schema["paths"][f"{ROOT}{{id}}/units/"]["post"]
        body = self.resolve(operation["requestBody"]["content"]["application/json"]["schema"])
        self.assertEqual(body["required"], ["scope"])
        self.assertEqual(body["oneOf"], [{"required": ["unit_id"]}, {"required": ["unit_name"]}])
        self.assertEqual(set(body["properties"]), {"scope", "unit_id", "unit_name"})

    def test_option_patch_documents_one_required_field_without_relationship_changes(self):
        for suffix, field in (("values/{value_id}/", "value"), ("units/{option_id}/", "unit_id")):
            with self.subTest(suffix=suffix):
                operation = self.schema["paths"][f"{ROOT}{{id}}/{suffix}"]["patch"]
                body = self.resolve(operation["requestBody"]["content"]["application/json"]["schema"])
                self.assertFalse(body["additionalProperties"])
                if field == "value":
                    # 原料普通颜色可带色卡身份，仍只要求 value，不允许改分区或父选项。
                    self.assertEqual(body["required"], ["value"])
                    self.assertEqual(body["properties"], {
                        "value": {"type": "string", "minLength": 1, "maxLength": 300},
                        "product_color_id": {"type": "string", "format": "uuid", "nullable": True},
                        "color_card": {"type": "string", "maxLength": 100},
                        "color_code": {"type": "string", "maxLength": 100},
                        "color_name": {"type": "string", "minLength": 1, "maxLength": 200},
                    })
                else:
                    self.assertEqual(set(body["properties"]), {"unit_id", "unit_name"})
                    self.assertEqual(body["oneOf"], [{"required": ["unit_id"]}, {"required": ["unit_name"]}])
                    self.assertEqual(body["properties"][field]["format"], "uuid")
