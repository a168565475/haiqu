"""获客模块写操作（事务与跨对象规则）。"""
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.mailer.models import Suppression, SuppressionReason

from .models import LeadCompany, LeadContact
from .normalization import normalize_domain, normalize_email


@transaction.atomic
def create_lead_company(*, data: dict, actor_employee) -> LeadCompany:
    """新建线索公司，可同时建第一个联系人。官网域名在未归档公司中唯一。"""
    website_url = (data.get("website_url") or "").strip()
    domain = normalize_domain(website_url)
    if website_url and not domain:
        raise ValidationError({"website_url": ["无法从官网地址识别出域名。"]})
    if domain:
        clash = LeadCompany.objects.select_for_update().filter(website_domain=domain, archived_at__isnull=True).first()
        if clash:
            raise ValidationError({"website_url": [f"域名 {domain} 已属于公司「{clash.name}」。"]})

    contact_data = data.get("contact") or {}
    email = (contact_data.get("email") or "").strip()
    if email and not normalize_email(email):
        raise ValidationError({"contact": {"email": ["邮箱格式不正确。"]}})

    company = LeadCompany.objects.create(
        name=data["name"].strip(),
        website_url=website_url,
        country_code=(data.get("country_code") or "").upper(),
        company_type=data.get("company_type") or LeadCompany._meta.get_field("company_type").default,
        notes=data.get("notes", ""),
        owner_employee=actor_employee,
    )
    if email or (contact_data.get("full_name") or "").strip():
        LeadContact.objects.create(
            company=company,
            full_name=(contact_data.get("full_name") or "").strip(),
            title=(contact_data.get("title") or "").strip(),
            email=normalize_email(email) if email else "",
        )
    return company


@transaction.atomic
def add_suppression(*, email: str = "", domain: str = "", detail: str = "") -> Suppression:
    """人工加入禁止发送名单。邮箱和域名二选一。"""
    raw_email = (email or "").strip()
    normalized = normalize_email(raw_email) if raw_email else ""
    domain = (domain or "").strip().lower().lstrip("@")
    if raw_email and not normalized:
        raise ValidationError({"email": ["邮箱格式不正确。"]})
    if domain and not normalize_domain(domain):
        raise ValidationError({"domain": ["域名格式不正确。"]})
    if bool(normalized) == bool(domain):
        raise ValidationError({"detail": ["邮箱和域名必须且只能填写一项。"]})
    if normalized and Suppression.objects.filter(email=normalized).exists():
        raise ValidationError({"email": ["该邮箱已在禁止发送名单中。"]})
    if domain and Suppression.objects.filter(domain=normalize_domain(domain)).exists():
        raise ValidationError({"domain": ["该域名已在禁止发送名单中。"]})
    return Suppression.objects.create(
        email=normalized, domain=normalize_domain(domain) if domain else "",
        reason=SuppressionReason.MANUAL, detail=detail.strip()[:500],
    )
