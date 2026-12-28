import json
import sys

from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection

from apps.core.local_sync.load import SyncError, check_compatible, ensure_local, load, read_header, refresh_after_load


class Command(BaseCommand):
    help = "把正式站导出的数据（标准输入）装进本机数据库。由本机小帮手调用，正式站上不能用。"

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true", help="只核对两边版本，不改数据")

    def handle(self, *args, check, **options):
        try:
            if check:
                ensure_local()
                with connection.cursor() as cursor:
                    check_compatible(cursor, read_header(sys.stdin.buffer))
                return
            result = load(sys.stdin.buffer)
        except SyncError as error:
            self.stderr.write(str(error))
            raise SystemExit(2) from error
        except DatabaseError as error:
            diag = getattr(error.__cause__, "diag", None)
            self.stderr.write(f"本机数据库没有写成功（{getattr(diag, 'sqlstate', '')} "
                              f"{getattr(diag, 'table_name', None) or getattr(diag, 'constraint_name', None) or ''}）。")
            raise SystemExit(2) from error
        refresh_after_load()
        self.stdout.write(json.dumps(result))
