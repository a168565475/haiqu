from django.db import migrations

NAMES = ["watch", "schedule", "search_library", "find_leads", "lead_detail", "lead_mails", "use_skill", "read_method", "show_draft", "search_web"]


def turn_off(apps, schema_editor):
    """新工具默认关，做法同 0013。"""
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [*row.disabled_tools, *(name for name in NAMES if name not in row.disabled_tools)]
        row.save(update_fields=["disabled_tools"])


def forget(apps, schema_editor):
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [name for name in row.disabled_tools if name not in NAMES]
        row.save(update_fields=["disabled_tools"])


class Migration(migrations.Migration):
    dependencies = [("assistant", "0016_schedules")]

    operations = [migrations.RunPython(turn_off, forget)]
