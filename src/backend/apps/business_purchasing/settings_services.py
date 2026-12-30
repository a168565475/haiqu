"""购货单位、合同条款和负责人代号。"""
import re

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee

from .files import claim_file
from .lookup import find_or_404
from .models import BizApprover, BizPayment, BizReminderRule, BizReviewer, BuyerCompany, ContractTemplate, ContractTemplateVersion, PaymentStatus, StaffAlias
from .payment_terms import TERMS
from .permissions import PAYER_STEP
from .suppliers import clean_name

TEMPLATE_NAME = "购销合同"
CLAUSE_VARIABLES = {"交期", "付款方式", "包装"}
PACKING = "{包装}"
FOOTER_VARIABLES = {"寄回地址"}
REQUIRED_CLAUSES = {"goods": "供货说明", "delivery": "交货期限", "payment": "付款方式"}
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
VARIABLE = re.compile(r"\{([^{}]*)\}")


def current_template():
    template = ContractTemplate.objects.filter(name=TEMPLATE_NAME).first()
    return template and template.versions.filter(version_number=template.current_version_number).first()


def _check_variables(text, allowed, where):
    unknown = [name for name in VARIABLE.findall(text) if name not in allowed]
    if unknown:
        raise ValidationError(f"{where}里的 {{{unknown[0]}}} 不认识，能用的是：{'、'.join('{%s}' % name for name in sorted(allowed))}。")


def readable_text(value):
    """Office 里粘来的看不见的控制符会让 Excel 生成不了；竖排换行当普通换行。"""
    return CONTROL.sub("", value.replace("\x0b", "\n"))


def clean_clauses(clauses, *, draft=False):
    """订单上的条款可以留空，留空就不印这一条；模板里的不行。"""
    if not isinstance(clauses, list):
        raise ValidationError("合同条款格式不对。")
    result, seen = [], set()
    for row in clauses:
        if not isinstance(row, dict) or not all(isinstance(row.get(name), str) for name in ("key", "title", "body")):
            raise ValidationError("合同条款格式不对。")
        key, title, body = (readable_text(row[name]).strip() for name in ("key", "title", "body"))
        if not key or key in seen or not title:
            raise ValidationError("每条合同条款都要有标题，不能重复。")
        if key != "goods" and not body and not draft:
            raise ValidationError(f"“{title}”还没有写内容。")
        _check_variables(body, CLAUSE_VARIABLES, f"“{title}”")
        seen.add(key)
        clause = {"key": key, "title": title, "body": body}
        if PACKING in body:
            fill = row.get("fill") or ""
            if not isinstance(fill, str) or len(fill) > 1000:
                raise ValidationError("包装方式写得太长，或格式不对。")
            clause["fill"] = readable_text(fill).strip()
        result.append(clause)
    missing = [label for key, label in REQUIRED_CLAUSES.items() if key not in seen]
    if missing:
        raise ValidationError(f"缺少条款：{'、'.join(missing)}。")
    return result


def clean_content(content):
    if not isinstance(content, dict):
        raise ValidationError("合同条款格式不对。")

    def pair(value, label, allowed=frozenset()):
        if not isinstance(value, dict) or not all(isinstance(value.get(kind), str) and value[kind].strip() for kind in ("taxed", "untaxed")):
            raise ValidationError(f"“{label}”的含税和不含税两种写法都要填。")
        for kind in ("taxed", "untaxed"):
            _check_variables(value[kind], allowed, f"“{label}”")
            if missing := [name for name in allowed if f"{{{name}}}" not in value[kind]]:
                raise ValidationError(f"“{label}”里要有 {{{missing[0]}}}。")
        return {kind: value[kind].strip() for kind in ("taxed", "untaxed")}

    sentences, overridden = content.get("payment_sentences") or {}, content.get("overridden_sentences") or {}
    footer = content.get("footer") or ""
    if not isinstance(sentences, dict) or not isinstance(overridden, dict) or not isinstance(footer, str):
        raise ValidationError("合同条款格式不对。")
    _check_variables(footer, FOOTER_VARIABLES, "寄回说明")
    # 填哪种包装是每张单子自己的事，不存在条款里
    clauses = [{name: row[name] for name in ("key", "title", "body")} for row in clean_clauses(content.get("clauses"))]
    return {
        "clauses": clauses,
        "payment_sentences": {term.value: pair(sentences.get(term.value), term.label) for term in TERMS},
        "overridden_sentences": {timing: pair(overridden.get(timing), label, frozenset({"定金", "余款"}))
                                 for timing, label in (("ON_DELIVERY", "改过定金的现结"), ("MONTHLY", "改过定金的月结"))},
        "footer": footer.strip(),
    }


@transaction.atomic
def save_template(content, employee, request=None, base_version=None):
    """base_version 是页面打开时看到的第几版；别人先存过就不覆盖。"""
    content = clean_content(content)
    ContractTemplate.objects.get_or_create(name=TEMPLATE_NAME)
    template = ContractTemplate.objects.select_for_update().get(name=TEMPLATE_NAME)
    if base_version is not None and base_version != template.current_version_number:
        raise Conflict("别人刚改过合同条款，请刷新页面再改。")
    latest = template.versions.first()
    if latest and latest.content == content:
        return latest
    version = ContractTemplateVersion.objects.create(
        template=template, version_number=template.current_version_number + 1, content=content, created_by=employee)
    template.current_version_number = version.version_number
    template.save()
    write_audit_log(object_type="BIZ_CONTRACT_TEMPLATE", object_id=template.pk, action="UPDATE", actor_employee=employee,
                    after_data={"version_number": version.version_number}, request=request)
    return version


