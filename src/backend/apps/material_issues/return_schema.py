from django.db import DEFAULT_DB_ALIAS, connections, models
from django.db.migrations.recorder import MigrationRecorder


def return_schema_ready(using=DEFAULT_DB_ALIAS):
    return MigrationRecorder(connections[using]).migration_qs.filter(app="material_issues", name="0020_production_material_returns").exists()


def registration_schema_ready(using=DEFAULT_DB_ALIAS):
    return MigrationRecorder(connections[using]).migration_qs.filter(app="material_issues", name="0023_warehouse_return_registration").exists()


def protect_return_source(collector, field, rows, using):
    if return_schema_ready(using) and rows:
        models.PROTECT(collector, field, rows, using)


# 兼容代码已更新但退料迁移尚未执行的窗口，删除既有草稿时先查迁移再查关联表。
protect_return_source.lazy_sub_objs = True
