"""试点开关按真实登录、Bearer 请求和数据库结果核对，不复用测试类本身。"""
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from apps.assistant_api.models import AssistantToken
from apps.material_catalog.models import AiCatalogOrigin, MaterialAttributeValue, MaterialCatalog

from ..models import Bom, BomImportDraftReceipt, BomImportPolicy, BomStatus
from . import test_ai_catalog as ai
from . import test_bom_mcp as mcp
from .test_import_plan_drafts import DraftFixtures


@override_settings(DEBUG=True, FILE_VIRUS_SCAN_ENABLED=False, CACHES={
    name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    for name in ("default", "configuration", "wecom", "bom_import")
})
class McpPilotTests(DraftFixtures, APITestCase):
    rpc = mcp.BomMcpTests.rpc
    tool = mcp.BomMcpTests.tool
    checked = mcp.BomMcpTests.checked
    submit = mcp.BomMcpTests.submit
    enable_auto = mcp.BomMcpTests.enable_auto
    _history_line = mcp.BomMcpTests._history_line
    source = ai.AiCatalogTests.source
    grant = ai.AiCatalogTests.grant

    def setUp(self):
        super().setUp()
        self.policy, _ = BomImportPolicy.objects.get_or_create(singleton=True)
        self.policy.allowed_employees.clear()
        self.policy.ai_create_enabled = False
        self.policy.draft_only = True
        self.policy.save(update_fields=["ai_create_enabled", "draft_only"])
        self.assignment = mcp.assign(self.employee, "PILOT_OPERATOR")
        # 不沿用 DraftFixtures 的强制登录，MCP 每次都须实际认证。
        self.client = APIClient(enforce_csrf_checks=True)
        self.browser = APIClient()
        self.browser.force_login(self.user)

    def issue_body(self, revision="new"):
        return {"action": "issue", "role": str(self.assignment.role_profile_id), "revision": revision}

    def authorize(self):
        self.policy.allowed_employees.add(self.employee)
        page = self.browser.get(mcp.SETUP)
        self.assertEqual(page.status_code, 200)
        response = self.browser.post(mcp.SETUP, self.issue_body(page.context["revision"]))
        self.assertEqual(response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + response.context["secret"])
        self.rpc("ping")

    def upload(self):
        return self.client.post(mcp.ENDPOINT + "/upload", {
            "workbook": SimpleUploadedFile("合成.xlsx", mcp.workbook()),
        }, format="multipart")

    def test_empty_allowlist_denies_setup_issue_and_browser_upload(self):
        self.assertEqual(self.browser.get(mcp.SETUP).status_code, 403)
        self.assertEqual(self.browser.post(mcp.SETUP, self.issue_body()).status_code, 403)
        response = self.browser.post(mcp.SETUP, {
            "action": "upload", "workbook": SimpleUploadedFile("合成.xlsx", mcp.workbook()),
        }, format="multipart")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(AssistantToken.objects.filter(purpose=mcp.PURPOSE).exists())

    def test_session_import_actions_are_not_a_bypass_and_revoke_is_still_available(self):
        self.authorize()
        self.policy.allowed_employees.clear()
        for action in ("import-plans/build", "import-plans/check", "import-plans/save-draft",
                       "preview-import", "color-drafts"):
            with self.subTest(action=action):
                r = self.browser.post("/api/v1/boms/" + action + "/", {},
                                      format="json" if action.startswith("import-plans/") else "multipart")
                self.assertEqual(r.status_code, 403, r.data)
                self.assertIn("试点", str(r.data))
        page = self.browser.get(mcp.SETUP)
        self.assertContains(page, "试点", status_code=403)
        revoked = self.browser.post(mcp.SETUP, {"revision": page.context["revision"], "action": "revoke"})
        self.assertEqual(revoked.status_code, 200)
        self.rpc("ping", status=401)

    def test_other_employee_on_list_cannot_authorize_an_existing_token(self):
        other = self.employee_user("OTHER_PILOT").employee_profile
        self.policy.allowed_employees.add(other)
        token = AssistantToken.issue(self.employee, self.assignment.role_profile, purpose=mcp.PURPOSE, can_act=True)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + token)
        self.assertEqual(self.browser.get(mcp.SETUP).status_code, 403)
        self.assertEqual(self.upload().status_code, 403)
        self.rpc("tools/list", status=403)
        self.rpc("tools/call", {"name": "get_task_context", "arguments": {"task_number": self.task.task_number}},
                 status=403)

    def test_removal_blocks_all_requests_even_with_checked_plan_and_active_token(self):
        self.authorize()
        response = self.upload()
        self.assertEqual(response.status_code, 200)
        book = {"workbook_id": response.json()["workbook_id"]}
        self.assertEqual(self.tool("read_workbook", book)["name"], "合成.xlsx")
        self.enable_auto()
        ticket = self.checked()
        tools = self.rpc("tools/list")["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, mcp.NAMES)
        self.policy.allowed_employees.remove(self.employee)
        self.assertTrue(AssistantToken.objects.filter(employee=self.employee, purpose=mcp.PURPOSE,
                                                      revoked_at=None).exists())
        self.assertEqual(self.upload().status_code, 403)
        self.rpc("initialize", {"protocolVersion": "2025-11-25"}, status=403)
        self.rpc("notifications/initialized", notify=True, status=403)
        self.rpc("ping", status=403)
        self.rpc("tools/list", status=403)
        arguments = {"read_workbook": book, "save_bom_draft": ticket,
                     "readback_diff": {"idempotency_key": ticket["idempotency_key"]}}
        for tool in tools:
            name = tool["name"]
            with self.subTest(tool=name):
                self.rpc("tools/call", {"name": name, "arguments": arguments.get(name, {})}, status=403)
        self.assertFalse(Bom.objects.filter(production_task=self.task).exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())

    def test_draft_only_rejects_confirmation_tools_and_extra_fields_including_additional_tickets(self):
        self.authorize()
        self.enable_auto()
        ticket = self.checked()
        for name in ("verify", "verify_bom", "confirm", "confirm_bom", "confirm_product"):
            with self.subTest(tool=name):
                result = self.rpc("tools/call", {"name": name, "arguments": ticket})
                self.assertEqual(result["error"]["code"], -32602)
        for field, value in (("confirm_product", True), ("verify", True), ("status", "VERIFIED"),
                             ("draft_only", False), ("confirm_bom", True)):
            with self.subTest(field=field):
                self.tool("save_bom_draft", {**ticket, field: value}, error=400)
        extra = {"idempotency_key": str(uuid4()), "checked_id": uuid4().hex, "verify_bom": True}
        self.tool("save_bom_draft", {**ticket, "additional": [extra]}, error=400)
        self.assertFalse(Bom.objects.filter(production_task=self.task).exists())
        self.assertFalse(BomImportDraftReceipt.objects.exists())
        self.tool("save_bom_draft", ticket)
        receipt = self.tool("readback_diff", {"idempotency_key": ticket["idempotency_key"]})
        self.assertTrue(receipt["readback_diff"]["matched"])
        bom = Bom.objects.get(production_task=self.task)
        self.assertEqual(bom.status, BomStatus.PENDING_CONFIRMATION)
        self.assertIsNone(bom.confirmed_at)
        self.assertIsNone(bom.confirmed_by_employee_id)
        self.assertIsNone(bom.product_information_confirmed_at)
        self.assertIsNone(bom.product_information_confirmed_by_employee_id)

    def test_ai_off_keeps_tool_visible_but_neither_name_nor_option_can_be_created(self):
        self.grant("add", "change")
        self.authorize()
        names = {t["name"] for t in self.rpc("tools/list")["result"]["tools"]}
        self.assertIn("create_material_entry", names)
        requests = [
            {**self.source(), "template_key": "HARDWARE"},
            {**self.source("连接块"), "catalog_id": self.item["material_catalog_id"],
             "field_key": "specification", "value": "M8×18", "value_cell": "E8"},
        ]
        before = (MaterialCatalog.objects.count(), MaterialAttributeValue.objects.count())
        for args in requests:
            with self.subTest(kind="option" if "catalog_id" in args else "name"):
                result = self.tool("create_material_entry", args)
                self.assertEqual(result["decision"], "review")
                self.assertIn("人工", result["reason"])
                self.assertEqual((MaterialCatalog.objects.count(), MaterialAttributeValue.objects.count()), before)
                self.assertFalse(AiCatalogOrigin.objects.exists())
        # 同一令牌、同一份原格，开关变化要在下一次调用生效。
        self.policy.ai_create_enabled = True
        self.policy.save()
        created = self.tool("create_material_entry", requests[0])
        self.assertEqual(created["decision"], "created", created)
        self.policy.ai_create_enabled = False
        self.policy.save()
        review = self.tool("create_material_entry", {
            "extraction_id": requests[0]["extraction_id"], "sheet": "用料", "cell": "D8",
            "catalog_id": created["catalog_id"], "field_key": "specification", "value": "M8×18",
        })
        self.assertEqual(review["decision"], "review")
        self.assertFalse(MaterialAttributeValue.objects.filter(catalog_id=created["catalog_id"]).exists())
