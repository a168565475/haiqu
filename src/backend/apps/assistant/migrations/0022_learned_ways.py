"""做法沉淀：办成的事记一条结构，岗位知识多一种“做法”，回答多一个“有用”。默认关。"""
import uuid

import django.db.models.deletion
from django.db import migrations, models

NAMES = ["learned_ways"]


def turn_off(apps, schema_editor):
    """新功能默认关，做法同 0017。"""
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [*row.disabled_tools, *(name for name in NAMES if name not in row.disabled_tools)]
        row.save(update_fields=["disabled_tools"])


def forget(apps, schema_editor):
    for row in apps.get_model("assistant", "AssistantSettings").objects.all():
        row.disabled_tools = [name for name in row.disabled_tools if name not in NAMES]
        row.save(update_fields=["disabled_tools"])


def drop_ways(apps, schema_editor):
    """退回去以后不认得“做法”这一种。删完马上结清外键检查，不然同一个事务里改不了这张表。"""
    apps.get_model("assistant", "RoleNote").objects.filter(kind="WAY").delete()
    schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0021_report_when_done'),
        ('organizations', '0004_employee_workshop_employee_workshop_is_supervisor_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='Way',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('role_code', models.CharField(max_length=50)),
                ('tools', models.JSONField()),
                ('action', models.CharField(max_length=30)),
                ('clicked', models.JSONField(blank=True, default=list)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='organizations.employee')),
            ],
            options={
                'db_table': 'assistant_way',
                'ordering': ['created_at', 'id'],
                'indexes': [models.Index(fields=['created_at'], name='assistant_way_created_idx')],
            },
        ),
        migrations.AddField(model_name='turn', name='useful_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='rolenote', name='way', field=models.JSONField(blank=True, null=True)),
        migrations.RemoveConstraint(model_name='rolenote', name='assistant_role_note_valid'),
        migrations.AlterField(
            model_name='rolenote',
            name='kind',
            field=models.CharField(choices=[('NOTE', '岗位说明'), ('ALIAS', '岗位叫法'), ('WAY', '做法')], max_length=10),
        ),
        migrations.AddConstraint(
            model_name='rolenote',
            constraint=models.CheckConstraint(
                condition=models.Q(('kind__in', ['NOTE', 'ALIAS', 'WAY']), ('status__in', ['PROPOSED', 'APPROVED', 'REJECTED', 'DISABLED'])), name='assistant_role_note_valid'),
        ),
        migrations.RunPython(migrations.RunPython.noop, drop_ways),
        migrations.RunPython(turn_off, forget),
    ]
