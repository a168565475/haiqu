from django.db import migrations


APP_LABEL = 'production_tasks'
MODEL = 'productionrunbatch'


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
    """生产批次表已在 0026 删除，补删其默认权限与模型类型。"""

    dependencies = [
        ('production_tasks', '0026_retire_run_batch'),
        ('access_control', '0013_retire_purchase_request_permissions'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.RunPython(remove_retired_permissions, migrations.RunPython.noop),
    ]
