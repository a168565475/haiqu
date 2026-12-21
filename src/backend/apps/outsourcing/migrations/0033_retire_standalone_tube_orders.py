from django.db import migrations, models


class Migration(migrations.Migration):
    """退役独立外发单及其一次性最终回货：只保留委外总单与总单下的分次发货。

    先加 tube_order_plan_or_batch：库里若仍有独立外发单（最终回货只挂在独立单上），
    约束校验会失败并中止迁移，不会在删表时丢失回货凭证。
    """

    dependencies = [
        ('outsourcing', '0032_retire_general_outsourcing'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='outsourcingqualityreceipt',
            name='outs_quality_source_kind',
        ),
        migrations.AlterField(
            model_name='outsourcingqualityreceipt',
            name='source_kind',
            field=models.CharField(choices=[('PLAN', '委外总单回货')], max_length=16),
        ),
        migrations.AddConstraint(
            model_name='outsourcingqualityreceipt',
            constraint=models.CheckConstraint(condition=models.Q(('source_kind__in', ['PLAN'])), name='outs_quality_source_kind'),
        ),
        migrations.AddConstraint(
            model_name='tubeoutsourcingorder',
            constraint=models.CheckConstraint(condition=models.Q(('is_plan', True), ('plan__isnull', False), _connector='OR'), name='tube_order_plan_or_batch'),
        ),
        migrations.DeleteModel(name='TubeOutsourcingReceiptLine'),
        migrations.DeleteModel(name='TubeOutsourcingReceipt'),
    ]
