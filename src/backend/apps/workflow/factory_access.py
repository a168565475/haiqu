"""工作安排独立于客户任务，按当前厂长权限、车间和实际收发人检查。"""
from types import SimpleNamespace

from django.conf import settings
from django.db.models import Q

from apps.access_control.module_policy import has_permission
from apps.access_control.selectors import current_assignments
from apps.organizations.models import Employee
from apps.organizations.selectors import active_role_employees
from apps.production_tasks.selectors import accessible_production_tasks
from apps.wecom.login_selectors import ACTIVE_BINDING, bindings_with_login_permission
from apps.workshop_reporting.selectors import allowed_workshop_ids
from .models import FACTORY_WORK_ORIGIN, FactoryWork

VIEW = 'production_tasks.view_productiontask'
MANAGE = 'production_tasks.change_productiontask'
REPORT = 'workshop_reporting.view_workreport'
# 无车间字段的生产协作岗仅供拥有全厂范围的厂长选择。
SUPPORT_ROLES = ('METAL_DIRECTOR', 'ASSEMBLY_DIRECTOR', 'SEWING_DIRECTOR', 'PMC', 'WAREHOUSE_KEEPER',
                 'OUTSOURCING', 'COATING_MATERIALS', 'PURCHASING', 'TECHNICAL', 'QUALITY')


def is_manager(request, *, write=False):
    if not settings.FACTORY_WORK_ENABLED:
        return False
    if getattr(request, 'factory_connection', None) == 'reader' and not settings.FACTORY_WORK_READER_ENABLED:
        return False
    employee = request.employee
    if (not employee or employee.archived_at or employee.status != 'ACTIVE'
            or not employee.user_id or employee.user_id != request.user.pk or not request.user.is_active):
        return False
    role = getattr(getattr(request, 'auth', None), 'role', None)
    if role and role.role_code != 'FACTORY_MANAGER':
        return False
    if not hasattr(request, '_factory_manager'):
        request._factory_manager = (
            current_assignments(employee).filter(role_profile__role_code='FACTORY_MANAGER').exists()
            and has_permission(request, VIEW) and has_permission(request, REPORT)
        )
    return request._factory_manager and (not write or has_permission(request, MANAGE))


def _workshops(request):
    return allowed_workshop_ids(request, for_work_reports=True, permission=REPORT)


def assignees(request):
    waiting = bindings_with_login_permission().filter(ACTIVE_BINDING, has_login_permission=False)
    employees = Employee.objects.filter(status='ACTIVE', archived_at=None, user__is_active=True,
                                        workshop_status='ACTIVE').exclude(pk=request.employee.pk).exclude(
                                            pk__in=waiting.values('employee_id'))
    workshops = _workshops(request)
    if workshops is not None:
        return employees.filter(workshop_id__in=workshops, workshop__status='ACTIVE')
    support = active_role_employees(*SUPPORT_ROLES)
    return employees.filter(Q(workshop__status='ACTIVE') | Q(workshop=None, pk__in=support))


def production_tasks(request):
    from apps.production_tasks.api.views import ProductionTaskViewSet
    from apps.production_tasks.dashboard import source_context
    with source_context(request, ProductionTaskViewSet):
        return accessible_production_tasks(request, VIEW).filter(archived_at=None)


def manager_work(request):
    if not is_manager(request):
        return FactoryWork.objects.none()
    rows = FactoryWork.objects.filter(task__created_by_employee=request.employee,
                                      task__origin_code=FACTORY_WORK_ORIGIN, task__archived_at=None)
    workshops = _workshops(request)
    if workshops is not None:
        rows = rows.filter(task__assignee_employee__workshop_id__in=workshops)
    return rows.filter(Q(production_task=None) | Q(production_task__in=production_tasks(request)))


def manager_context(employee):
    return SimpleNamespace(employee=employee, user=employee.user, parser_context={}, method='GET')


def can_deliver(work):
    manager = work.task.created_by_employee
    if not manager or not manager.user_id:
        return False
    context = manager_context(manager)
    return (is_manager(context) and manager_work(context).filter(pk=work.pk).exists()
            and assignees(context).filter(pk=work.task.assignee_employee_id).exists())


def personal_work(request):
    """员工只能看自己收到的安排。厂长可回查自己发出的安排，不能代人接单。"""
    if not settings.FACTORY_WORK_ENABLED:
        return FactoryWork.objects.none()
    received = FactoryWork.objects.filter(task__assignee_employee=request.employee, task__archived_at=None)
    managers = Employee.objects.filter(pk__in=received.values('task__created_by_employee_id'),
                                       user__is_active=True).select_related('user')
    visible = Q(task_id__in=manager_work(request))
    for manager in managers:
        context = manager_context(manager)
        if is_manager(context) and assignees(context).filter(pk=request.employee.pk).exists():
            visible |= Q(task_id__in=manager_work(context).filter(task__assignee_employee=request.employee))
    return FactoryWork.objects.filter(visible)
