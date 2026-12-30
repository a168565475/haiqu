from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('wecom', '0012_manager_journals'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='wecomconfig',
            options={'permissions': [('view_workjournal', '查看工作日志（企微应用可见的全部汇报）'),
                                     ('print_approval', '打印企业微信审批单')]},
        ),
    ]
