"""本机厂长后续功能与线上一期日报各自从 0002 开始，汇合时不改表。"""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("assistant_api", "0003_factory_follow_up"),
        ("assistant_api", "0004_manager_journals"),
    ]
    operations = []
