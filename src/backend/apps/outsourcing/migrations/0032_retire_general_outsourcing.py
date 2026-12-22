from django.db import migrations, models


# 管材外发仍使用的外发单权限：权限码不变，改挂到管材外发单模型下，原有授权随行保留。
KEPT_PERMISSIONS = {
    'view_outsourcingorder': '可查看外发单',
    'add_outsourcingorder': '可新建外发单',
    'change_outsourcingorder': '可修改外发单',
    'cancel_outsourcingorder': '可取消外发单',
    'confirm_dispatch_outsourcingorder': '可确认委外发料',
    'confirm_return_outsourcingorder': '可确认委外回厂',
    'manage_cutpieceprinting': '办理本人跟进任务的裁片丝印外发',
}
RETIRED_OUTSOURCING_MODELS = (
    'outsourcingorder', 'outsourcingorderproduct', 'outsourcingprocessingitem', 'outsourcingfactoryallocation',
    'outsourcingmaterialitem', 'outsourcingdispatch', 'outsourcingdispatchline', 'outsourcingreturn',
    'outsourcingreturnline', 'outsourcingrawreturn', 'outsourcingrawreturnline', 'outsourcingreconciliation',
    'outsourcingreconciliationentry',
)
RETIRED_METAL_MODELS = (
    'metalprocessingoriginalhandoff', 'originalhandoffpublictransition', 'metalprocessingunsprayedreturn',
    'metalprocessingrework', 'metalprocessingexternalorder', 'metalprocessingexternalhandoff',
    'metalprocessingexternalgoodreturn', 'metalprocessingexternalclosure',
)
# 金工料源上仅服务 P4 外发链的专项操作；完工登记与结清备注继续保留。
RETIRED_SOURCE_ACTIONS = (
    'create_metalprocessingoriginalhandoff', 'register_metalprocessingunsprayedreturn', 'register_metalprocessingrework',
)


def _delete_grants(apps, grants):
    # 资源与分区授权对授权行是 DO_NOTHING 外键，须先删。
    apps.get_model('access_control', 'RoleGrantResource').objects.filter(grant__in=grants).delete()
    apps.get_model('access_control', 'MaterialSectionGrant').objects.filter(grant__in=grants).delete()
    grants.delete()


def _merge_permission(apps, old, current):
    """新位置已有同码权限时，把旧权限上的角色、组和账号授权并入，再删除旧权限。"""
    RoleActionGrant = apps.get_model('access_control', 'RoleActionGrant')
    for grant in RoleActionGrant.objects.filter(permission_id=old.pk):
        duplicate = RoleActionGrant.objects.filter(role_id=grant.role_id, permission_id=current.pk, scope=grant.scope)
        if duplicate.exists():
            # 同角色同范围已有授权，保留已有一条。
            _delete_grants(apps, RoleActionGrant.objects.filter(pk=grant.pk))
        else:
            RoleActionGrant.objects.filter(pk=grant.pk).update(permission_id=current.pk)
    for model_name, field in (('Group', 'permissions'), ('User', 'user_permissions')):
        through = getattr(apps.get_model('auth', model_name), field).through
        owner = f'{model_name.lower()}_id'
        owners = through.objects.filter(permission_id=current.pk).values_list(owner, flat=True)
        through.objects.filter(permission_id=old.pk, **{f'{owner}__in': owners}).delete()
        through.objects.filter(permission_id=old.pk).update(permission_id=current.pk)
    old.delete()


