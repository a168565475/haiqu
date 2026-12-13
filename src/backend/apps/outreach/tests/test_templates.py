from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APITestCase

from apps.organizations.models import Employee
from apps.outreach import services, templates as rules
from apps.outreach.models import TemplateLetter, TemplateSet
from apps.outreach.sample_templates import SAMPLE_LETTERS, SAMPLE_VERSION

from .test_api import grant

SIGN = "\n\n{{sender_name}}"


class LetterRuleTests(SimpleTestCase):
    def test_valid_letter(self):
        self.assertEqual(rules.check_letter(subject="Hi {{brand}}", body="Hello {{contact_name}}" + SIGN, variant="STANDARD"), [])

    def test_errors(self):
        cases = [
            ("", "x", "STANDARD", "标题不能为空"),
            ("s", "Hi {{price}}", "STANDARD", "不认识的空"),
            ("{{custom_paragraph}}", "b", "STANDARD", "只能放在正文"),
            ("s", "{{custom_paragraph}} {{custom_paragraph}}", "STANDARD", "只能出现一次"),
            ("s", "We sell {{product_category}}", "EXPLORATORY", "询问版不能用"),
            ("s", "Hi {{contact_name}", "STANDARD", "花括号不成对"),
        ]
        for subject, body, variant, expected in cases:
            with self.subTest(expected=expected):
                self.assertTrue(any(expected in e for e in rules.check_letter(subject=subject, body=body, variant=variant)))

    def test_emphasis(self):
        body = "Hi {{contact_name}},\n\nWe make  sturdy chairs.\nThanks,\n{{sender_name}}"
        ok = rules.check_letter(subject="Hi", body=body, variant="STANDARD", emphasis=[" We make sturdy chairs. ", "Hi {{contact_name}},"])
        self.assertEqual(ok, [])
        bad = rules.check_letter(subject="Hi", body=body, variant="STANDARD", emphasis=["We make cheap chairs."])
        self.assertTrue(any("找不到" in e for e in bad))
        self.assertTrue(rules.check_letter(subject="Hi", body=body, variant="STANDARD", emphasis=[f"s{i}" for i in range(6)]))
        self.assertEqual(rules.clean_emphasis(["a  b", "a b", "", " "]), ["a b"])

    def test_warnings(self):
        warnings = rules.letter_warnings(subject="s", body="Dear [Name], hello")
        self.assertTrue(any("方括号" in w for w in warnings))
        self.assertTrue(any("sender_name" in w for w in warnings))

    def test_day_offsets(self):
        self.assertEqual(rules.check_day_offsets([0, 3, 8]), [])
        for bad in ([], [1, 3], [0, 3, 3], [0, 1, 2, 3, 4, 5], [0, 200], [0, "3"]):
            with self.subTest(bad=bad):
                self.assertTrue(rules.check_day_offsets(bad))


class TemplateSetServiceTests(TestCase):
    def setUp(self):
        self.set = services.create_template_set(data={"version": "t1", "name": "测试", "day_offsets": [0, 3]})

    def letter(self, step, variant="STANDARD", body="Hello {{contact_name}}" + SIGN, language="en", subject="Hi"):
        return services.save_template_letter(template_set=self.set, data={
            "step_number": step, "language_code": language, "variant": variant, "subject": subject, "body": body})

    def errors(self):
        return [i.message for i in rules.check_template_set(self.set) if i.level == "error"]

    def test_completeness(self):
        self.assertEqual(len(self.errors()), 2)  # 两封都缺标准版
        self.letter(1, body="We like {{product_category}}" + SIGN)
        self.letter(2)
        self.assertTrue(any("询问版" in e for e in self.errors()))
        self.letter(1, "EXPLORATORY")
        self.assertEqual(self.errors(), [])
        # 加了德语就要求德语也完整
        self.letter(1, language="de")
        self.assertTrue(self.errors())

    def test_save_letter_overwrites_and_validates(self):
        self.letter(1)
        self.letter(1, body="Changed {{brand}}" + SIGN)
        self.assertEqual(self.set.letters.get().body, "Changed {{brand}}" + SIGN)
        with self.assertRaises(ValidationError):
            self.letter(3)  # 只有 2 封
        with self.assertRaises(ValidationError):
            self.letter(1, body="{{unknown}}")
        with self.assertRaises(ValidationError):
            self.letter(1, language="English")

    def test_approve_locks_then_copy(self):
        with self.assertRaises(ValidationError):
            services.approve_template_set(template_set=self.set, actor_employee=None)
        self.letter(1)
        self.letter(2)
        services.approve_template_set(template_set=self.set, actor_employee=None)
        self.set.refresh_from_db()
        self.assertIsNotNone(self.set.approved_at)
        self.assertFalse(self.set.letters.filter(approved_at__isnull=True).exists())
        with self.assertRaises(ValidationError):
            self.letter(1, body="New {{brand}}" + SIGN)
        with self.assertRaises(ValidationError):
            services.update_template_set(template_set=self.set, data={"name": "x"})
        copy = services.copy_template_set(template_set=self.set, version="t2")
        self.assertIsNone(copy.approved_at)
        self.assertEqual(copy.letters.count(), 2)
        with self.assertRaises(ValidationError):
            services.copy_template_set(template_set=self.set, version="t2")

    def test_only_one_active_and_needs_approval(self):
        with self.assertRaises(ValidationError):
            services.activate_template_set(template_set=self.set)
        self.letter(1)
        self.letter(2)
        services.approve_template_set(template_set=self.set, actor_employee=None)
        services.activate_template_set(template_set=self.set)
        other = services.copy_template_set(template_set=self.set, version="t2")
        services.approve_template_set(template_set=other, actor_employee=None)
        services.activate_template_set(template_set=other)
        self.assertEqual(list(TemplateSet.objects.filter(is_active=True).values_list("version", flat=True)), ["t2"])

    def test_sample_blocked_in_production(self):
        self.letter(1)
        self.letter(2)
        TemplateSet.objects.filter(pk=self.set.pk).update(is_sample=True)
        self.set.refresh_from_db()
        with override_settings(OUTREACH_ENVIRONMENT="production"), self.assertRaises(ValidationError):
            services.approve_template_set(template_set=self.set, actor_employee=None)


