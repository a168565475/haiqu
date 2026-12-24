"""以前加进来的联系人，按各国采购岗位的叫法（job_titles.py）补认关键人。只把「不是」改成「是」。"""
from django.db import migrations

from apps.outreach.job_titles import is_decision_title


def mark_decision_makers(apps, schema_editor):
    contacts = apps.get_model("outreach", "LeadContact").objects.filter(is_decision_maker=False).exclude(title="")
    found = [pk for pk, title in contacts.values_list("pk", "title") if is_decision_title(title)]
    contacts.filter(pk__in=found).update(is_decision_maker=True)


class Migration(migrations.Migration):
    dependencies = [("outreach", "0028_lead_unfit")]
    operations = [migrations.RunPython(mark_decision_makers, migrations.RunPython.noop)]
