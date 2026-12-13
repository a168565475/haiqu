"""获客模块写操作（事务与跨对象规则）。"""
from django.conf import settings as django_settings
from django.db import transaction
from django.utils import timezone as dj_timezone
from rest_framework.exceptions import ValidationError

from apps.mailer.models import Suppression, SuppressionReason

from . import templates as template_rules
from .models import LeadCompany, LeadContact, TemplateLetter, TemplateSet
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


# ── 开发信模板 ─────────────────────────────────────────
# 规则：未审定的模板可以改；审定后锁定，要改就「复制为新版本」。只有审定过的能启用，同时只启用一套。


def _locked_set(template_set_id) -> TemplateSet:
    return TemplateSet.objects.select_for_update().get(pk=template_set_id)


def _require_draft(template_set: TemplateSet):
    if template_set.approved_at:
        raise ValidationError({"detail": ["这套模板已审定，不能再改。要修改请「复制为新版本」。"]})


def _check_offsets(day_offsets):
    errors = template_rules.check_day_offsets(day_offsets)
    if errors:
        raise ValidationError({"day_offsets": errors})


@transaction.atomic
def create_template_set(*, data: dict) -> TemplateSet:
    version = data["version"].strip()
    if TemplateSet.objects.filter(version=version).exists():
        raise ValidationError({"version": [f"版本号 {version} 已存在。"]})
    _check_offsets(data["day_offsets"])
    return TemplateSet.objects.create(
        version=version, name=data["name"].strip(), day_offsets=data["day_offsets"], notes=data.get("notes", ""),
    )


@transaction.atomic
def update_template_set(*, template_set: TemplateSet, data: dict) -> TemplateSet:
    template_set = _locked_set(template_set.pk)
    _require_draft(template_set)
    if "day_offsets" in data:
        _check_offsets(data["day_offsets"])
        template_set.day_offsets = data["day_offsets"]
    for field in ("name", "notes"):
        if field in data:
            setattr(template_set, field, data[field].strip() if field == "name" else data[field])
    template_set.save()
    return template_set


@transaction.atomic
def save_template_letter(*, template_set: TemplateSet, data: dict) -> TemplateLetter:
    """新增或覆盖一封信（按 第几封 + 语言 + 版本 定位）。"""
    template_set = _locked_set(template_set.pk)
    _require_draft(template_set)
    language = data["language_code"].strip()
    if not template_rules.LANGUAGE_RE.match(language):
        raise ValidationError({"language_code": ["用 en、de、fr 这样的两位小写语言代码。"]})
    steps = len(template_set.day_offsets)
    if data["step_number"] > steps:
        raise ValidationError({"step_number": [f"这套模板只有 {steps} 封。"]})
    emphasis = template_rules.clean_emphasis(data.get("emphasis"))
    errors = template_rules.check_letter(subject=data["subject"], body=data["body"], variant=data["variant"], emphasis=emphasis)
    if errors:
        raise ValidationError({"body": errors})
    letter, _ = TemplateLetter.objects.update_or_create(
        template_set=template_set, step_number=data["step_number"], language_code=language, variant=data["variant"],
        defaults={"subject": data["subject"].strip(), "body": data["body"].strip("\n"), "emphasis": emphasis},
    )
    template_set.save(update_fields=["updated_at"])
    return letter


@transaction.atomic
def delete_template_letter(*, template_set: TemplateSet, letter_id) -> None:
    template_set = _locked_set(template_set.pk)
    _require_draft(template_set)
    deleted, _ = TemplateLetter.objects.filter(template_set=template_set, pk=letter_id).delete()
    if not deleted:
        raise ValidationError({"detail": ["这封信不存在。"]})
    template_set.save(update_fields=["updated_at"])


def _sample_blocked(template_set: TemplateSet) -> bool:
    return template_set.is_sample and django_settings.OUTREACH_ENVIRONMENT == "production"


@transaction.atomic
def approve_template_set(*, template_set: TemplateSet, actor_employee) -> TemplateSet:
    template_set = _locked_set(template_set.pk)
    _require_draft(template_set)
    if _sample_blocked(template_set):
        raise ValidationError({"detail": ["示例模板不能在正式环境审定。"]})
    issues = template_rules.check_template_set(template_set)
    if template_rules.has_errors(issues):
        raise ValidationError({"detail": ["还有问题没解决，不能审定："] + [i.message for i in issues if i.level == "error"][:10]})
    now = dj_timezone.now()
    template_set.approved_at, template_set.approved_by_employee = now, actor_employee
    template_set.save(update_fields=["approved_at", "approved_by_employee", "updated_at"])
    template_set.letters.update(approved_at=now, approved_by_employee=actor_employee)
    return template_set


@transaction.atomic
def activate_template_set(*, template_set: TemplateSet) -> TemplateSet:
    template_set = _locked_set(template_set.pk)
    if not template_set.approved_at:
        raise ValidationError({"detail": ["先审定才能启用。"]})
    if _sample_blocked(template_set):
        raise ValidationError({"detail": ["示例模板不能在正式环境启用。"]})
    TemplateSet.objects.select_for_update().filter(is_active=True).exclude(pk=template_set.pk).update(is_active=False)
    template_set.is_active = True
    template_set.save(update_fields=["is_active", "updated_at"])
    return template_set


@transaction.atomic
def deactivate_template_set(*, template_set: TemplateSet) -> TemplateSet:
    template_set = _locked_set(template_set.pk)
    template_set.is_active = False
    template_set.save(update_fields=["is_active", "updated_at"])
    return template_set


@transaction.atomic
def copy_template_set(*, template_set: TemplateSet, version: str, name: str = "") -> TemplateSet:
    version = version.strip()
    if TemplateSet.objects.filter(version=version).exists():
        raise ValidationError({"version": [f"版本号 {version} 已存在。"]})
    copy = TemplateSet.objects.create(
        version=version, name=(name or template_set.name).strip(), day_offsets=list(template_set.day_offsets),
        notes=template_set.notes, is_sample=template_set.is_sample,
    )
    TemplateLetter.objects.bulk_create([
        TemplateLetter(template_set=copy, step_number=l.step_number, language_code=l.language_code, variant=l.variant,
                       subject=l.subject, body=l.body, emphasis=l.emphasis)
        for l in template_set.letters.all()
    ])
    return copy
