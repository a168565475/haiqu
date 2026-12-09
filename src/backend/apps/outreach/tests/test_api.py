from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.mailer.models import OutboundMessage, Suppression
from apps.organizations.models import Employee
from apps.outreach.models import LeadCompany, LeadContact

BASE = "/api/v1/outreach"


def grant(user, *codes):
    for code in codes:
        app_label, codename = code.split(".")
        user.user_permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))


class OutreachApiTests(APITestCase):
    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user(username="outreach_api_user")
        self.employee = Employee.objects.create(user=self.user, employee_code="OUTREACH_API", display_name="获客测试员工")
        grant(self.user, "outreach.view_leadcompany", "outreach.add_leadcompany", "mailer.view_suppression",
              "mailer.add_suppression", "mailer.view_outboundmessage")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.client.get("/api/auth/me/")
        self.csrf = self.client.cookies.get("csrftoken")

    def post(self, path, data):
        headers = {"HTTP_X_CSRFTOKEN": self.csrf.value} if self.csrf else {}
        return self.client.post(path, data, format="json", **headers)

    def test_create_company_with_contact_and_list(self):
        response = self.post(f"{BASE}/companies/", {
            "name": "Acme Outdoor", "website_url": "https://www.acme.com/about", "country_code": "de",
            "company_type": "IMPORTER", "contact": {"full_name": "Anna", "email": " Anna@Acme.com ", "title": "Buyer"},
        })
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data["data"]
        self.assertEqual((data["website_domain"], data["country_code"], data["owner"]["display_name"]), ("acme.com", "DE", "获客测试员工"))
        self.assertEqual(data["contacts"][0]["email"], "anna@acme.com")

        listing = self.client.get(f"{BASE}/companies/", {"q": "acme"})
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["meta"]["total"], 1)
        self.assertEqual(listing.data["data"][0]["contact_count"], 1)
        detail = self.client.get(f"{BASE}/companies/{data['id']}/")
        self.assertEqual(detail.data["data"]["contacts"][0]["title"], "Buyer")

    def test_duplicate_domain_and_bad_email_are_rejected(self):
        LeadCompany.objects.create(name="Acme", website_url="acme.com")
        response = self.post(f"{BASE}/companies/", {"name": "Acme 2", "website_url": "http://www.ACME.com"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("已属于公司", str(response.data))
        response = self.post(f"{BASE}/companies/", {"name": "Beta", "contact": {"email": "not-an-email"}})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(LeadCompany.objects.count(), 1)

    def test_suppressions_add_and_list(self):
        response = self.post(f"{BASE}/suppressions/", {"email": "Bob@Example.com", "detail": "客户要求"})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["data"]["reason"], "MANUAL")
        self.assertEqual(self.post(f"{BASE}/suppressions/", {"email": "bob@example.com"}).status_code, 400)
        self.assertEqual(self.post(f"{BASE}/suppressions/", {}).status_code, 400)
        self.assertEqual(self.post(f"{BASE}/suppressions/", {"domain": "@Spam.com"}).status_code, 201)
        listing = self.client.get(f"{BASE}/suppressions/", {"q": "example"})
        self.assertEqual([r["email"] for r in listing.data["data"]], ["bob@example.com"])
        row = Suppression.objects.get(email="bob@example.com")
        self.assertEqual(self.client.delete(f"{BASE}/suppressions/{row.pk}/").status_code, 404)

    def test_outbound_messages_list(self):
        OutboundMessage.objects.create(idempotency_key="k1", from_address="a@x.com", to_address="b@y.com",
                                       subject="Hi", status="SENT", sent_at=timezone.now())
        listing = self.client.get(f"{BASE}/outbound-messages/")
        self.assertEqual(listing.data["data"][0]["status_label"], "已发送")

    def test_permissions_and_csrf(self):
        other = get_user_model().objects.create_user(username="outreach_viewer")
        Employee.objects.create(user=other, employee_code="OUTREACH_VIEWER", display_name="只读员工")
        grant(other, "outreach.view_leadcompany")
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(other)
        self.assertEqual(client.get(f"{BASE}/companies/").status_code, 200)
        self.assertEqual(client.get(f"{BASE}/suppressions/").status_code, 403)
        client.get("/api/auth/me/")
        token = client.cookies.get("csrftoken")
        headers = {"HTTP_X_CSRFTOKEN": token.value} if token else {}
        self.assertEqual(client.post(f"{BASE}/companies/", {"name": "X"}, format="json", **headers).status_code, 403)
        # 已登录但不带 CSRF 的写请求被拒
        no_csrf = APIClient(enforce_csrf_checks=True)
        no_csrf.force_login(self.user)
        self.assertEqual(no_csrf.post(f"{BASE}/companies/", {"name": "X"}, format="json").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(f"{BASE}/companies/").status_code, 401)
        self.assertEqual(LeadContact.objects.count(), 0)
