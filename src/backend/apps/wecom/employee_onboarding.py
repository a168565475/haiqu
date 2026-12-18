"""企微建档时在同一事务内补部门、初始化车间。已有安排由主任维护。"""
from django.utils import timezone

from apps.core.audit import write_audit_log
from apps.organizations.models import EmployeeOrganizationAssignment
from apps.workshop_config.models import RecordStatus, Workshop


# ERP 中多个企微部门同属生产部，只有已确认映射的具体车间能决定上岗地点。
WORKSHOP_DEFAULTS = {
    "金工车间": ("金工车间", "金工"),
    "装配车间": ("装配车间", "装配"),
    "缝纫车间": ("车缝车间", "缝纫"),
    "车缝车间": ("车缝车间", "缝纫"),
}


def assign_mapped_departments(employee, plan, actor_employee=None):
    if plan["status"] != "READY":
        return 0
    now = timezone.now()
    for assignment in plan["assignments"]:
        EmployeeOrganizationAssignment.objects.create(
            employee=employee,
            organization_unit_id=assignment["department_id"],
            is_primary=assignment["is_primary"],
            effective_from=now,
            assigned_by_employee=actor_employee,
        )
    return len(plan["assignments"])


def assign_initial_workshop(employee, member, mappings, plan, *, actor_employee=None, request=None):
    """只在新员工的部门归属实际落库后调用，不为上岗创建账号、角色或主管权限。"""
    if plan["status"] != "READY" or employee.workshop_id or employee.workshop_position:
        return
    assigned = {item["department_id"] for item in plan["assignments"]}
    workshops = {
        WORKSHOP_DEFAULTS[row["wecom_department_name"]]
        for row in mappings["mappings"]
        if row["wecom_department_id"] in member["department"]
        and row["organization_unit_id"] in assigned
        and row["organization_code"] == "DEPT_PRODUCTION"
        and row["wecom_department_name"] in WORKSHOP_DEFAULTS
    }
    if len(workshops) != 1:
        return
    name, fallback = workshops.pop()
    workshop = Workshop.objects.filter(name=name, status=RecordStatus.ACTIVE).first()
    if workshop is None:
        return
    employee.workshop = workshop
    employee.workshop_position = (member.get("position") or "").strip()[:100] or fallback
    employee.save(update_fields=["workshop", "workshop_position", "updated_at"])
    write_audit_log(
        object_type="EMPLOYEE_WORKSHOP", object_id=employee.pk, action="WECOM_ONBOARDING",
        actor_employee=actor_employee, request=request,
        after_data={"workshop_id": str(workshop.pk), "workshop_position": employee.workshop_position,
                    "workshop_status": employee.workshop_status, "workshop_is_supervisor": employee.workshop_is_supervisor},
    )
