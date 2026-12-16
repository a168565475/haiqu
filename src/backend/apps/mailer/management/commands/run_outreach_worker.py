import threading
import time
from uuid import uuid4

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.mailer import worker
from apps.mailer.safety import outreach_environment
from apps.mailer.worker import process_tick


class Command(BaseCommand):
    help = ("处理获客模块的后台任务（发送、收信、核验、生成、搜索、查联系人……）。默认单轮；"
            "--watch 常驻，每种任务各开线程同时跑；--watch --serial 按旧方式一个接一个跑。")

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--serial", action="store_true", help="常驻时只用一个线程，各种任务轮流处理（排查问题用）")
        parser.add_argument("--interval", type=int, default=5)

    def handle(self, *args, **options):
        if not 1 <= options["interval"] <= 60:
            raise CommandError("--interval 必须在 1..60 秒之间。")
        outreach_environment()  # 配置错误时立即失败
        if options["watch"] and not options["serial"]:
            self._watch_lanes(options["interval"])
            return
        owner_id = uuid4()
        try:
            while True:
                close_old_connections()
                processed = process_tick(owner_id)
                if not options["watch"]:
                    self.stdout.write("PROCESSED" if processed else "IDLE")
                    break
                time.sleep(options["interval"])
        except KeyboardInterrupt:
            self.stdout.write("STOPPED")
        finally:
            close_old_connections()

    def _watch_lanes(self, interval: int) -> None:
        stop = threading.Event()
        threads = worker.start_lanes(interval, stop)
        self.stdout.write(f"STARTED {len(threads)} threads: " + ", ".join(t.name for t in threads))
        try:
            while True:
                dead = [t.name for t in threads if not t.is_alive()]
                if dead:  # 退出后由容器重启（restart: unless-stopped）
                    raise CommandError(f"后台线程意外退出：{', '.join(dead)}")
                time.sleep(interval)
        except KeyboardInterrupt:
            self.stdout.write("STOPPED")
        finally:
            stop.set()
            deadline = time.monotonic() + 5
            for thread in threads:
                thread.join(timeout=max(0.0, deadline - time.monotonic()))
