import json
import tempfile
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.outreach.models import TemplateSet


def letter(subject, first_line, emphasis=()):
    return {"subject": subject, "body": f"Hi [Name],\n\nThis is [xx] from Hitree.\n\n{first_line}\n\nBest regards,",
            "emphasis_en": list(emphasis), "emphasis_zh": []}


DATA = {
    "version": "docx-20261106", "source": "五封开发信内容.docx", "source_sha256": "abc", "day_offsets": [0, 3, 8, 14, 22],
    "emails": [
        letter("Ideas for [Brand]", "I’m reaching out because [Brand] offers [verified product category or specific SKU]. We can help.",
               ["We can help."]),
        letter("A gap for [Brand]", "For [Brand], one direction worth exploring is [specific concept and verified buyer need]. Let us talk."),
        letter("Quality", "Quality matters."),
        letter("Cartons", "Cartons matter."),
        {"subject": "Last note", "body": "Hi [Name],\n\nThank you for considering Hitree.Best regards,", "emphasis_en": []},
    ],
}


class ImportFiveLettersTests(TestCase):
    def run_import(self, data):
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as handle:
            json.dump(data, handle)
        out = StringIO()
        call_command("import_five_letters", handle.name, stdout=out)
        return out.getvalue()

    def test_converts_placeholders_and_adds_exploratory(self):
        self.assertIn("7 封", self.run_import(DATA))
        template_set = TemplateSet.objects.get(version="hitree-20261106")
        self.assertEqual((template_set.day_offsets, template_set.approved_at, template_set.is_active, template_set.is_sample),
                         ([0, 3, 8, 14, 22], None, False, False))
        first = template_set.letters.get(step_number=1, variant="STANDARD")
        self.assertEqual(first.subject, "Ideas for {{brand}}")
        self.assertIn("Hi {{contact_name}},", first.body)
        self.assertIn("This is {{sender_name}} from Hitree.", first.body)
        self.assertIn("{{brand}} offers {{product_category}}.", first.body)
        self.assertTrue(first.body.endswith("Best regards,\n{{sender_name}}\n{{sender_company}}"))
        self.assertEqual(first.emphasis, ["We can help."])
        exploratory = template_set.letters.get(step_number=1, variant="EXPLORATORY")
        self.assertNotIn("{{product_category}}", exploratory.body)
        self.assertIn("We can help.", exploratory.body)
        self.assertNotIn("{{buyer_need}}", template_set.letters.get(step_number=2, variant="EXPLORATORY").body)
        self.assertFalse(template_set.letters.filter(step_number=3, variant="EXPLORATORY").exists())
        last = template_set.letters.get(step_number=5)
        self.assertIn("Thank you for considering Hitree.\n\nBest regards,\n{{sender_name}}", last.body)
        with self.assertRaises(CommandError):
            self.run_import(DATA)  # 不重复导入

    def test_unknown_bracket_is_rejected(self):
        bad = json.loads(json.dumps(DATA))
        bad["emails"][2]["body"] = bad["emails"][2]["body"].replace("Quality matters.", "Price is [price].")
        with self.assertRaises(CommandError):
            self.run_import(bad)
        self.assertFalse(TemplateSet.objects.exists())
