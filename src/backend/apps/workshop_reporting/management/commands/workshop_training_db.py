from django.core.management.base import BaseCommand
from apps.workshop_reporting.training_database import initialize_base, populate_base, prepare_preview
from apps.workshop_reporting.training_snapshot import DIRECTORS


class Command(BaseCommand):
    help = "本机教学库准备：先 init，在 PostgreSQL 容器导入仅结构的 pg_dump，再 populate。"

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["init", "populate", "warm"])

    def handle(self, *args, **options):
        if options["action"] == "init":
            initialize_base()
        elif options["action"] == "populate":
            populate_base()
        else:
            for shop in DIRECTORS:
                prepare_preview(shop, required=True)
        self.stdout.write("本机训练库步骤完成。")
