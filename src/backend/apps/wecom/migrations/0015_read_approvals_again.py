from django.db import migrations


def forget(apps, schema_editor):
    """存着的内容里没有附件编号，零星采购、采购、借款又只记了单号。清掉，下次打开页面从企业微信重读。"""
    apps.get_model('wecom', 'WeComApproval').objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('wecom', '0014_saved_approvals'),
    ]

    operations = [
        migrations.RunPython(forget, migrations.RunPython.noop),
    ]
