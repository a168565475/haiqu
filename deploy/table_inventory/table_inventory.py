"""只读盘点数据库里的每张表：所属模块、行数、最近写入时间、累计增删改次数、占用空间。

在后端容器内运行，CSV 输出到标准输出，统计时间和汇总输出到标准错误：
    docker exec -i <后端容器> python -B - < table_inventory.py > table_inventory.csv

inserts/updates/deletes 来自 PostgreSQL 统计，从 stats_reset 起累计；
现在 0 行但 inserts 不为 0，说明这张表写过、后来被清掉了。
"""

import csv
import os
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.apps import apps
from django.db import connection, transaction


COLUMNS = ["table", "app", "model", "rows", "last_created_at", "last_updated_at",
           "inserts", "updates", "deletes", "total_bytes"]

TABLE_STATS = """
    SELECT c.relname, pg_total_relation_size(c.oid),
           coalesce(s.n_tup_ins, 0), coalesce(s.n_tup_upd, 0), coalesce(s.n_tup_del, 0),
           array_remove(array_agg(a.attname::text), NULL)
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
    LEFT JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
         AND a.attname IN ('created_at', 'updated_at')
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
    GROUP BY c.oid, c.relname, s.n_tup_ins, s.n_tup_upd, s.n_tup_del
    ORDER BY c.relname
"""


def table_owners():
    return {model._meta.db_table: (model._meta.app_label, model.__name__)
            for model in apps.get_models(include_auto_created=True)}


def count_rows(cursor, table, time_columns):
    selects = ["count(*)"] + [f"max({column})" if column in time_columns else "NULL"
                              for column in ("created_at", "updated_at")]
    cursor.execute(f"SELECT {', '.join(selects)} FROM {connection.ops.quote_name(table)}")
    return cursor.fetchone()


def main():
    owners = table_owners()
    writer = csv.writer(sys.stdout)
    writer.writerow(COLUMNS)
    empty = total = 0
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute("SET LOCAL statement_timeout = '30s'")
        cursor.execute("SELECT now(), stats_reset FROM pg_stat_database WHERE datname = current_database()")
        taken_at, stats_reset = cursor.fetchone()
        cursor.execute(TABLE_STATS)
        for table, size, inserts, updates, deletes, time_columns in cursor.fetchall():
            rows, last_created, last_updated = count_rows(cursor, table, time_columns)
            app, model = owners.get(table, ("", ""))
            writer.writerow([table, app, model, rows, last_created or "", last_updated or "",
                             inserts, updates, deletes, size])
            total += 1
            empty += rows == 0
    print(f"统计时间 {taken_at}；增删改统计起点 {stats_reset or '数据库创建时'}；"
          f"共 {total} 张表，其中 {empty} 张为空", file=sys.stderr)


if __name__ == "__main__":
    main()
