from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from apps.assistant_api.models import MuseJournalCallback, MuseJournalGrant
from apps.assistant_api.oauth_serializers import MUSE_CALLBACK
from apps.assistant_api.journal_binding import revoke_grant


class Command(BaseCommand):
    help = "核对 Muse 工作日报回调，按授权编号单独吊销连接。禁止依据公网请求自动信任地址。"

    def add_arguments(self, parser):
        commands = parser.add_subparsers(dest="action", required=True)
        verify = commands.add_parser("verify", help="仅在与本人发起的真实 Muse 请求核对后使用")
        verify.add_argument("--uri", required=True)
        commands.add_parser("list").add_argument("--employee-code", required=True)
        commands.add_parser("revoke").add_argument("--grant-id", required=True, type=UUID)

    def handle(self, action, **options):
        if action == "revoke":
            if not revoke_grant(options["grant_id"]):
                raise CommandError("没有可吊销的授权。")
            return "已吊销该次 Muse 日报授权。"
        if action == "list":
            grants = MuseJournalGrant.objects.filter(
                employee__employee_code=options["employee_code"], revoked_at=None, consumed_at__isnull=False,
            ).order_by("-authorized_at")
            for grant in grants:
                self.stdout.write(f"{grant.pk} {grant.authorized_at.isoformat()}")
            return
        uri = options["uri"]
        if uri != MUSE_CALLBACK:
            raise CommandError("地址与该次实际请求不一致，未登记。")
        _, created = MuseJournalCallback.objects.get_or_create(uri=uri)
        if not created:
            raise CommandError("地址已经登记过，不重复添加或自动重新启用。")
        return "已登记本次人工核实的精确回调地址。"