class SampleTemplateTests(TestCase):
    def test_sample_letters_are_valid(self):
        for step, variant, subject, body in SAMPLE_LETTERS:
            with self.subTest(step=step, variant=variant):
                self.assertEqual(rules.check_letter(subject=subject, body=body, variant=variant), [])
                self.assertEqual(rules.letter_warnings(subject=subject, body=body), [])

    def test_loader_is_idempotent_and_activates(self):
        call_command("load_sample_templates", "--activate", stdout=StringIO())
        call_command("load_sample_templates", "--activate", stdout=StringIO())
        sample = TemplateSet.objects.get(version=SAMPLE_VERSION)
        self.assertTrue((sample.is_sample, sample.is_active))
        self.assertEqual(sample.letters.count(), len(SAMPLE_LETTERS))
        self.assertFalse([i for i in rules.check_template_set(sample) if i.level == "error"])

    @override_settings(OUTREACH_ENVIRONMENT="production")
    def test_loader_refuses_production(self):
        with self.assertRaises(CommandError):
            call_command("load_sample_templates", stdout=StringIO())


class TemplateApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="tpl_api")
        Employee.objects.create(user=self.user, employee_code="TPL_API", display_name="模板员工")
        grant(self.user, "outreach.view_templateset", "outreach.add_templateset", "outreach.change_templateset",
              "outreach.approve_templateset")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        token = self.client.cookies.get("csrftoken")
        self.headers = {"HTTP_X_CSRFTOKEN": token.value} if token else {}
        self.base = "/api/v1/outreach/templates/"

    def post(self, url, data=None, etag=None):
        extra = {"HTTP_IF_MATCH": etag} if etag else {}
        return self.client.post(url, data or {}, format="json", **self.headers, **extra)

    def test_full_flow(self):
        response = self.post(self.base, {"version": "v1", "name": "五封", "day_offsets": [0, 3]})
        self.assertEqual(response.status_code, 201, response.content)
        set_id, etag = response.json()["data"]["id"], response["ETag"]
        self.assertEqual(response.json()["data"]["status"], "DRAFT")
        self.assertTrue(response.json()["data"]["issues"])
        url = f"{self.base}{set_id}/"
        for step in (1, 2):
            response = self.post(f"{url}letters/", {"step_number": step, "language_code": "en", "variant": "STANDARD",
                                                    "subject": "Hi {{brand}}", "body": "Hello {{contact_name}}" + SIGN}, etag)
            self.assertEqual(response.status_code, 200, response.content)
            etag = response["ETag"]
        self.assertEqual(self.post(f"{url}letters/", {"step_number": 1, "language_code": "en", "variant": "STANDARD",
                                                      "subject": "x", "body": "y"}, '"stale"').status_code, 412)
        data = response.json()["data"]
        self.assertEqual(([i for i in data["issues"] if i["level"] == "error"], data["letters"][0]["placeholders"]),
                         ([], ["brand", "contact_name", "sender_name"]))
        response = self.post(f"{url}approve/", etag=etag)
        self.assertEqual((response.status_code, response.json()["data"]["status"]), (200, "APPROVED"))
        self.assertEqual(response.json()["data"]["approved_by_name"], "模板员工")
        response = self.post(f"{url}activate/", etag=response["ETag"])
        self.assertEqual(response.json()["data"]["status"], "ACTIVE")
        response = self.post(f"{url}copy/", {"version": "v2"})
        self.assertEqual((response.status_code, response.json()["data"]["status"]), (201, "DRAFT"))
        listing = self.client.get(self.base).json()["data"]
        self.assertEqual([row["version"] for row in listing], ["v1", "v2"])
        options = self.client.get(f"{self.base}options/").json()["data"]
        self.assertIn("product_category", [p["name"] for p in options["placeholders"]])

    def test_delete_letter_and_permissions(self):
        response = self.post(self.base, {"version": "v1", "name": "x", "day_offsets": [0]})
        url, etag = f"{self.base}{response.json()['data']['id']}/", response["ETag"]
        response = self.post(f"{url}letters/", {"step_number": 1, "language_code": "de", "variant": "STANDARD",
                                                "subject": "Hallo", "body": "Hallo" + SIGN}, etag)
        letter_id = response.json()["data"]["letters"][0]["id"]
        response = self.client.delete(f"{url}letters/{letter_id}/", HTTP_IF_MATCH=response["ETag"], **self.headers)
        self.assertEqual((response.status_code, response.json()["data"]["letters"]), (200, []))
        viewer = get_user_model().objects.create_user(username="tpl_viewer")
        Employee.objects.create(user=viewer, employee_code="TPL_VIEW", display_name="只读")
        grant(viewer, "outreach.view_templateset", "outreach.change_templateset")
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.post(f"{url}approve/", etag=self.client.get(url)["ETag"]).status_code, 403)
