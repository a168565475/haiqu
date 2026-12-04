import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    replaces = [
        ('outsourcing', '0025_sewing_plan_group'),
        ('outsourcing', '0026_sewing_group_records'),
        ('outsourcing', '0027_line_expected_return_date'),
    ]

    dependencies = [
        ('organizations', '0004_employee_workshop_employee_workshop_is_supervisor_and_more'),
        ('outsourcing', '0024_cut_piece_printing_before_schedule'),
    ]

    operations = [
        migrations.AddField(
            model_name='tubeoutsourcingorder',
            name='sewing_group',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='sewing_members', to='outsourcing.tubeoutsourcingorder'),
        ),
        migrations.AddConstraint(
            model_name='tubeoutsourcingorder',
            constraint=models.CheckConstraint(condition=models.Q(('sewing_group__isnull', True), ('is_plan', True), _connector='OR'), name='tube_sewing_group_plan'),
        ),
        migrations.CreateModel(
            name='SewingGroupRecord',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('record_number', models.CharField(max_length=50, unique=True)),
                ('kind', models.CharField(choices=[('DISPATCH', '外发'), ('RECEIPT', '回货')], max_length=8)),
                ('business_date', models.DateField()),
                ('client_request_id', models.UUIDField(unique=True)),
                ('request_payload_hash', models.CharField(max_length=64)),
                ('remark', models.TextField(blank=True)),
                ('product_records', models.JSONField(default=list)),
                ('shared_materials', models.JSONField(default=list)),
                ('voided_at', models.DateTimeField(null=True)),
                ('actor_employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='organizations.employee')),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sewing_group_records', to='outsourcing.tubeoutsourcingorder')),
            ],
            options={
                'db_table': 'sewing_group_record',
                'ordering': ['created_at', 'id'],
                'default_permissions': (),
            },
        ),
        migrations.AddField(
            model_name='tubeoutsourcingline',
            name='expected_return_date',
            field=models.DateField(blank=True, null=True),
        ),
    ]
