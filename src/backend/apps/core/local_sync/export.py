"""在正式站后端容器里只读导出数据。由本机小帮手经 SSH 送过去执行，不依赖正式站上有没有这个文件。

输出：一行 JSON 表头，然后每张表若干个数据块（4 字节长度 + 内容，长度 0 结束），最后一行 JSON 结尾。
"""

import json
import os
import re
import sys
import tarfile

FORMAT = "haiqu-local-sync-1"
# 本机自己留着的表：不下载，也不清空。
KEPT_LOCAL = frozenset({"django_migrations", "django_session"})
# 凭证、会话和对外连接：不下载，本机同步后是空表。
NOT_DOWNLOADED = frozenset({
    "app_device",
    "assistant_api_assistanttoken", "assistant_api_musejournalbinding", "assistant_api_musejournalcallback",
    "assistant_api_musejournalclient", "assistant_api_musejournalgrant", "bom_pairing_invitation",
    "codex_connection", "codex_operation", "factory_mcp_reader", "journal_mcp_journaldevice",
    "wecom_directory_snapshot", "wecom_oauth_state",
})
SECRET_COLUMN = re.compile(
    r"ciphertext|encrypted|secret|passw|credential|api_?key|aes_?key|private_?key|cookie|webhook|(?:^|_)(?:token|access_key)$")
TEXT_TYPES = ("text", "character varying", "character", "bytea", "json", "jsonb")
WECOM_TABLE = re.compile(r"^(?:wecom|attendance)_")
WECOM_ID_COLUMNS = frozenset({"user_id", "user_id_snapshot"})
JSON_WECOM_ID = r'"(userid|user_id|acctid|open_userid)"\s*:\s*"[^"]*"'


class ExportError(Exception):
    pass


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def read_schema(cursor):
    """每张表的列和类型；两边一样才能搬。"""
    cursor.execute("""
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, a.attgenerated <> ''
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY c.relname, a.attnum
    """)
    schema = {}
    for table, column, kind, required, generated in cursor.fetchall():
        schema.setdefault(table, {})[column] = [kind, required, generated]
    return schema


def read_migrations(cursor):
    cursor.execute("SELECT app, name FROM django_migrations")
    return sorted({f"{app}.{name}" for app, name in cursor.fetchall()})


def links_to_missing(cursor):
    """指向“不下载”的表的外键列：能为空就置空，不能为空说明清单要改。"""
    cursor.execute("""
        SELECT child.relname, a.attname, parent.relname, a.attnotnull
        FROM pg_constraint c JOIN pg_class child ON child.oid = c.conrelid
        JOIN pg_class parent ON parent.oid = c.confrelid JOIN pg_namespace n ON n.oid = child.relnamespace
        JOIN pg_attribute a ON a.attrelid = child.oid AND a.attnum = ANY(c.conkey)
        WHERE c.contype = 'f' AND n.nspname = 'public'
    """)
    links = set()
    for child, column, parent, required in cursor.fetchall():
        if parent not in NOT_DOWNLOADED or child in NOT_DOWNLOADED:
            continue
        if required:
            raise ExportError(f"{child}.{column} 必须指向没有下载的 {parent}，同步清单要先改。")
        links.add((child, column))
    return links


def column_value(table, column, kind, required, cleared):
    """这一列导出什么：原值，或者在正式站这头就抹掉。"""
    name = quoted(column)
    base = kind.split("(")[0]
    if (table, column) in cleared:
        return "NULL"
    if table == "auth_user" and column == "password":
        return "'!'"
    if table == "attendance_workbench_config" and column == "nightly_push_user_ids":
        return "'[]'"
    if base in TEXT_TYPES and SECRET_COLUMN.search(column):
        return "NULL" if not required else "'{}'" if base in ("json", "jsonb") else "''"
    if WECOM_TABLE.match(table):
        if column in WECOM_ID_COLUMNS and base == "character varying":
            # 同一个人在各张表里换成同一个假标识，考勤和员工仍能对上。
            return f"CASE WHEN {name} = '' THEN '' ELSE 'local-' || left(md5(lower({name})), 16) END"
        if base == "jsonb":
            return f"regexp_replace({name}::text, '{JSON_WECOM_ID}', '\"\\1\": \"local\"', 'gi')"
    return name


def write_line(output, value):
    output.write(json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n")


def read_sequences(cursor):
    cursor.execute("""
        SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'S' ORDER BY c.relname
    """)
    values = {}
    for name, in cursor.fetchall():
        cursor.execute(f"SELECT last_value, is_called FROM {quoted(name)}")
        values[name] = list(cursor.fetchone())
    return values


def export_data(cursor, output):
    """调用方负责开好只读、可重复读的事务。"""
    schema = read_schema(cursor)
    cleared = links_to_missing(cursor)
    tables = [name for name in schema if name not in KEPT_LOCAL | NOT_DOWNLOADED]
    write_line(output, {
        "format": FORMAT, "schema": schema, "migrations": read_migrations(cursor),
        "kept": sorted(KEPT_LOCAL), "tables": tables,
    })
    rows = {}
    for table in tables:
        columns = {name: spec for name, spec in schema[table].items() if not spec[2]}
        values = ", ".join(column_value(table, name, spec[0], spec[1], cleared) for name, spec in columns.items())
        with cursor.copy(f"COPY (SELECT {values} FROM {quoted(table)}) TO STDOUT") as copy:
            for chunk in copy:
                output.write(len(chunk).to_bytes(4, "big"))
                output.write(chunk)
        output.write(bytes(4))
        rows[table] = cursor.rowcount
    # 编号计数不受事务快照约束，放在最后读，只会比数据新，不会撞号。
    write_line(output, {"rows": rows, "sequences": read_sequences(cursor), "complete": True})


def list_files(root):
    """正式站附件的相对路径和大小。"""
    found = {}
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isfile(path) and not os.path.islink(path):
                found[os.path.relpath(path, root)] = os.path.getsize(path)
    return found


def send_files(root, names, output):
    """把点名的附件逐个写成 tar 流；刚好被删掉的跳过。"""
    base = os.path.realpath(root)
    with tarfile.open(fileobj=output, mode="w|") as archive:
        for name in names:
            path = os.path.realpath(os.path.join(base, name))
            if not path.startswith(base + os.sep) or not os.path.isfile(path):
                continue
            with open(path, "rb") as file:
                info = tarfile.TarInfo(name)
                info.size = os.fstat(file.fileno()).st_size
                archive.addfile(info, file)


def main(mode):
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()
    from django.conf import settings
    from django.db import connection, transaction

    if mode == "files":
        write_line(sys.stdout.buffer, list_files(settings.MEDIA_ROOT))
    elif mode == "fetch":
        send_files(settings.MEDIA_ROOT, json.load(sys.stdin), sys.stdout.buffer)
    elif mode == "data":
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cursor.execute("SET LOCAL lock_timeout = '5s'")
            cursor.execute("SET LOCAL statement_timeout = '5min'")
            export_data(cursor, sys.stdout.buffer)
    sys.stdout.buffer.flush()
