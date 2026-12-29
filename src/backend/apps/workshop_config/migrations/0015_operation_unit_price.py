from django.db import migrations, models


class Migration(migrations.Migration):
    """工序带上单价、每件做几次和在方案里的顺序；只加字段，原有工序单价为空。"""

    dependencies = [('workshop_config', '0014_workshop_roster_entry')]

    operations = [
        migrations.AddField('operation', 'unit_price',
                            models.DecimalField(blank=True, decimal_places=4, max_digits=18, null=True)),
        migrations.AddField('operation', 'times_per_product', models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField('operation', 'line_order', models.PositiveIntegerField(default=0)),
        migrations.AlterModelOptions('operation', {'ordering': ['line_order', 'operation_number', 'id']}),
        migrations.AddConstraint('operation', models.CheckConstraint(
            condition=models.Q(('unit_price__isnull', True), ('unit_price__gte', 0), _connector='OR'),
            name='workshop_operation_price_valid')),
        migrations.AddConstraint('operation', models.CheckConstraint(
            condition=models.Q(('times_per_product__isnull', True), ('times_per_product__gte', 1), _connector='OR'),
            name='workshop_operation_times_valid')),
    ]
