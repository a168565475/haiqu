import io
import json
import re
import tarfile
import tempfile
import time
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APITestCase

from apps.ai_gateway.models import AIKey
from apps.core.local_sync import export, state
from apps.core.local_sync.load import SyncError, check_compatible, ensure_local, read_header, replace_data
from apps.mailer.models import OutboundMessage
from apps.organizations.models import Employee
from apps.wecom.models import WeComBinding

URL = "/api/v1/local-production-sync/"


class LocalSyncApiTests(APITestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        enabled = override_settings(LOCAL_PRODUCTION_SYNC_ROOT=self.root)
        enabled.enable()
        self.addCleanup(enabled.disable)
        self.note = self.root / "requests" / "request.json"

    def login(self, **extra):
        user = get_user_model().objects.create_user(username="local-sync-test", **extra)
        Employee.objects.create(user=user, employee_code="LOCAL-SYNC", display_name="同步测试")
        self.client.force_authenticate(user)

    def status(self, **value):
        (self.root / "status.json").write_text(json.dumps(value), encoding="utf-8")

    def test_production_has_no_such_endpoint(self):
        self.login(is_superuser=True)
        with override_settings(LOCAL_PRODUCTION_SYNC_ROOT=None):
            self.assertEqual(self.client.get(URL).status_code, 404)
            self.assertEqual(self.client.post(URL).status_code, 404)

    def test_only_superusers(self):
        self.assertIn(self.client.post(URL).status_code, (401, 403))
        self.login()
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertEqual(self.client.post(URL).status_code, 403)
        self.assertFalse(self.note.exists())

    def test_second_click_does_not_start_another(self):
        self.login(is_superuser=True)
        self.assertEqual(self.client.get(URL).data["data"], {"state": "idle"})
        first = self.client.post(URL)
        self.assertEqual(first.status_code, 202, first.data)
        note = self.note.read_text()
        again = self.client.post(URL)
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.data["data"]["id"], first.data["data"]["id"])
        self.assertEqual(self.note.read_text(), note)

    def test_unclaimed_note_is_taken_back(self):
        self.login(is_superuser=True)
        self.client.post(URL)
        self.note.write_text(json.dumps({"id": "old", "requested_at": time.time() - state.UNCLAIMED_SECONDS - 1}))
        data = self.client.get(URL).data["data"]
        self.assertEqual(data["state"], "failed")
        self.assertIn("没有改动", data["message"])
        self.assertFalse(self.note.exists())
        self.assertEqual(self.client.post(URL).status_code, 202)

    def test_reports_helper_progress_result_and_silence(self):
        self.login(is_superuser=True)
        self.status(id="a", state="running", step="正在读", updated_at=time.time())
        self.assertEqual(self.client.get(URL).data["data"], {"id": "a", "state": "running", "step": "正在读"})
        self.assertEqual(self.client.post(URL).status_code, 409)
        self.status(id="a", state="running", step="正在读", updated_at=time.time() - state.SILENT_SECONDS - 1)
        self.assertEqual(self.client.get(URL).data["data"]["state"], "failed")
        result = {"tasks": 1, "boms": 2, "rows": 3, "files": 4, "seconds": 5}
        self.status(id="a", state="done", result=result, updated_at=0)
        self.assertEqual(self.client.get(URL).data["data"], {"id": "a", "state": "done", "result": result})


