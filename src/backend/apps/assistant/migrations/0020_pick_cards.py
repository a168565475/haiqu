import django.db.models.deletion
import uuid
from django.db import migrations, models


NAMES = ["pick_cards"]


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

    dependencies = [
        ('assistant', '0019_next_steps'),
        ('organizations', '0004_employee_workshop_employee_workshop_is_supervisor_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='Pick',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('operation', models.CharField(max_length=30)),
                ('given', models.JSONField(default=dict)),
                ('fields', models.JSONField(default=list)),
                ('chosen', models.JSONField(blank=True, default=list)),
                ('state', models.CharField(choices=[('WAITING', '等他选'), ('CHOSEN', '选好了'), ('VOID', '作废')], default='WAITING', max_length=10)),
                ('expires_at', models.DateTimeField()),
                ('outcome', models.CharField(blank=True, max_length=300)),
                ('after', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='later', to='assistant.pick')),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='organizations.employee')),
                ('proposal', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='pick', to='assistant.proposal')),
                ('turn', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='picks', to='assistant.turn')),
            ],
            options={
                'db_table': 'assistant_pick',
                'ordering': ['created_at', 'id'],
                'constraints': [models.CheckConstraint(condition=models.Q(('state__in', ['WAITING', 'CHOSEN', 'VOID'])), name='assistant_pick_state_valid')],
            },
        ),
        migrations.RunPython(turn_off, forget),
    ]
