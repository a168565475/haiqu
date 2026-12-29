"""AI 搜客户时给的邮箱，补核一遍（M11-T10）。

2026-12-28 傍晚换成 DeepSeek 搜客户以后，到补上核对之前，AI 给的邮箱直接建了联系人，有的是按“info@域名”猜的。
这里再去官网找一遍：原样有的不动；没核到的标成“有风险”，写明原因；别处验证过的、已经判了有风险或无效的不动。不删联系人，不动已经写好的信。默认只看不改，加 --apply 才改。
"""
from collections import Counter

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.outreach import verification
from apps.outreach.models import CandidateResult, EmailStatus, LeadContact, SearchCandidate
from apps.outreach.providers.registry import get_page_fetcher

NOTE = "AI 搜到的邮箱，官网上没核到，发之前核实"
CHECKED_BY = "官网核对"


class Command(BaseCommand):
    help = "补核 AI 搜客户时给的邮箱：官网上没有的标成“有风险”。"

    def add_arguments(self, parser):
        parser.add_argument("--since", required=True, help="从什么时候开始的搜索，像 2026-12-28T16:30+08:00")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        fetcher, counts = get_page_fetcher(), Counter()
        rows = SearchCandidate.objects.filter(run__created_at__gte=parse_datetime(options["since"]), result=CandidateResult.CREATED).exclude(public_email="")
        for candidate in rows.select_related("company"):
            contact = LeadContact.objects.filter(company=candidate.company, email_normalized=candidate.public_email, archived_at__isnull=True).first()
            if contact is None:
                counts["没有这个联系人"] += 1
                continue
            if contact.email_verified_by or contact.email_status in (EmailStatus.RISKY, EmailStatus.INVALID):
                counts["已有别的结论，不动"] += 1  # 找联系人时验证过能收信的，不能因为官网没写就改成有风险
                continue
            on_site = list((candidate.company.verify_result or {}).get("site_emails", []))
            if candidate.public_email not in on_site:
                pages, _error = verification.read_site(candidate.company, fetcher, look_for_email=True)
                on_site += pages[0].get("site_emails", []) if pages else []
            if candidate.public_email in on_site:
                counts["官网上有"] += 1
                continue
            counts["官网是别的邮箱" if on_site else "官网上没核到"] += 1
            if options["apply"]:
                other = f"；官网上写的是 {on_site[0]}" if on_site else ""
                LeadContact.objects.filter(pk=contact.pk, email_verified_by="").update(email_status=EmailStatus.RISKY, email_check_detail=f"{NOTE}{other}"[:200],
                                                                email_verified_by=CHECKED_BY, email_checked_at=timezone.now(), updated_at=timezone.now())
        done = "已标成有风险" if options["apply"] else "只看没改"
        self.stdout.write("，".join(f"{name} {count}" for name, count in counts.items()) + f"（{done}）")
