from django.db import migrations


APP_LABEL = 'workshop_reporting'
MODEL = 'workshopreportingscope'


def remove_retired_permissions(apps, schema_editor):
    """退役模型的默认权限连同角色授权、组和账号授权、模型类型一并删除。"""
    ContentType = apps.get_model('contenttypes', 'ContentType')
    Permission = apps.get_model('auth', 'Permission')
    RoleActionGrant = apps.get_model('access_control', 'RoleActionGrant')
    types = ContentType.objects.filter(app_label=APP_LABEL, model=MODEL)
    permission_ids = list(Permission.objects.filter(content_type__in=types).values_list('pk', flat=True))
    grants = RoleActionGrant.objects.filter(permission_id__in=permission_ids)
    # 资源与分区授权对授权行是 DO_NOTHING 外键，须先删。
    apps.get_model('access_control', 'RoleGrantResource').objects.filter(grant__in=grants).delete()
    apps.get_model('access_control', 'MaterialSectionGrant').objects.filter(grant__in=grants).delete()
    grants.delete()
    apps.get_model('auth', 'Group').permissions.through.objects.filter(permission_id__in=permission_ids).delete()
    apps.get_model('auth', 'User').user_permissions.through.objects.filter(permission_id__in=permission_ids).delete()
    Permission.objects.filter(pk__in=permission_ids).delete()
    types.delete()


class Migration(migrations.Migration):
    """退役员工车间范围：车间可见范围只按角色授权读取（生产库此表为 0 行）。"""

    dependencies = [
        ('workshop_reporting', '0023_optional_task_wage_column_mapping'),
        ('access_control', '0013_retire_purchase_request_permissions'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.DeleteModel(name='WorkshopReportingScope'),
        migrations.RunPython(remove_retired_permissions, migrations.RunPython.noop),
    ]