def retire_legacy_outsourcing_permissions(apps, schema_editor):
    """通用委外与金工 P4 外发链退役：保留码改挂管材外发单，退役码连同授权、权限及模型类型一并删除。"""
    from django.db.models import Q

    Permission = apps.get_model('auth', 'Permission')
    ContentType = apps.get_model('contenttypes', 'ContentType')
    Group = apps.get_model('auth', 'Group')
    User = apps.get_model('auth', 'User')
    RoleActionGrant = apps.get_model('access_control', 'RoleActionGrant')

    old_type = ContentType.objects.filter(app_label='outsourcing', model='outsourcingorder').first()
    if old_type is not None:
        tube_type, _ = ContentType.objects.get_or_create(app_label='outsourcing', model='tubeoutsourcingorder')
        for codename, name in KEPT_PERMISSIONS.items():
            old = Permission.objects.filter(content_type_id=old_type.pk, codename=codename).first()
            if old is None:
                continue
            current = Permission.objects.filter(content_type_id=tube_type.pk, codename=codename).first()
            if current is None:
                Permission.objects.filter(pk=old.pk).update(content_type_id=tube_type.pk, name=name)
            else:
                _merge_permission(apps, old, current)

    retired_types = ContentType.objects.filter(
        Q(app_label='outsourcing', model__in=RETIRED_OUTSOURCING_MODELS)
        | Q(app_label='material_issues', model__in=RETIRED_METAL_MODELS)
    )
    permission_ids = list(Permission.objects.filter(
        Q(content_type__in=retired_types)
        | Q(content_type__app_label='material_issues', content_type__model='metalprocessingsource',
            codename__in=RETIRED_SOURCE_ACTIONS)
    ).values_list('pk', flat=True))
    _delete_grants(apps, RoleActionGrant.objects.filter(permission_id__in=permission_ids))
    Group.permissions.through.objects.filter(permission_id__in=permission_ids).delete()
    User.user_permissions.through.objects.filter(permission_id__in=permission_ids).delete()
    Permission.objects.filter(pk__in=permission_ids).delete()
    retired_types.delete()


class Migration(migrations.Migration):
    """退役通用委外单及其发料、回货、原料退回、对账（生产库各表均为 0 行）。"""

    dependencies = [
        ('outsourcing', '0031_quality_unit_length'),
        ('material_issues', '0025_retire_metal_p4_external_flow'),
        ('access_control', '0013_retire_purchase_request_permissions'),
        # 日流水初始化迁移读取过旧外发单号，须先于删表执行。
        ('reference_data', '0029_shared_daily_number_rules'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.RunPython(retire_legacy_outsourcing_permissions, migrations.RunPython.noop),
        migrations.AlterModelOptions(
            name='tubeoutsourcingorder',
            options={'default_permissions': (), 'ordering': ['-created_at', '-id'], 'permissions': [('view_outsourcingorder', '可查看外发单'), ('add_outsourcingorder', '可新建外发单'), ('change_outsourcingorder', '可修改外发单'), ('cancel_outsourcingorder', '可取消外发单'), ('confirm_dispatch_outsourcingorder', '可确认委外发料'), ('confirm_return_outsourcingorder', '可确认委外回厂'), ('manage_cutpieceprinting', '办理本人跟进任务的裁片丝印外发')]},
        ),
        migrations.RemoveConstraint(
            model_name='outsourcingqualityreceipt',
            name='outs_quality_source_kind',
        ),
        migrations.AlterField(
            model_name='outsourcingqualityreceipt',
            name='source_kind',
            field=models.CharField(choices=[('PLAN', '委外总单回货'), ('TUBE', '管材回货')], max_length=16),
        ),
        migrations.AddConstraint(
            model_name='outsourcingqualityreceipt',
            constraint=models.CheckConstraint(condition=models.Q(('source_kind__in', ['PLAN', 'TUBE'])), name='outs_quality_source_kind'),
        ),
        migrations.DeleteModel(name='OutsourcingReconciliationEntry'),
        migrations.DeleteModel(name='OutsourcingReconciliation'),
        migrations.DeleteModel(name='OutsourcingRawReturnLine'),
        migrations.DeleteModel(name='OutsourcingRawReturn'),
        migrations.DeleteModel(name='OutsourcingReturnLine'),
        migrations.DeleteModel(name='OutsourcingReturn'),
        migrations.DeleteModel(name='OutsourcingDispatchLine'),
        migrations.DeleteModel(name='OutsourcingDispatch'),
        migrations.DeleteModel(name='OutsourcingMaterialItem'),
        migrations.DeleteModel(name='OutsourcingFactoryAllocation'),
        migrations.DeleteModel(name='OutsourcingProcessingItem'),
        migrations.DeleteModel(name='OutsourcingOrderProduct'),
        migrations.DeleteModel(name='OutsourcingOrder'),
    ]