@transaction.atomic
def save_buyer(data, employee, request=None, pk=None):
    if pk:
        buyer = find_or_404(BuyerCompany.objects.select_for_update(), "家购货单位", pk=pk)
        require_matching_etag(request, buyer)
    else:
        buyer = BuyerCompany()
    data = dict(data)
    if "seal_id" in data:
        seal_id = data.pop("seal_id")
        if seal_id != buyer.seal_id:
            buyer.seal = claim_file(request, seal_id, "公章") if seal_id else None
    for name, value in data.items():
        setattr(buyer, name, clean_name(value) if name == "full_name" else value)
    if not buyer.full_name:
        raise ValidationError({"full_name": "请填写购货单位名称。"})
    try:
        with transaction.atomic():
            buyer.save()
    except IntegrityError as exc:
        raise ValidationError({"full_name": "这家购货单位已经有了。"}) from exc
    write_audit_log(object_type="BIZ_BUYER_COMPANY", object_id=buyer.pk, action="UPDATE" if pk else "CREATE",
                    actor_employee=employee, request=request,
                    after_data={"full_name": buyer.full_name, "is_disabled": buyer.is_disabled, "seal_id": buyer.seal_id})
    return buyer


@transaction.atomic
def save_aliases(rows, employee, request=None):
    """只动列出来的人：代号清空就是不用了；没列出来的可能是别人刚加的，不碰。"""
    wanted = {str(row["employee_id"]): row["alias"].strip() for row in rows}
    if Employee.objects.filter(pk__in=wanted).count() != len(wanted):
        raise ValidationError("有员工不存在，请刷新后重试。")
    StaffAlias.objects.filter(employee_id__in=[pk for pk, alias in wanted.items() if not alias]).delete()
    for employee_id, alias in wanted.items():
        if alias:
            StaffAlias.objects.update_or_create(employee_id=employee_id, defaults={"alias": alias})
    write_audit_log(object_type="BIZ_STAFF_ALIAS", object_id=employee.pk, action="UPDATE", actor_employee=employee,
                    after_data={"count": len(wanted)}, request=request)


def approval_names():
    """[[第一级的人], [第二级的人]] 和付款的人。"""
    steps, payers = {}, []
    for row in BizApprover.objects.order_by("step", "created_at"):
        (payers if row.step == PAYER_STEP else steps.setdefault(row.step, [])).append(str(row.employee_id))
    return {"steps": list(steps.values()), "payers": payers}


@transaction.atomic
def save_approvers(steps, payers, employee, request=None):
    """空着的一级不算。级数少了以后，正批到后面的回到最后一级，不会卡住。"""
    wanted = {PAYER_STEP: payers, **dict(enumerate([people for people in steps if people], 1))}
    everyone = {pk for people in wanted.values() for pk in people}
    known = {person.pk: person for person in Employee.objects.filter(pk__in=everyone, archived_at__isnull=True, status="ACTIVE")}
    if len(known) != len(everyone):
        raise ValidationError("有员工不存在或已停用，请刷新后重试。")
    BizApprover.objects.all().delete()
    for step, people in wanted.items():
        for pk in dict.fromkeys(people):
            BizApprover.objects.create(step=step, employee=known[pk])
    last = max(wanted)
    BizPayment.objects.filter(status=PaymentStatus.PENDING, channel="ERP", step__gt=max(last, 1)).update(step=max(last, 1), updated_at=timezone.now())
    write_audit_log(object_type="BIZ_APPROVER", object_id=employee.pk, action="UPDATE", actor_employee=employee, request=request,
                    after_data={str(step): [known[pk].display_name for pk in people] for step, people in wanted.items()})


def save_reviewers(employee_ids, employee, request=None):
    _save_names(BizReviewer, "BIZ_REVIEWER", employee_ids, employee, request)


@transaction.atomic
def _save_names(model, object_type, employee_ids, employee, request):
    people = list(Employee.objects.filter(pk__in=employee_ids, archived_at__isnull=True, status="ACTIVE"))
    if len(people) != len(set(employee_ids)):
        raise ValidationError("有员工不存在或已停用，请刷新后重试。")
    model.objects.exclude(employee__in=people).delete()
    for person in people:
        model.objects.get_or_create(employee=person)
    write_audit_log(object_type=object_type, object_id=employee.pk, action="UPDATE", actor_employee=employee, request=request,
                    after_data={"employees": sorted(person.display_name for person in people)})


@transaction.atomic
def save_reminder_rule(data, employee, request=None):
    rule = BizReminderRule.objects.select_for_update().first() or BizReminderRule()
    turned_on = data["enabled"] and not rule.enabled
    rule.enabled, rule.invoice_days = data["enabled"], data["invoice_days"]
    rule.delivery_days = sorted(set(data["delivery_days"]), reverse=True)
    if turned_on:  # 关了一阵再打开，从今天算起，不补关着那几天的
        rule.last_run_on = rule.previous_run_on = None
    rule.save()
    write_audit_log(object_type="BIZ_REMINDER_RULE", object_id=rule.pk, action="UPDATE", actor_employee=employee, request=request,
                    after_data={"enabled": rule.enabled, "delivery_days": rule.delivery_days, "invoice_days": rule.invoice_days})
    return rule