class LocalSyncDataTests(TestCase):
    """在测试库里导出再装回去，走的是真的 PostgreSQL。"""

    def setUp(self):
        users = get_user_model().objects
        self.admin = users.create_superuser(username="admin", password="remote-admin")
        self.worker = users.create_user(username="worker", password="remote-worker")
        self.employee = Employee.objects.create(user=self.worker, employee_code="E-1", display_name="甲")
        self.binding = WeComBinding.objects.create(employee=self.employee, corp_id="corp", user_id="RealPerson",
                                                   source="MANUAL")
        self.queued = OutboundMessage.objects.create(idempotency_key="q", from_address="a@example.com",
                                                     to_address="b@example.com", subject="s")
        self.key = AIKey.objects.create(module="outreach", api_key_encrypted="top-secret-cipher", api_key_hint="hint99")

    def snapshot(self):
        output = io.BytesIO()
        with connection.cursor() as cursor:
            export.export_data(cursor, output)
        return output.getvalue()

    def replace(self, data):
        with transaction.atomic(), connection.cursor() as cursor:
            return replace_data(cursor, io.BytesIO(data))

    def test_secrets_never_leave_the_server(self):
        data = self.snapshot()
        for secret in (b"top-secret-cipher", b"hint99", b"RealPerson", self.worker.password.encode(),
                       self.admin.password.encode()):
            self.assertNotIn(secret, data)

    def test_replaces_everything_and_keeps_the_local_login(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval('haiqu_work_report_seq', 700)")
        data = self.snapshot()
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval('haiqu_work_report_seq', 5)")
            cursor.execute("SELECT setval('django_migrations_id_seq', 90000)")
        self.admin.set_password("local-admin")
        self.admin.save()
        Employee.objects.filter(pk=self.employee.pk).update(display_name="本机改过")
        extra = Employee.objects.create(employee_code="LOCAL-ONLY", display_name="本机测试")

        result = self.replace(data)

        self.assertGreater(result["rows"], 5)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.display_name, "甲")
        self.assertFalse(Employee.objects.filter(pk=extra.pk).exists())
        self.admin.refresh_from_db()
        self.worker.refresh_from_db()
        self.assertTrue(self.admin.check_password("local-admin"))
        self.assertFalse(self.worker.has_usable_password())
        self.queued.refresh_from_db()
        self.assertEqual(self.queued.status, "CANCELLED")
        self.binding.refresh_from_db()
        self.assertRegex(self.binding.user_id, r"^local-[0-9a-f]{16}$")
        self.key.refresh_from_db()
        self.assertEqual((self.key.api_key_encrypted, self.key.api_key_hint), ("", ""))
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval('haiqu_work_report_seq')")
            self.assertEqual(cursor.fetchone()[0], 701)
            cursor.execute("SELECT nextval('django_migrations_id_seq')")  # 本机留着的表接着用本机的编号
            self.assertEqual(cursor.fetchone()[0], 90001)
            cursor.execute("SHOW session_replication_role")
            self.assertEqual(cursor.fetchone()[0], "origin")

    def test_incomplete_data_changes_nothing(self):
        data = self.snapshot()
        Employee.objects.filter(pk=self.employee.pk).update(display_name="本机改过")
        for broken in (b"", data[:len(data) // 2], data[:-30]):
            with self.subTest(size=len(broken)), self.assertRaisesMessage(SyncError, "没有传完整"):
                self.replace(broken)
            self.employee.refresh_from_db()
            self.assertEqual(self.employee.display_name, "本机改过")

    def check(self, header, change=lambda header: None):
        header = json.loads(json.dumps(header))
        change(header)
        with connection.cursor() as cursor:
            check_compatible(cursor, header)

    def test_stops_when_versions_do_not_fit(self):
        header = read_header(io.BytesIO(self.snapshot()))
        rewriting = "ai_gateway.0001_not_on_disk"
        changes = (
            (lambda h: h["migrations"].append("inventory.9999_new"), "本机少了正式站已有的改动（inventory.9999_new）"),
            (lambda h: h["schema"]["employee"].pop("display_name"), "有些表的格式不一样，涉及 employee"),
            (lambda h: h["schema"]["employee"].update(gone=["text", False, False]), "涉及 employee"),
            (lambda h: h["schema"].update(gone={"id": ["bigint", True, False]}), "涉及 gone"),
        )
        for change, message in changes:
            with self.subTest(message), self.assertRaisesMessage(SyncError, message):
                self.check(header, change)
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO django_migrations (app, name, applied) VALUES (%s, %s, now())",
                           rewriting.split("."))
        with self.assertRaisesMessage(SyncError, f"本机多了正式站还没有的改动（{rewriting}）"):
            self.check(header)

    def test_local_may_be_ahead_with_columns_that_fill_themselves(self):
        """别的窗口在本机加了还没上线的新列、新表时，照常同步，新列用默认值。"""
        data = self.snapshot()
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("ALTER TABLE employee ADD COLUMN sync_new varchar(20) NOT NULL DEFAULT 'low', "
                           "ADD COLUMN sync_empty text")
            cursor.execute("CREATE TABLE sync_new_table (id bigint PRIMARY KEY, employee_id uuid REFERENCES employee)")
            cursor.execute("INSERT INTO sync_new_table VALUES (1, %s)", [self.employee.pk])
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        self.replace(data)
        with connection.cursor() as cursor:
            cursor.execute("SELECT DISTINCT sync_new, sync_empty FROM employee")
            self.assertEqual(cursor.fetchall(), [("low", None)])
            cursor.execute("SELECT count(*) FROM sync_new_table")
            self.assertEqual(cursor.fetchone()[0], 0)

    def test_needs_an_admin_who_can_log_in(self):
        data = self.snapshot()
        self.admin.set_unusable_password()
        self.admin.save()
        with self.assertRaisesMessage(SyncError, "没有能登录的管理员"):
            self.replace(data)

    def test_new_secret_like_columns_must_be_handled(self):
        """以后加了像凭证的列：要么被抹掉、要么整张表不下载、要么在这里写明为什么可以带。"""
        harmless = {
            "bom_attribute_alias.request_digest", "bom_import_draft_receipt.key_digest",
            "bom_import_draft_receipt.request_digest", "bom_nesting_job.analysis_digest",
            # 合同内容的指纹，用来看合同生成以后订单改没改过；抹掉了本机每份合同都会显示改过
            "biz_contract_version.digest",
        }
        suspicious = re.compile(r"cipher|encrypt|secret|passw|credential|api_?key|digest|cookie|webhook|(^|_)token$")
        with connection.cursor() as cursor:
            schema, cleared = export.read_schema(cursor), export.links_to_missing(cursor)
        leaking = [
            f"{table}.{column}" for table, columns in schema.items()
            if table not in export.NOT_DOWNLOADED | export.KEPT_LOCAL
            for column, (kind, required, _) in columns.items()
            if suspicious.search(column) and kind.split("(")[0] in export.TEXT_TYPES
            and export.column_value(table, column, kind, required, cleared) == export.quoted(column)
        ]
        self.assertEqual(set(leaking) - harmless, set())


class LocalSyncGuardTests(SimpleTestCase):
    def test_refuses_to_load_outside_the_local_erp(self):
        for values in ({"DEBUG": False, "LOCAL_PRODUCTION_SYNC_ROOT": Path("/tmp")},
                       {"DEBUG": True, "LOCAL_PRODUCTION_SYNC_ROOT": None}):
            with self.subTest(values), override_settings(**values), self.assertRaises(SyncError):
                ensure_local()

    def test_sends_only_files_inside_the_media_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            media = Path(folder) / "media"
            (media / "a").mkdir(parents=True)
            (media / "a" / "图.txt").write_text("好")
            (Path(folder) / "outside").write_text("no")
            self.assertEqual(export.list_files(media), {"a/图.txt": 3})
            output = io.BytesIO()
            export.send_files(media, ["a/图.txt", "../outside", "gone"], output)
            output.seek(0)
            with tarfile.open(fileobj=output) as archive:
                self.assertEqual(archive.getnames(), ["a/图.txt"])
