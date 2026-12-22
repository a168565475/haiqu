import os
import subprocess
import sys

from django.conf import settings
from django.db import connection
from django.test import TestCase


class DatabaseOptionsTests(TestCase):
    def test_jit_is_off_because_compiling_takes_longer_than_these_queries(self):
        with connection.cursor() as cursor:
            cursor.execute("SHOW jit")
            self.assertEqual(cursor.fetchone()[0], "off")

    def test_pgoptions_from_the_environment_still_applies(self):
        """连接参数会盖掉 PGOPTIONS；发布核对靠它保持只读，不能丢。"""
        code = ("import django; django.setup()\nfrom django.db import connection\nc = connection.cursor()\n"
                "c.execute('SHOW default_transaction_read_only'); a = c.fetchone()[0]\nc.execute('SHOW jit'); print(a, c.fetchone()[0])")
        result = subprocess.run([sys.executable, "-B", "-c", code], cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=60,
                                env={**os.environ, "PGOPTIONS": "-c default_transaction_read_only=on"})
        self.assertEqual(result.stdout.split(), ["on", "off"], result.stderr[-500:])
