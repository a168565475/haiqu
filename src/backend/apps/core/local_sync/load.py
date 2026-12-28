"""把正式站导出的数据装进本机数据库：一个事务，要么整个换掉，要么保持原样。"""

import json

from django.conf import settings
from django.contrib.auth.hashers import is_password_usable
from django.core.cache import caches
from django.db import connection, transaction

from .export import FORMAT, KEPT_LOCAL, quoted, read_migrations, read_schema


class SyncError(Exception):
    """能直接给用户看的原因。"""


# 正式站排着队要往外发的，本机一律不发。
CANCEL_QUEUED = (
    ("outreach_outbound_message",
     "UPDATE outreach_outbound_message SET status='CANCELLED', lease_owner=NULL, lease_expires_at=NULL "
     "WHERE status IN ('QUEUED', 'SENDING')"),
    ("wecom_notification_delivery",
     "UPDATE wecom_notification_delivery SET status='SKIPPED' "
     "WHERE channel='WECOM' AND status IN ('PENDING', 'PROCESSING')"),
)


def ensure_local():
    if not (settings.DEBUG and settings.LOCAL_PRODUCTION_SYNC_ROOT and connection.settings_dict["HOST"] == "postgres"):
        raise SyncError("只能在本机 ERP 上同步。")


def read_json(source):
    line = source.readline()
    try:
        value = json.loads(line)
    except ValueError:
        value = None
    if not line.endswith(b"\n") or not isinstance(value, dict):
        raise SyncError("正式站的数据没有传完整。")
    return value


def read_header(source):
    header = read_json(source)
    if header.get("format") != FORMAT:
        raise SyncError("正式站的数据没有传完整。")
    return header


def names(values, limit=3):
    values = sorted(values)
    return "、".join(values[:limit]) + (f" 等 {len(values)} 处" if len(values) > limit else "")


def check_compatible(cursor, header):
    """两边程序版本不同就停在这里，此时还没有动过本机数据。"""
    local, remote = set(read_migrations(cursor)), set(header["migrations"])
    problems = []
    if local - remote:
        problems.append(f"本机多了正式站还没有的改动（{names(local - remote)}）")
    if remote - local:
        problems.append(f"本机少了正式站已有的改动（{names(remote - local)}）")
    if not problems:
        ours, theirs = read_schema(cursor), header["schema"]
        different = {table for table in ours.keys() | theirs.keys() if ours.get(table) != theirs.get(table)}
        if different:
            problems.append(f"有些表的格式不一样（{names(different)}）")
    if problems:
        raise SyncError("本机和正式站的程序版本不一样：" + "；".join(problems) + "。")


def read_exact(source, size):
    data = source.read(size)
    if len(data) != size:
        raise SyncError("正式站的数据没有传完整。")
    return data


def chunks(source):
    while size := int.from_bytes(read_exact(source, 4), "big"):
        yield read_exact(source, size)


def local_admins(cursor):
    cursor.execute("SELECT username, password FROM auth_user WHERE is_superuser AND is_active")
    admins = [(name, password) for name, password in cursor.fetchall() if is_password_usable(password)]
    if not admins:
        raise SyncError("本机没有能登录的管理员账号，同步后会进不去。")
    return admins


def restore_admins(cursor, admins):
    restored = 0
    for username, password in admins:
        cursor.execute("UPDATE auth_user SET password=%s WHERE username=%s AND is_superuser AND is_active",
                       [password, username])
        restored += cursor.rowcount
    if not restored:
        raise SyncError("正式站里没有本机这个管理员账号，同步后会进不去。")


def replace_data(cursor, source):
    header = read_header(source)
    check_compatible(cursor, header)
    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    admins = local_admins(cursor)
    # 整套数据来自同一时刻的正式站，外键和触发器已在那边校验过；这里关掉，装入顺序就不用管。
    cursor.execute("SET LOCAL session_replication_role = replica")
    replaced = ", ".join(quoted(table) for table in header["schema"] if table not in KEPT_LOCAL)
    cursor.execute(f"TRUNCATE {replaced}")
    rows = {}
    for table in header["tables"]:
        columns = ", ".join(quoted(name) for name, spec in header["schema"][table].items() if not spec[2])
        with cursor.copy(f"COPY {quoted(table)} ({columns}) FROM STDIN") as copy:
            for chunk in chunks(source):
                copy.write(chunk)
        rows[table] = cursor.rowcount
    footer = read_json(source)
    if not footer.get("complete") or footer["rows"] != rows:
        raise SyncError("正式站的数据没有传完整。")
    restore_admins(cursor, admins)
    for table, statement in CANCEL_QUEUED:
        if table in rows:
            cursor.execute(statement)
    for name, (last_value, is_called) in footer["sequences"].items():
        # 用 ALTER 而不是 setval：失败时能跟着事务一起撤回。
        cursor.execute(f"ALTER SEQUENCE {quoted(name)} RESTART WITH {int(last_value) + bool(is_called)}")
    cursor.execute("SET LOCAL session_replication_role = origin")
    return {"tasks": rows.get("production_task", 0), "boms": rows.get("bom", 0), "rows": sum(rows.values())}


def load(source):
    ensure_local()
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '15s'")
        cursor.execute("SET LOCAL statement_timeout = '10min'")
        return replace_data(cursor, source)


def refresh_after_load():
    """数据已经换好；这两样失败不影响结果。"""
    for step in (lambda: caches["configuration"].clear(), analyze):
        try:
            step()
        except Exception:  # noqa: BLE001
            pass


def analyze():
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
