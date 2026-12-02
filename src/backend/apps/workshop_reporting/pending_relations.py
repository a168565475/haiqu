from django.db import DEFAULT_DB_ALIAS, connections, models
from django.db.migrations.recorder import MigrationRecorder


def pending_schema_ready(using=DEFAULT_DB_ALIAS, *, migration="0020_pending_punch_work_report"):
    return MigrationRecorder(connections[using]).migration_qs.filter(
        app="workshop_reporting", name=migration,
    ).exists()


def protect_pending(collector, field, rows, using):
    if pending_schema_ready(using) and rows:
        models.PROTECT(collector, field, rows, using)


def clear_pending_report(collector, field, rows, using):
    if pending_schema_ready(using):
        models.SET_NULL(collector, field, rows, using)


# Django 默认先查关联行再调用 on_delete；旧库还没有待核表，需要先判断迁移状态。
protect_pending.lazy_sub_objs = True
clear_pending_report.lazy_sub_objs = True
