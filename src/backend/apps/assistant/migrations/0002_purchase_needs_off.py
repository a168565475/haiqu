from django.db import migrations

NAME = "purchase_needs"


def turn_off(apps, schema_editor):
    """新查询默认关。已经保存过的设置里没有它的名字，不补就等于一上线就开。"""
    for row in apps.get_model("assistant", "AssistantSettings").objects.exclude(disabled_tools__contains=[NAME]):
        row.disabled_tools = [*row.disabled_tools, NAME]
        row.save(update_fields=["disabled_tools"])


def forget(apps, schema_editor):
    for row in apps.get_model("assistant", "AssistantSettings").objects.filter(disabled_tools__contains=[NAME]):
        row.disabled_tools = [name for name in row.disabled_tools if name != NAME]
        row.save(update_fields=["disabled_tools"])


class Migration(migrations.Migration):
    dependencies = [("assistant", "0001_assistant_tables")]
    operations = [migrations.RunPython(turn_off, forget)]
