from unittest.mock import patch

from django.contrib.auth import SESSION_KEY, get_user_model
from django.db import connection
from django.test import TestCase, override_settings

from apps.organizations.models import Employee


@override_settings(ROOT_URLCONF="apps.workshop_reporting.training_native_urls")
class TrainingHandoffTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.director = get_user_model().objects.create_user("handoff-director")
        cls.prior_actor = get_user_model().objects.create_user("handoff-prior-actor")
        for user in (cls.director, cls.prior_actor):
            Employee.objects.create(user=user, employee_code=user.username.upper(), display_name=user.username)

    def test_old_roles_resume_director_without_confirmation(self):
        self.client.defaults["HTTP_HOST"] = "localhost"
        roster = {"director": {"userId": self.director.pk}}
        for role, device, old_page, home in (
            ("approver", "desktop", "/__training__/handoff", "/workshop/plans/metalworking"),
            ("warehouse", "mobile", "/m/warehouse", "/m/wage-schemes"),
        ):
            with self.subTest(role=role), patch(
                "apps.workshop_reporting.training_native_urls.resolve_training_actors", return_value=roster
            ) as actors:
                self.client.force_login(self.prior_actor)
                session = self.client.session
                seat = {"database": connection.settings_dict["NAME"], "workshop": "METAL",
                        "role": role, "device": device, "nonce": "existing-training-session"}
                session["hq_training"] = seat
                session.save()
                response = self.client.get(old_page)
                self.assertRedirects(response, home, fetch_redirect_response=False)
                self.assertEqual(self.client.session[SESSION_KEY], str(self.director.pk))
                self.assertEqual(self.client.session["hq_training"], {**seat, "role": "director"})
                self.assertRedirects(self.client.get("/__training__/handoff"), home, fetch_redirect_response=False)
                actors.assert_called_once_with("METAL")
