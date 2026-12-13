from django.db import DEFAULT_DB_ALIAS, connections, models
from django.db.migrations.recorder import MigrationRecorder


def _migration_applied(using, name):
    return MigrationRecorder(connections[using]).migration_qs.filter(app='outsourcing', name=name).exists()


def quality_schema_ready(using=DEFAULT_DB_ALIAS):
    return _migration_applied(using, '0031_quality_unit_length')


def protect_quality_source(collector, field, rows, using):
    # 部署代码与启用迁移之间，已有业务档案的删除不能查询尚未建立的质检表。
    if _migration_applied(using, '0030_outsourcing_quality') and rows:
        models.PROTECT(collector, field, rows, using)


protect_quality_source.lazy_sub_objs = True
