from cryptography.fernet import Fernet
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.mailer.credentials import decrypt_password
from apps.mailer.models import Mailbox, OutboundMessage, Suppression
from apps.outreach.models import Draft, Evidence, LeadCompany, LeadContact, Sequence, TemplateSet

KEY = Fernet.generate_key().decode()
OUTREACH_MODELS = [LeadCompany, LeadContact, Evidence, Sequence, Draft, TemplateSet, Mailbox, OutboundMessage, Suppression]


def url(model, action, *args):
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{action}", args=args)


@override_settings(OUTREACH_MAILBOX_FERNET_KEYS=[KEY])
class OutreachAdminTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("outreach_admin", "", "test-only")
        self.client.force_login(self.user)
        self.company = LeadCompany.objects.create(name="Acme Outdoor", website_url="https://www.acme.com")
        self.contact = LeadContact.objects.create(company=self.company, full_name="Anna", email="anna@acme.com")

    def test_pages_load(self):
        for model in OUTREACH_MODELS:
            self.assertEqual(self.client.get(url(model, "changelist")).status_code, 200, model)
        self.assertEqual(self.client.get(url(LeadCompany, "change", self.company.pk)).status_code, 200)
        self.assertEqual(self.client.get(url(LeadContact, "change", self.contact.pk)).status_code, 200)
        self.assertEqual(self.client.get(url(Mailbox, "add")).status_code, 200)

    def test_nothing_can_be_deleted(self):
        request = self.client.get(url(LeadCompany, "changelist")).wsgi_request
        for model in OUTREACH_MODELS:
            self.assertFalse(admin.site._registry[model].has_delete_permission(request), model)

    def test_generated_records_are_view_only(self):
        request = self.client.get(url(Evidence, "changelist")).wsgi_request
        for model in [Evidence, Sequence, Draft, OutboundMessage]:
            model_admin = admin.site._registry[model]
            self.assertFalse(model_admin.has_add_permission(request), model)
            self.assertFalse(model_admin.has_change_permission(request), model)

    def test_duplicate_domain_is_rejected_by_form(self):
        response = self.client.post(url(LeadCompany, "add"), {
            "name": "Acme Copy", "website_url": "acme.com/about", "company_type": "UNKNOWN", "status": "NEW",
            "product_categories": "[]", "contacts-TOTAL_FORMS": "0", "contacts-INITIAL_FORMS": "0",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已属于公司")
        self.assertEqual(LeadCompany.objects.count(), 1)

    def test_duplicate_contact_email_is_rejected_by_form(self):
        response = self.client.post(url(LeadContact, "add"), {
            "company": str(self.company.pk), "email": " Anna@ACME.com ", "email_status": "UNVERIFIED",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已有这个邮箱")

    def test_mailbox_password_is_encrypted_and_never_rendered(self):
        data = {
            "email_address": "Sales@Hitree.com", "display_name": "Sales", "username": "sales@hitree.com",
            "password": "secret-code", "smtp_host": "smtp.example.com", "smtp_port": "465", "smtp_security": "SSL",
            "imap_port": "993", "imap_security": "SSL", "daily_limit": "40",
        }
        response = self.client.post(url(Mailbox, "add"), data)
        self.assertEqual(response.status_code, 302)
        mailbox = Mailbox.objects.get()
        self.assertEqual(mailbox.email_address, "sales@hitree.com")
        self.assertNotIn("secret-code", mailbox.password_ciphertext)
        self.assertEqual(decrypt_password(mailbox.password_ciphertext), "secret-code")

        page = self.client.get(url(Mailbox, "change", mailbox.pk))
        self.assertNotContains(page, "secret-code")
        self.assertNotContains(page, mailbox.password_ciphertext)

        # 修改时留空保持原密码
        data.update(password="", display_name="Sales Team")
        self.client.post(url(Mailbox, "change", mailbox.pk), data)
        mailbox.refresh_from_db()
        self.assertEqual(mailbox.display_name, "Sales Team")
        self.assertEqual(decrypt_password(mailbox.password_ciphertext), "secret-code")

        # 规范化后重复的地址被表单拦下，不是 500
        response = self.client.post(url(Mailbox, "add"), {**data, "email_address": " SALES@hitree.com", "password": "x"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已存在")

    def test_suppression_add_rules(self):
        Suppression.objects.create(email="old@acme.com", reason="LEGACY")
        cases = [
            ({"email": "OLD@acme.com"}, "已在禁止发送名单中"),
            ({"email": "a@b.com", "domain": "b.com"}, "必须且只能填写一项"),
            ({}, "必须且只能填写一项"),
            ({"email": "not-an-email"}, "邮箱格式不正确"),
        ]
        for extra, message in cases:
            response = self.client.post(url(Suppression, "add"), {"reason": "MANUAL", "email": "", "domain": "", **extra})
            self.assertContains(response, message, msg_prefix=str(extra))
        response = self.client.post(url(Suppression, "add"), {"reason": "MANUAL", "email": "", "domain": "@Spam.com"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Suppression.objects.filter(domain="spam.com").exists())

    def test_existing_suppression_cannot_be_changed(self):
        row = Suppression.objects.create(email="x@acme.com", reason="LEGACY")
        self.client.post(url(Suppression, "change", row.pk), {"reason": "MANUAL", "email": "y@acme.com", "domain": ""})
        row.refresh_from_db()
        self.assertEqual(row.email, "x@acme.com")

    def test_non_staff_employee_cannot_open_admin(self):
        self.client.logout()
        get_user_model().objects.create_user("plain", "", "test-only")
        self.client.login(username="plain", password="test-only")
        response = self.client.get(url(LeadCompany, "changelist"))
        self.assertEqual(response.status_code, 302)
