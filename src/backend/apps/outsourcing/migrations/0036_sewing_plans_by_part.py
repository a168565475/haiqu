from django.db import migrations, models


class Migration(migrations.Migration):
    """车缝按部位占用：同一款可以分几张单外发，别的工艺仍是一款一张。"""

    dependencies = [
        ('outsourcing', '0035_dispatch_cut_pieces_permission'),
    ]

    operations = [
        migrations.RemoveConstraint(model_name='tubeoutsourcingorder', name='tube_active_plan_unique'),
        migrations.AddConstraint(
            model_name='tubeoutsourcingorder',
            constraint=models.UniqueConstraint(
                fields=('product_line', 'craft'), name='tube_active_plan_unique',
                condition=models.Q(('is_plan', True), models.Q(('status', 'CANCELLED'), _negated=True),
                                   models.Q(('source_snapshot__contains', {'sewing_inputs': True}), _negated=True))),
        ),
    ]
