import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """工价明细的单价和次数、厂长之后的审批人；只加两张表，原有工价不变。"""

    dependencies = [
        ('organizations', '0004_employee_workshop_employee_workshop_is_supervisor_and_more'),
        ('workshop_reporting', '0024_retire_reporting_scope'),
    ]

    operations = [
        migrations.CreateModel(
            name='WageSchemeLinePiecePrice',
            fields=[
                ('line', models.OneToOneField(on_delete=django.db.models.deletion.DO_NOTHING, primary_key=True,
                                              related_name='+', serialize=False, to='workshop_reporting.wageschemeline')),
                ('unit_price', models.DecimalField(decimal_places=4, max_digits=18)),
                ('times_per_product', models.PositiveIntegerField()),
            ],
            options={
                'db_table': 'workshop_wage_scheme_piece_price',
                'default_permissions': (),
                'constraints': [
                    models.CheckConstraint(condition=models.Q(('unit_price__gte', 0)), name='wage_piece_price_nonnegative'),
                    models.CheckConstraint(condition=models.Q(('times_per_product__gt', 1)), name='wage_piece_price_times_valid'),
                ],
            },
        ),
        migrations.CreateModel(
            name='WageFinalApprover',
            fields=[
                ('slot', models.PositiveSmallIntegerField(default=1, primary_key=True, serialize=False)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                               to='organizations.employee')),
            ],
            options={
                'db_table': 'workshop_wage_final_approver',
                'default_permissions': (),
                'constraints': [models.CheckConstraint(condition=models.Q(('slot', 1)), name='wage_final_approver_single')],
            },
        ),
        migrations.AlterField(
            model_name='wagescheme', name='status',
            field=models.CharField(choices=[
                ('DRAFT', '草稿'), ('PENDING_APPROVAL', '待审批'), ('PENDING_FINAL', '待总经理审批'),
                ('APPROVED', '已批准'), ('RETURNED', '已退回'), ('SUPERSEDED', '已被替代'),
            ], default='DRAFT', max_length=24),
        ),
        migrations.AlterField(
            model_name='wageschemeevent', name='action',
            field=models.CharField(choices=[
                ('CREATED', '创建'), ('UPDATED', '修改'), ('SUBMITTED', '送审'), ('WITHDRAWN', '撤回'),
                ('FORWARDED', '厂长批准'), ('APPROVED', '批准'), ('RETURNED', '退回'), ('CHANGE_CREATED', '发起变更'),
            ], max_length=24),
        ),
    ]
