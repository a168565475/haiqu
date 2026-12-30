from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404

from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.organizations.models import Employee
from apps.organizations.selectors import active_department_employees
from .models import SalesTeam, SalesTeamMembership
from .services import audit, require_manager


def active_employee(pk):
    return get_object_or_404(Employee.objects.select_for_update(no_key=True), pk=pk, status="ACTIVE", archived_at__isnull=True)


def snapshot(team):
    return {"code": team.code, "name": team.name, "manager_id": str(team.manager_id), "is_active": team.is_active,
            "member_ids": sorted(str(pk) for pk in team.memberships.values_list("employee_id", flat=True))}


@transaction.atomic
def create_team(request, data):
    require_manager(request)
    manager = active_employee(data["manager_id"])
    if not active_department_employees("DEPT_BUSINESS").filter(pk=manager.pk).exists():
        raise ValidationError({"manager_id": "请选择业务部的在职员工。"})
    try:
        with transaction.atomic():
            team = SalesTeam.objects.create(code=data["code"], name=data["name"], manager=manager)
    except IntegrityError as exc:
        raise Conflict("团队编号已存在。") from exc
    audit(request, team, "TEAM_CREATE", {}, snapshot(team), "ACCESS_TEAM")
    return team


@transaction.atomic
def update_team(request, pk, data):
    require_manager(request)
    team = get_object_or_404(SalesTeam.objects.select_for_update(), pk=pk)
    require_matching_etag(request, team)
    before = snapshot(team)
    if "manager_id" in data and data["manager_id"] != team.manager_id:
        _change_manager(team, data["manager_id"])
    for field in ("name", "is_active"):
        if field in data: setattr(team, field, data[field])
    team.save()
    audit(request, team, "TEAM_UPDATE", before, snapshot(team), "ACCESS_TEAM")
    return team


def _change_manager(team, manager_id):
    """换经理：团队成员的单子和客户跟着归新经理看，原来的经理不再看得到。"""
    manager = active_employee(manager_id)
    if not active_department_employees("DEPT_BUSINESS").filter(pk=manager.pk).exists():
        raise ValidationError({"manager_id": "请选择业务部的在职员工。"})
    membership = SalesTeamMembership.objects.select_related("team").filter(employee=manager).first()
    if membership and membership.team_id != team.pk:
        raise Conflict(f"{manager.display_name}现在是{membership.team.name}的成员，请先从那边移出。")
    if membership:  # 本团队的人升经理，不再算成员
        membership.delete()
    team.manager = manager


@transaction.atomic
def set_members(request, pk, employee_ids):
    """成员就是这些人：少了的移出，在别的团队的转过来。"""
    actor = require_manager(request)
    team = get_object_or_404(SalesTeam.objects.select_for_update(), pk=pk)
    require_matching_etag(request, team)
    if not team.is_active:
        raise Conflict("请先启用团队。")
    wanted, current = set(employee_ids), set(team.memberships.values_list("employee_id", flat=True))
    added = wanted - current
    if team.manager_id in added:
        raise ValidationError({"employee_ids": "客户经理不用加成成员。"})
    if active_department_employees("DEPT_BUSINESS").filter(pk__in=added).count() != len(added):
        raise ValidationError({"employee_ids": "只能添加业务部的在职员工。"})
    before = snapshot(team)
    leaving = SalesTeamMembership.objects.filter(employee_id__in=added).values("team_id")
    others = list(SalesTeam.objects.select_for_update().filter(pk__in=leaving).order_by("pk"))
    others_before = {other.pk: snapshot(other) for other in others}
    SalesTeamMembership.objects.filter(employee_id__in=added).delete()
    team.memberships.filter(employee_id__in=current - wanted).delete()
    SalesTeamMembership.objects.bulk_create([SalesTeamMembership(team=team, employee_id=pk, created_by_employee=actor) for pk in added])
    for other in others:
        other.save(update_fields=["updated_at"])
        audit(request, other, "TEAM_MEMBERS_SET", others_before[other.pk], snapshot(other), "ACCESS_TEAM")
    team.save(update_fields=["updated_at"])
    audit(request, team, "TEAM_MEMBERS_SET", before, snapshot(team), "ACCESS_TEAM")
    return team


@transaction.atomic
def add_members(request, pk, employee_ids):
    actor = require_manager(request)
    team = get_object_or_404(SalesTeam.objects.select_for_update(), pk=pk)
    require_matching_etag(request, team)
    if not team.is_active:
        raise Conflict("请先启用团队。")
    if not employee_ids or len(employee_ids) != len(set(employee_ids)):
        raise ValidationError({"employee_ids": "请选择不重复的员工。"})
    employees = list(Employee.objects.select_for_update(no_key=True).filter(pk__in=employee_ids, status="ACTIVE", archived_at__isnull=True).order_by("id"))
    if len(employees) != len(employee_ids):
        raise ValidationError({"employee_ids": "存在无效员工。"})
    if active_department_employees("DEPT_BUSINESS").filter(pk__in=employee_ids).count() != len(employee_ids):
        raise ValidationError({"employee_ids": "只能添加业务部的在职员工。"})
    if SalesTeamMembership.objects.filter(employee_id__in=employee_ids).exists():
        raise Conflict("包含已分组员工；本次不支持成员换团队。")
    before = snapshot(team)
    try:
        with transaction.atomic():
            SalesTeamMembership.objects.bulk_create([SalesTeamMembership(team=team, employee=e, created_by_employee=actor) for e in employees])
    except IntegrityError as exc:
        raise Conflict("员工刚刚被加入其他团队，请刷新后重试。") from exc
    team.save(update_fields=["updated_at"])
    audit(request, team, "TEAM_MEMBERS_ADD", before, snapshot(team), "ACCESS_TEAM")
    return team
