"""获客模块查询。"""
from django.db.models import Count, Q

from apps.mailer.models import OutboundMessage, Suppression

from .models import LeadCompany


def lead_companies(*, keyword="", grade="", status="", country_code="", include_archived=False):
    queryset = LeadCompany.objects.select_related("owner_employee").annotate(contact_count=Count("contacts"))
    if not include_archived:
        queryset = queryset.filter(archived_at__isnull=True)
    keyword = keyword.strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(website_domain__icontains=keyword)
            | Q(contacts__email_normalized__icontains=keyword.lower())
        ).distinct()
    if grade:
        queryset = queryset.filter(grade=grade)
    if status:
        queryset = queryset.filter(status=status)
    if country_code:
        queryset = queryset.filter(country_code=country_code.upper())
    return queryset.order_by("-created_at")


def suppressions(*, keyword="", reason=""):
    queryset = Suppression.objects.all()
    keyword = keyword.strip().lower()
    if keyword:
        queryset = queryset.filter(Q(email__icontains=keyword) | Q(domain__icontains=keyword) | Q(detail__icontains=keyword))
    if reason:
        queryset = queryset.filter(reason=reason)
    return queryset.order_by("-created_at")


def outbound_messages(*, keyword="", status=""):
    queryset = OutboundMessage.objects.select_related("mailbox")
    keyword = keyword.strip()
    if keyword:
        queryset = queryset.filter(Q(to_address__icontains=keyword.lower()) | Q(subject__icontains=keyword))
    if status:
        queryset = queryset.filter(status=status)
    return queryset.order_by("-created_at")
