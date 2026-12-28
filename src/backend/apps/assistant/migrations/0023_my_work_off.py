"""新查询“派给我的活”默认关，做法同 0017。"""
from django.db import migrations

NAMES = ["my_work"]


def turn_off(apps, schema_editor):
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [*row.disabled_tools, *(name for name in NAMES if name not in row.disabled_tools)]
        row.save(update_fields=["disabled_tools"])


def forget(apps, schema_editor):
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [name for name in row.disabled_tools if name not in NAMES]
        row.save(update_fields=["disabled_tools"])


class Migration(migrations.Migration):

    dependencies = [("assistant", "0022_learned_ways")]

    operations = [migrations.RunPython(turn_off, forget)]
