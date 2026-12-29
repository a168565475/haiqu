from django.db import migrations


def sample_fees_need_no_approval(apps, schema_editor):
    """样品费不再审批；改之前申请了还没批的，直接等付款。"""
    apps.get_model("business_purchasing", "BizPayment").objects.filter(kind="SAMPLE", status="PENDING").update(status="APPROVED")


class Migration(migrations.Migration):

    dependencies = [
        ('business_purchasing', '0007_sample_fee_robot'),
    ]

    operations = [
        migrations.RunPython(sample_fees_need_no_approval, migrations.RunPython.noop),
    ]
