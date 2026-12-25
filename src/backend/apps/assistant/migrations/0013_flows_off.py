from django.db import migrations

NAMES = ["run_flow", "start_task"]


def turn_off(apps, schema_editor):
    """新工具默认关，做法同 0011。"""
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [*row.disabled_tools, *(name for name in NAMES if name not in row.disabled_tools)]
        row.save(update_fields=["disabled_tools"])


def forget(apps, schema_editor):
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [name for name in row.disabled_tools if name not in NAMES]
        row.save(update_fields=["disabled_tools"])


class Migration(migrations.Migration):
    dependencies = [("assistant", "0012_own_connection")]

    operations = [migrations.RunPython(turn_off, forget)]
