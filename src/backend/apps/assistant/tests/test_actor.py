import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import DatabaseError, connection, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.access_control.module_policy import has_permission
from apps.assistant.actor import ActorDenied, ToolTimeout, actor_for, read_only
from apps.organizations.models import Employee

VIEW = "production_tasks.view_productiontask"


@override_settings(MODULE_ACCESS_ENABLED=True)
class ActorTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("assistant-actor")
        self.employee = Employee.objects.create(user=self.user, employee_code="ASSISTANT-ACTOR", display_name="试用员工")

    def test_active_employee_is_accepted(self):
        actor = actor_for(self.employee.pk)
        self.assertEqual((actor.employee.pk, actor.user.pk, actor.method), (self.employee.pk, self.user.pk, "GET"))

    def test_unusable_accounts_are_denied(self):
        changes = [(Employee, {"status": "INACTIVE"}), (Employee, {"archived_at": timezone.now()}),
                   (get_user_model(), {"is_active": False}), (Employee, {"user": None})]
        for model, values in changes:
            with self.subTest(values=values), transaction.atomic():
                model.objects.filter(pk=(self.employee if model is Employee else self.user).pk).update(**values)
                with self.assertRaises(ActorDenied):
                    actor_for(self.employee.pk)
                transaction.set_rollback(True)
        with patch("apps.assistant.actor.waiting_for_role", return_value=True), self.assertRaises(ActorDenied):
            actor_for(self.employee.pk)
        with self.assertRaises(ActorDenied):
            actor_for("00000000-0000-0000-0000-000000000000")

    def test_permission_changes_apply_to_the_next_actor(self):
        self.assertFalse(has_permission(actor_for(self.employee.pk), VIEW))
        permission = Permission.objects.get(content_type__app_label="production_tasks", codename="view_productiontask")
        self.user.user_permissions.add(permission)
        self.assertTrue(has_permission(actor_for(self.employee.pk), VIEW))
        self.user.user_permissions.clear()
        self.assertFalse(has_permission(actor_for(self.employee.pk), VIEW))


class ReadOnlyTests(TestCase):
    def test_database_rejects_writes_only_inside(self):
        with self.assertRaises(DatabaseError), read_only():
            Employee.objects.create(employee_code="READ-ONLY-1", display_name="不该写入")
        Employee.objects.create(employee_code="READ-ONLY-2", display_name="外面可以写")
        self.assertEqual(Employee.objects.filter(employee_code__startswith="READ-ONLY").count(), 1)

    def test_slow_statement_is_stopped(self):
        with self.assertRaises(DatabaseError), read_only(statement_ms=50), connection.cursor() as cursor:
            cursor.execute("SELECT pg_sleep(1)")

    def test_total_time_is_limited(self):
        with self.assertRaises(ToolTimeout), read_only(total_seconds=0.02):
            Employee.objects.exists()
            time.sleep(0.03)
            Employee.objects.exists()
