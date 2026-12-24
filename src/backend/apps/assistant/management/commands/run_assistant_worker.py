import signal

from django.core.management.base import BaseCommand

from apps.assistant.worker import THREADS, Worker


class Command(BaseCommand):
    help = "企业智能体的后台程序：回答员工的提问。常驻运行，收到停止信号后把手上的问题标为中断再退出。"

    def add_arguments(self, parser):
        parser.add_argument("--threads", type=int, default=THREADS, help="同时回答几个人")

    def handle(self, *args, **options):
        worker = Worker(threads=max(1, options["threads"]))
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: worker.stopping.set())
        self.stdout.write(f"STARTED {worker.threads} threads")
        self.stdout.flush()
        worker.run()
        self.stdout.write("STOPPED")
