from django.db import migrations, models

NAMES = ["next_steps"]


def turn_off(apps, schema_editor):
    """新功能默认关，做法同 0017。"""
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [*row.disabled_tools, *(name for name in NAMES if name not in row.disabled_tools)]
        row.save(update_fields=["disabled_tools"])


def forget(apps, schema_editor):
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [name for name in row.disabled_tools if name not in NAMES]
        row.save(update_fields=["disabled_tools"])


class Migration(migrations.Migration):
    dependencies = [("assistant", "0018_turn_about")]

    operations = [
        migrations.AddField(model_name="turn", name="followups", field=models.JSONField(blank=True, null=True)),
        migrations.RunPython(turn_off, forget),
    ]
