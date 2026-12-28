"""搜索、写信跑完来报一声：盯单多两种，由程序建。"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0020_pick_cards'),
        ('organizations', '0004_employee_workshop_employee_workshop_is_supervisor_and_more'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='watch',
            name='assistant_watch_kind_valid',
        ),
        migrations.AlterField(
            model_name='watch',
            name='kind',
            field=models.CharField(choices=[('ARRIVAL', '采购到货'), ('RETURN', '外发回货'), ('STATUS', '生产任务状态变化'), ('DUE', '交期前还没完工'), ('MATERIAL', '缺料解除'), ('SEARCH', '客户搜索跑完'), ('LETTERS', '开发信写完')], max_length=10),
        ),
        migrations.AddConstraint(
            model_name='watch',
            constraint=models.CheckConstraint(condition=models.Q(('kind__in', ['ARRIVAL', 'RETURN', 'STATUS', 'DUE', 'MATERIAL', 'SEARCH', 'LETTERS'])), name='assistant_watch_kind_valid'),
        ),
    ]
