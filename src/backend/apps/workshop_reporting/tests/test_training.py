from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from ..training_launch import unsign_grant

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.workshop_config.models import Workshop

from ..training import new_revision, read_campaign, sample_path, write_campaign
from ..training_snapshot import DIRECTORS


BASE = "/api/workshop-training/"


@override_settings(MODULE_ACCESS_ENABLED=False, CONFIRMED_ROLE_POLICY_ENABLED=False)
class TrainingTests(TestCase):
    def setUp(self):
        self.enterContext(override_settings(MEDIA_ROOT=self.enterContext(TemporaryDirectory())))
        self.members = {}
        self.people = {}
        for category, code in DIRECTORS.items():
            user = get_user_model().objects.create_user(username=category)
            workshop, _ = Workshop.objects.get_or_create(name=PLAN_WORKSHOP_NAMES[category])
            employee = Employee.objects.create(user=user, employee_code=category, workshop=workshop, display_name="主管")
            group = Group.objects.create(name="training-" + category)
            role, _ = RoleProfile.objects.get_or_create(role_code=code, defaults={"display_name": code, "auth_group": group})
            EmployeeRoleAssignment.objects.create(role_profile=role, employee=employee, effective_from=timezone.now())
            user.user_permissions.add(*Permission.objects.filter(codename__in=[
                "view_all_productionschedule", "view_all_workreport", "view_workreport", "add_workreport"]))
            self.people[category] = employee
            self.members[str(employee.pk)] = {"user": user.pk, "training": {
                "workshop": category, "taskNumber": "HT26170", "operations": ["示例工序"], "materialRows": [{"name": "料", "specification": "",
                "unit": "个", "key": "id"}], "warehouseStock": [{"key": "id", "unit": "个", "quantity": "2", "quality": "AVAILABLE"}]},
                                              "rev": new_revision(), "completed": {}}
        self.etag = new_revision()
        write_campaign({"etag": self.etag, "members": self.members})
        self.client.force_login(self.people["METAL"].user)

    def post_lesson(self, lesson, answers, rev, client=None):
        return (client or self.client).post(BASE + "progress/", content_type="application/json",
                                          data={"lessonId": lesson, "answers": answers, "rev": rev})

    @override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "erp.example"])
    def test_plan_entry_is_scoped_to_local_workshop_and_campaign(self):
        def available(category, host="localhost"):
            return self.client.get(BASE, {"availability": "1", "workshop": category}, HTTP_HOST=host).json()["available"]

        self.assertTrue(available("METAL"))
        self.assertFalse(available("SEWING"))
        self.assertFalse(available("METAL", "erp.example"))
        self.assertEqual(self.client.get(BASE, {"availability": "1", "workshop": "OTHER"}, HTTP_HOST="localhost").status_code, 400)
        self.client.force_login(get_user_model().objects.create_superuser(username="admin"))
        self.assertTrue(available("ASSEMBLY"))
        self.assertFalse(available("ASSEMBLY", "erp.example"))
        with override_settings(DEBUG=False):
            self.assertFalse(available("METAL"))
        del self.members[str(self.people["ASSEMBLY"].pk)]
        write_campaign({"etag": self.etag, "members": self.members})
        self.assertFalse(available("ASSEMBLY"))
        sample_path().unlink()
        self.assertFalse(available("METAL"))

    @override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "testserver"])
    def test_scope_prerequisites_and_resume_from_another_device(self):
        self.assertEqual(self.client.get(BASE + "?availability=1", HTTP_HOST="localhost").json(), {"available": True})
        self.assertEqual(self.client.get(BASE + "?workshop=SEWING").json()["workshop"], "METAL")
        rev = self.client.get(BASE + "progress/").json()["rev"]
        self.assertEqual(self.post_lesson("assign", {"worker": "甲"}, rev).status_code, 409)
        self.assertEqual(self.post_lesson("finished", {"quantity": 2}, rev).status_code, 403)
        self.assertEqual(self.post_lesson("wage", {"price": {"nested": 1}}, rev).status_code, 400)
        self.assertEqual(self.post_lesson("wage", {"x": "x"}, rev).status_code, 400)
        self.assertEqual(self.post_lesson("issue", {"material": "料", "issueQuantity": 1}, rev).status_code, 400)
        self.assertEqual(self.post_lesson("issue", {"material": ["料"], "issueQuantity": 3}, rev).status_code, 400)
        self.assertEqual(self.client.get(BASE + "progress/").json()["completed"], {})
        saved = self.post_lesson("wage", {"price": 0.6}, rev)
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertNotEqual(read_campaign()["etag"], self.etag)
        self.assertEqual(self.post_lesson("assign", {"worker": "甲"}, rev).status_code, 412)
        other = Client()
        other.force_login(self.people["METAL"].user)
        self.assertEqual(other.get(BASE + "progress/").json(), saved.json())
        self.assertEqual(self.post_lesson("wage", {"price": 5}, saved.json()["rev"]).json(), saved.json())
        self.client.force_login(self.people["SEWING"].user)
        self.assertEqual(self.client.get(BASE + "progress/").json()["completed"], {})
        self.assertIn("no-store", self.client.get(BASE).headers["Cache-Control"])

    def test_same_name_and_revoked_role_do_not_open_sample(self):
        user = get_user_model().objects.create_user(username="other")
        metal = self.people["METAL"]
        Employee.objects.create(display_name=metal.display_name, employee_code="OTHER", user=user, workshop=metal.workshop)
        self.client.force_login(user)
        self.assertEqual(self.client.get(BASE + "?availability=1").json(), {"available": False})
        self.assertEqual(self.client.get(BASE + "open/?device=mobile").status_code, 403)
        self.client.force_login(metal.user)
        metal.role_assignments.update(effective_to=timezone.now())
        self.assertEqual(self.client.get(BASE + "progress/").status_code, 403)

    @override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "erp.example"])
    def test_only_local_admin_can_preview_all_three_from_zero(self):
        url = BASE + "preview/?workshop=SEWING&device=mobile"
        local = {"HTTP_HOST": "localhost:8080"}
        self.assertEqual(self.client.get(url, **local).status_code, 404)
        self.client.force_login(get_user_model().objects.create_superuser(username="admin"))
        prior = sample_path().read_bytes()
        with patch("apps.workshop_reporting.training_database.ensure_live_seat", return_value="haiqu_training_26170_preview_sewing_123456789abc") as provision:
            result = self.client.get(url, **local)
        self.assertEqual(result.status_code, 302)
        destination = urlsplit(result["Location"])
        self.assertEqual((destination.hostname, destination.port, destination.path), ("localhost", 18775, "/__training__/enter"))
        grant = unsign_grant(parse_qs(destination.fragment)["ticket"][0], "entry", 120)
        self.assertEqual(grant["device"], "mobile")
        self.assertEqual(grant["workshop"], "SEWING")
        self.assertTrue(grant["preview"])
        provision.assert_called_once_with("SEWING", str(self.people["SEWING"].pk), preview=True, reset=True)
        self.assertTrue(self.client.get(BASE + "manage/", **local).context["can_preview"])
        self.assertEqual(self.client.post(url, {}, **local).status_code, 405)
        self.assertEqual(self.client.get(url, HTTP_HOST="erp.example").status_code, 404)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(url, **local).status_code, 404)
            self.assertFalse(self.client.get(BASE + "manage/", **local).context["can_preview"])
        self.assertEqual(prior, sample_path().read_bytes())

    def test_admin_physically_deletes_only_the_current_campaign_and_can_recreate(self):
        self.assertEqual(self.client.post(BASE + "manage/", {"confirm": "delete", "etag": self.etag}).status_code, 403)
        admin = get_user_model().objects.create_superuser(username="admin")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(BASE + "?availability=1").json(), {"available": False})
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(admin)
        self.assertEqual(csrf_client.post(BASE + "manage/", {"confirm": "delete", "etag": self.etag}).status_code, 403)
        self.assertEqual(self.client.post(BASE + "manage/", {"etag": self.etag}).status_code, 400)
        self.assertEqual(self.client.post(BASE + "manage/", {"confirm": "delete", "etag": "older"}).status_code, 412)
        response = self.client.post(BASE + "manage/", {"confirm": "delete", "etag": self.etag}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.json(), {"deleted": True})
        self.assertFalse(sample_path().exists())
        self.client.force_login(self.people["METAL"].user)
        old_rev = self.members[str(self.people["METAL"].pk)]["rev"]
        self.assertEqual(self.post_lesson("wage", {"price": 1}, old_rev).status_code, 404)
        self.members[str(self.people["METAL"].pk)]["rev"] = new_revision()
        write_campaign({"etag": new_revision(), "members": self.members})
        self.assertNotEqual(read_campaign()["etag"], self.etag)
        self.assertEqual(self.post_lesson("wage", {"price": 1}, old_rev).status_code, 412)
