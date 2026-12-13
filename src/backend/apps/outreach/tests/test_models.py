from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.outreach.models import (
    Draft, LeadCompany, LeadContact, Sequence, SequenceStatus, TemplateLetter, TemplateSet,
)
from apps.outreach.normalization import email_domain, normalize_company_name, normalize_domain, normalize_email


class NormalizationTests(SimpleTestCase):
    def test_company_name_ignores_case_width_and_punctuation(self):
        self.assertEqual(normalize_company_name("ＡＣＭＥ  Outdoor, Co."), normalize_company_name("acme outdoor co"))
        self.assertNotEqual(normalize_company_name("Acme GmbH"), normalize_company_name("Acme"))

    def test_domain_from_url_or_host(self):
        for value in ["https://www.Acme.com/about", "acme.com", "WWW.ACME.COM:8080", " http://acme.com. "]:
            self.assertEqual(normalize_domain(value), "acme.com", value)
        self.assertEqual(normalize_domain("not a url"), "")
        self.assertEqual(normalize_domain(""), "")

    def test_email(self):
        self.assertEqual(normalize_email(" <Anna@Acme.COM> "), "anna@acme.com")
        self.assertEqual(normalize_email("anna at acme"), "")
        for junk in ["您的账号jason@cnhitree.com近期发生一次异常登录", "a@b", "a@-b.com", "a@b.c", "官网电话：0571@x.com"]:
            self.assertEqual(normalize_email(junk), "", junk)
        self.assertEqual(normalize_email("p.kontny+eu@Frankana.DE"), "p.kontny+eu@frankana.de")
        self.assertEqual(email_domain("Anna@Acme.com"), "acme.com")


class LeadModelTests(TestCase):
    def test_save_fills_normalized_fields(self):
        company = LeadCompany.objects.create(name="Acme Outdoor", website_url="https://www.acme.com/")
        self.assertEqual(company.website_domain, "acme.com")
        contact = LeadContact.objects.create(company=company, email=" Anna@ACME.com ")
        self.assertEqual(contact.email_normalized, "anna@acme.com")

    def test_active_company_domain_is_unique_but_archived_is_not(self):
        first = LeadCompany.objects.create(name="Acme", website_url="acme.com")
        with self.assertRaises(IntegrityError), transaction.atomic():
            LeadCompany.objects.create(name="Acme Inc", website_url="https://www.acme.com")
        first.archived_at = timezone.now()
        first.save()
        LeadCompany.objects.create(name="Acme Inc", website_url="https://www.acme.com")
        LeadCompany.objects.create(name="No site 1")
        LeadCompany.objects.create(name="No site 2")

    def test_external_source_pair_unique_and_consistent(self):
        LeadCompany.objects.create(name="A", source_system="legacy_crm", external_id="1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            LeadCompany.objects.create(name="B", source_system="legacy_crm", external_id="1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            LeadCompany.objects.create(name="C", source_system="legacy_crm")

    def test_contact_email_unique_within_company(self):
        company = LeadCompany.objects.create(name="Acme")
        LeadContact.objects.create(company=company, email="anna@acme.com")
        with self.assertRaises(IntegrityError), transaction.atomic():
            LeadContact.objects.create(company=company, email="ANNA@acme.com")
        LeadContact.objects.create(company=company, email="")
        LeadContact.objects.create(company=company, email="")


class SequenceModelTests(TestCase):
    def setUp(self):
        company = LeadCompany.objects.create(name="Acme")
        self.contact = LeadContact.objects.create(company=company, email="anna@acme.com")

    def test_only_one_open_sequence_per_email(self):
        Sequence.objects.create(contact=self.contact, to_email="Anna@Acme.com", status=SequenceStatus.LEGACY_ACTIVE)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Sequence.objects.create(contact=self.contact, to_email="anna@acme.com")

    def test_finished_sequences_do_not_block_new_one(self):
        Sequence.objects.create(contact=self.contact, to_email="anna@acme.com", status=SequenceStatus.COMPLETED)
        Sequence.objects.create(contact=self.contact, to_email="anna@acme.com", status=SequenceStatus.STOPPED)
        Sequence.objects.create(contact=self.contact, to_email="anna@acme.com")

    def test_draft_step_unique_and_in_range(self):
        sequence = Sequence.objects.create(contact=self.contact, to_email="anna@acme.com")
        Draft.objects.create(sequence=sequence, step_number=1, subject="s", body="b",
                             scheduled_at=timezone.now() + timedelta(days=1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Draft.objects.create(sequence=sequence, step_number=1, subject="s", body="b")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Draft.objects.create(sequence=sequence, step_number=6, subject="s", body="b")


class TemplateModelTests(TestCase):
    def test_single_active_template_set(self):
        TemplateSet.objects.create(version="v1", name="五封", is_active=True)
        TemplateSet.objects.create(version="v0", name="旧", is_active=False)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TemplateSet.objects.create(version="v2", name="新", is_active=True)

    def test_letter_unique_per_step_language_variant(self):
        template_set = TemplateSet.objects.create(version="v1", name="五封")
        TemplateLetter.objects.create(template_set=template_set, step_number=1, language_code="en", subject="s", body="b")
        TemplateLetter.objects.create(template_set=template_set, step_number=1, language_code="es", subject="s", body="b")
        TemplateLetter.objects.create(template_set=template_set, step_number=1, language_code="en",
                                      variant="EXPLORATORY", subject="s", body="b")
        with self.assertRaises(IntegrityError), transaction.atomic():
            TemplateLetter.objects.create(template_set=template_set, step_number=1, language_code="en", subject="x", body="y")
