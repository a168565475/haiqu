from django.db import migrations


# 0011 建立的触发器随表一起删除；触发函数不随表删除，需单独清理。
DROP_TRANSITION_GUARD = "DROP FUNCTION IF EXISTS protect_metal_original_public_transition();"


class Migration(migrations.Migration):
    """退役金工 P4 外发链：旧单交接、未喷塑退回、返工及金工外发单（生产库各表均为 0 行）。"""

    dependencies = [
        ('material_issues', '0024_warehouse_direct_issue_permission'),
        # 日流水初始化迁移读取过旧外发单号，须先于删表执行。
        ('reference_data', '0029_shared_daily_number_rules'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='metalprocessingsource',
            options={'default_permissions': ('view',), 'permissions': [('register_metalprocessingcompletion', '可登记金工合格完成支数'), ('close_metalprocessingsource', '可备注结清金工加工来源')]},
        ),
        migrations.DeleteModel(name='MetalProcessingExternalClosure'),
        migrations.DeleteModel(name='MetalProcessingExternalGoodReturn'),
        migrations.DeleteModel(name='MetalProcessingExternalHandoff'),
        migrations.DeleteModel(name='MetalProcessingExternalOrder'),
        migrations.DeleteModel(name='MetalProcessingRework'),
        migrations.DeleteModel(name='MetalProcessingUnsprayedReturn'),
        migrations.DeleteModel(name='OriginalHandoffPublicTransition'),
        migrations.DeleteModel(name='MetalProcessingOriginalHandoff'),
        migrations.RunSQL(DROP_TRANSITION_GUARD, reverse_sql=migrations.RunSQL.noop),
    ]
