"""M10 上线时跑一次：停掉有信没发成、后面还排着的开发信；把以前「只查过域名就算有效」的邮箱改过来，
恢复被重新核验盖掉的 XFindly 结果；给还没用 XFindly 查过的 A、B 级客户排查询。默认只看数，加 --apply 才改。"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.outreach import finders, sequences, xfindly
from apps.outreach.emailcheck import DOMAIN_ONLY
from apps.outreach.models import (ContactLookup, ContactLookupStatus, EmailStatus, LeadCompany, LeadContact, Sequence,
                                  SequenceStatus)


class Command(BaseCommand):
    help = "停掉有信没发成的开发信，更正邮箱状态，给没查过的 A、B 级客户排 XFindly 查询。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="真的改；不加只显示会改多少")

    def handle(self, *args, apply=False, **options):
        with transaction.atomic():
            stopped = self.stop_letters()
            domain_only = LeadContact.objects.filter(email_status=EmailStatus.VALID, email_check_detail="域名能收信")
            unverified = domain_only.update(email_status=EmailStatus.UNVERIFIED, email_check_detail=DOMAIN_ONLY)
            restored = sum(finders.apply_results(lookup) for lookup in ContactLookup.objects.filter(
                channel__code=xfindly.CHANNEL_CODE, status=ContactLookupStatus.DONE)
                .select_related("channel", "company").order_by("created_at"))
            companies = LeadCompany.objects.filter(archived_at__isnull=True, grade__in=finders.AUTO_GRADES)
            queued = sum(finders.queue_auto_lookup(company) is not None for company in companies)
            if not apply:
                transaction.set_rollback(True)
        self.stdout.write(f"要停的开发信：{stopped} 组\n只查过域名、改成「没验过」：{unverified} 个邮箱\n"
                          f"记上 XFindly 结果：{restored} 个邮箱\n排 XFindly 查询：{queued} 家")
        self.stdout.write("已改好。" if apply else "只是看看，没有改。加 --apply 才改。")

    def stop_letters(self) -> int:
        count = 0
        for sequence in Sequence.objects.select_for_update().filter(status=SequenceStatus.ACTIVE):
            draft = sequences.undelivered_letters().filter(sequence=sequence).select_related("outbound_message") \
                .order_by("step_number").first()
            if draft:
                sequences.stop_undelivered(sequence, draft)
                count += 1
        return count
