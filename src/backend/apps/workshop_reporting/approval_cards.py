"""手机上批工价要看的：等我批的（一行一份）、一份工价。

谁能批、轮到谁是 approval.py 那一套；数是工价方案页那一套。这里只挑出手机要的，把字拼好。
"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.access_control.module_policy import has_permission
from apps.core.api.concurrency import etag_for_instance
from apps.workshop_config.models import PlanCategory

from .api.serializers import wage_scheme_data
from .approval import APPROVE, deciding_statuses, waiting_for
from .models import WageScheme, WageSchemeAction, WageSchemeEvent, WageSchemeStatus
from .selectors import accessible_wage_schemes, allowed_workshop_ids, wage_schemes_with_context
from .task_wages import one_per_order, task_wage_data


VIEW = "workshop_reporting.view_wagescheme"
INBOX_ROWS = 200
STANDING = {
    WageSchemeStatus.PENDING_APPROVAL: "等厂长批准", WageSchemeStatus.PENDING_FINAL: "等总经理批准",
    WageSchemeStatus.APPROVED: "已批准", WageSchemeStatus.RETURNED: "已退回", WageSchemeStatus.SUPERSEDED: "已被替代",
}
# 记录里只写送审以来的几步，建单、改单不写
STEPS = {
    WageSchemeAction.SUBMITTED: "提交", WageSchemeAction.FORWARDED: "批准", WageSchemeAction.APPROVED: "批准",
    WageSchemeAction.RETURNED: "退回", WageSchemeAction.WITHDRAWN: "撤回",
}
PART_CATEGORIES = {PlanCategory.METAL, PlanCategory.CUTTING, PlanCategory.SEWING}  # 这几类按部位、管件定价，其余按整件


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _price(value) -> str:
    """单价、做一件的钱：去掉多余的 0，至少两位小数。"""
    whole, _, cents = _plain(Decimal(value)).partition(".")
    return f"{whole}.{cents.ljust(2, '0')}"


def _day(moment) -> str:
    return str(timezone.localtime(moment).date())


def _submission(scheme) -> dict:
    """最近一次交上来的人和日期。"""
    submitted = [event for event in scheme.events.all() if event.action == WageSchemeAction.SUBMITTED]
    last = max(submitted, key=lambda event: (event.scheme_revision, event.created_at, event.pk), default=None)
    who, when = (last.actor_employee, last.created_at) if last else (scheme.created_by_employee, scheme.created_at)
    return {"submitted_by": who.display_name, "submitted_on": _day(when)}


def takes_turns(request) -> bool:
    """有没有哪一级轮得到他批：厂长、指定的终审人、超级管理员。现在有没有等着的另说。"""
    if not has_permission(request, VIEW) or not deciding_statuses(request):
        return False
    workshops = allowed_workshop_ids(request, permission=APPROVE)
    return workshops is None or workshops.exists()


def waiting_schemes(request):
    """等这个人批的，几款一起定价的算一份。批准那一步不让他办的不算。"""
    schemes = one_per_order(accessible_wage_schemes(request, permission=VIEW).filter(waiting_for(request)))
    workshops = allowed_workshop_ids(request, permission=APPROVE)
    return schemes if workshops is None else schemes.filter(workshop_id__in=workshops)


def _whole_orders(schemes) -> dict:
    """{整单那一份: 一起定价的各款}，按款色的行号排；一次查齐。"""
    versions = defaultdict(list)
    groups = [scheme.pk for scheme in schemes if scheme.task_group_id]
    if groups:
        for version in wage_schemes_with_context(WageScheme.objects.filter(task_column__group_id__in=groups)).order_by(
                "product_line__line_number", "pk"):
            versions[version.task_group_id].append(version)
    return versions


def _per_piece_total(versions) -> Decimal:
    """各道工序做一件的钱加起来；几款共用的一道只算一次，口径同 task_wage_data。"""
    jobs = {}
    for version in versions:
        for line in version.lines.all():
            jobs.setdefault(line.task_line_number if version.task_group_id else line.pk, line)
    return sum((line.declared_price for line in jobs.values() if line.status == "ACTIVE"), Decimal(0))


def approval_inbox(request, limit: int = INBOX_ROWS) -> dict:
    """等这个人批的，交得早的在上面。"""
    waiting = waiting_schemes(request)
    submitted = WageSchemeEvent.objects.filter(scheme_id=OuterRef("pk"), action=WageSchemeAction.SUBMITTED).order_by("-created_at")
    schemes = list(wage_schemes_with_context(waiting).annotate(submitted_at=Subquery(submitted.values("created_at")[:1]))
                   .order_by("submitted_at", "pk")[:limit])
    together = _whole_orders(schemes)
    rows = []
    for scheme in schemes:
        versions = together.get(scheme.pk) or [scheme]
        rows.append({
            "id": str(scheme.pk), "product_name": "、".join(dict.fromkeys(version.product_name_snapshot for version in versions)),
            "workshop_name": scheme.workshop.name, "task_number": scheme.product_line.production_task.task_number,
            **_submission(scheme), "per_piece_total": _price(_per_piece_total(versions)), "is_change": bool(scheme.parent_scheme_id)})
    return {"count": waiting.count() if len(rows) == limit else len(rows), "rows": rows}


def _line(row, by_part: bool) -> dict:
    """一道工序。小字和企业微信那张审批页一样，做几次、以前多少另给。"""
    notes = (by_part and (row["display_label"] or row["display_name"]), row["production_description"], row["note"])
    previous = row["previous_price"]
    changed = previous is not None and Decimal(previous) != Decimal(row["declared_price"])
    return {"id": row["id"], "name": row["operation_name"], "note": " · ".join(filter(None, notes)),
            "price": _price(row["declared_price"]), "unit_price": _price(row["unit_price"]), "times": row["times_per_product"] or 1,
            "previous_price": _price(previous) if changed else None}


def _standing(scheme, data) -> str:
    """不轮到他时底下那一句。"""
    if data["can_decide"]:
        return ""
    if scheme.status == WageSchemeStatus.DRAFT:
        return "已撤回" if any(event.action == WageSchemeAction.WITHDRAWN for event in scheme.events.all()) else "还没交上去"
    return STANDING[scheme.status]


def approval_card(request, pk) -> dict:
    """一份工价。几款一起定价的，拿哪一款的编号来都是整单那一份。"""
    schemes = wage_schemes_with_context(accessible_wage_schemes(request, permission=VIEW))
    scheme = get_object_or_404(schemes, pk=pk)
    if scheme.task_group_id:
        scheme = get_object_or_404(schemes, pk=scheme.task_group_id)
        data = task_wage_data(scheme, request, metrics=False)
    else:
        data = wage_scheme_data(scheme, request=request)
    by_part = data["scope_craft"]["plan_category"] in PART_CATEGORIES
    total = data["estimated_total"]
    return {
        "id": data["id"], "etag": etag_for_instance(scheme), "can_decide": data["can_decide"], "standing": _standing(scheme, data),
        "product_name": data["product"]["name"], "workshop_name": data["workshop"]["name"],
        "task_number": data["production_task"]["task_number"], **_submission(scheme),
        "remark": data["remark"], "is_change": bool(data["parent_scheme"]),
        "lines": [_line(row, by_part) for row in data["lines"] if row["status"] == "ACTIVE"],
        "per_piece_total": _price(data["declared_total"]), "order_total": None if total is None else _plain(Decimal(total)),
        "events": [{"id": event["id"], "actor": event["actor"], "action": STEPS[event["action"]], "on": _day(event["created_at"]),
                    "comment": event["comment"]} for event in reversed(data["events"]) if event["action"] in STEPS]}
