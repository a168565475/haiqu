from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.core.api.concurrency import etag_for_instance
from apps.organizations.models import Employee

from ..models import MaterialCatalog
from ..selectors import archived_replacements


ROOT = "/api/v1/material-catalog/"


def catalog(name, category="HARDWARE"):
    return MaterialCatalog.objects.create(name=name, category_key=category, template_key=category)


class ArchiveReplacementTests(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="archive_editor")
        self.employee = Employee.objects.create(user=user, employee_code="ARCHIVE_EDIT", display_name="目录维护员")
        user.user_permissions.set(Permission.objects.filter(
            content_type__app_label="material_catalog", codename__in=["view_materialcatalog", "change_materialcatalog"],
        ))
        self.client.force_authenticate(user)
        self.source = catalog("M旧称")
        self.target = catalog("新名称")
        self.url = f"{ROOT}{self.source.pk}/archive/"
        self.key = {"replacement_catalog_id": str(self.target.pk)}
        self.etag = {"HTTP_IF_MATCH": etag_for_instance(self.source)}

    def archive(self):
        response = self.client.post(self.url, self.key, format="json", **self.etag)
        self.assertEqual(response.status_code, 204, response.data)
        self.source.refresh_from_db()

    def test_archive_ranks_target_before_partial_matches_and_audits_only_source(self):
        other = catalog("A-M旧称")
        plastic = catalog("M旧称", "PLASTIC")
        original = self.target.updated_at
        self.archive()
        self.assertEqual(self.source.replacement_catalog_id, self.target.pk)
        self.assertIsNotNone(self.source.archived_at)
        self.assertEqual(self.source.archived_by_employee_id, self.employee.pk)
        self.target.refresh_from_db()
        self.assertEqual(self.target.updated_at, original)
        log = AuditLog.objects.get(object_type="MATERIAL_CATALOG", action="ARCHIVED", object_id=self.source.pk)
        self.assertEqual(log.actor_employee_id, self.employee.pk)
        self.assertEqual(log.after_data["replacement_catalog_id"], str(self.target.pk))
        self.assertEqual(log.after_data["replacement_catalog_name"], self.target.name)
        params = {"q": " m旧称 ", "category": "HARDWARE", "page_size": 1}
        page = self.client.get(ROOT, params).data
        self.assertEqual(page["meta"]["total"], 2)
        self.assertEqual(page["data"][0]["id"], str(self.target.pk))
        self.assertTrue(page["data"][0]["via_archived_name"])
        match = self.client.get(ROOT, {**params, "page": 2}).data["data"][0]
        self.assertEqual(match["id"], str(other.pk))
        self.assertNotIn("via_archived_name", match)
        self.assertEqual(self.client.get(ROOT, {**params, "category": "PLASTIC"}).data["data"][0]["id"], str(plastic.pk))
        self.assertFalse(archived_replacements(self.source.name, "PLASTIC").exists())
        self.assertFalse(archived_replacements("旧称").exists())
        self.assertEqual(archived_replacements(self.source.name).get(), self.target)

    def test_reused_old_name_cancels_text_mapping_but_known_source_id_stays_unambiguous(self):
        self.archive()
        live = catalog(self.source.name)
        self.assertFalse(archived_replacements(self.source.name).exists())
        rows = self.client.get(ROOT, {"q": self.source.name}).data["data"]
        self.assertEqual([r["id"] for r in rows], [str(live.pk)])
        self.assertEqual(archived_replacements("", "HARDWARE", archived_catalog_id=self.source.pk).get(), self.target)
        self.assertFalse(archived_replacements("", "PLASTIC", archived_catalog_id=self.source.pk).exists())
        self.assertFalse(archived_replacements("", archived_catalog_id=live.pk).exists())

    def test_archived_target_never_returned_or_followed_to_a_third_item(self):
        self.archive()
        self.assertEqual(self.client.delete(
            f"{ROOT}{self.target.pk}/", HTTP_IF_MATCH=etag_for_instance(self.target),
        ).status_code, 400)
        third = catalog("第三种写法")
        res = self.client.post(f"{ROOT}{self.target.pk}/archive/", {"replacement_catalog_id": str(third.pk)},
                               format="json", HTTP_IF_MATCH=etag_for_instance(self.target))
        self.assertEqual(res.status_code, 204)
        self.assertFalse(archived_replacements(self.source.name).exists())
        self.assertFalse(archived_replacements("", archived_catalog_id=self.source.pk).exists())
        self.assertEqual(archived_replacements(self.target.name).get(), third)

    def test_reject_self_other_category_missing_archived_and_unknown_parameters(self):
        inactive = catalog("失效档案")
        inactive.archived_at = timezone.now()
        inactive.save()
        for pk in (self.source.pk, catalog("别区", "PLASTIC").pk, uuid4(), inactive.pk, "bad"):
            with self.subTest(pk=pk):
                response = self.client.post(self.url, {"replacement_catalog_id": str(pk)}, format="json", **self.etag)
                self.assertEqual(response.status_code, 400)
                self.assertIn("replacement_catalog_id", response.data["error"]["field_errors"])
        self.assertEqual(self.client.post(self.url, {"name": "改名"}, format="json", **self.etag).status_code, 400)
        self.assertFalse(AuditLog.objects.filter(action="ARCHIVED", object_id=self.source.pk).exists())
        self.source.refresh_from_db()
        self.assertIsNone(self.source.archived_at)
        self.assertIsNone(self.source.replacement_catalog_id)

    def test_require_editor_csrf_and_current_version_and_keep_archive_without_mapping(self):
        self.assertEqual(self.client.post(self.url, self.key, format="json").status_code, 428)
        self.assertEqual(self.client.post(self.url, self.key, format="json", HTTP_IF_MATCH="stale").status_code, 412)
        browser = APIClient(enforce_csrf_checks=True)
        browser.force_login(self.employee.user)
        self.assertEqual(browser.post(self.url, self.key, format="json", **self.etag).status_code, 403)
        reader = get_user_model().objects.create_user(username="archive_viewer")
        Employee.objects.create(user=reader, employee_code="ARCHIVE_VIEW", display_name="目录查看员")
        reader.user_permissions.add(Permission.objects.get(
            content_type__app_label="material_catalog", codename="view_materialcatalog",
        ))
        client = APIClient()
        client.force_authenticate(reader)
        self.assertEqual(client.post(self.url, self.key, format="json", **self.etag).status_code, 403)
        self.assertEqual(self.client.post(self.url, {}, format="json", **self.etag).status_code, 204)
        self.assertEqual(self.client.post(self.url, self.key, format="json", **self.etag).status_code, 404)
        self.assertFalse(archived_replacements(self.source.name).exists())

    def test_failed_audit_rolls_back_archival_and_link(self):
        with patch("apps.material_catalog.editing.write_audit_log", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.client.post(self.url, self.key, format="json", **self.etag)
        self.source.refresh_from_db()
        self.assertIsNone(self.source.archived_at)
        self.assertIsNone(self.source.replacement_catalog_id)

    def test_database_rejects_links_on_active_catalogs_or_self_links(self):
        for target, archived_at in [(self.target, None), (self.source, timezone.now())]:
            with self.subTest(target=target), self.assertRaises(IntegrityError), transaction.atomic():
                MaterialCatalog.objects.filter(pk=self.source.pk).update(
                    replacement_catalog=target, archived_at=archived_at,
                )
