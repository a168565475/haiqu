"""跟踪页面与后台通知共用真实账号的采购查看范围。"""
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.access_control import module_policy
from apps.access_control.sales_policy import access_for
from apps.access_control.selectors import effective_access
from apps.customers.models import CustomerAccount, CustomerAssignment, CustomerDataAccessGrant
from apps.organizations.models import Employee
from apps.production_tasks.models import ProductionTask
from .models import PurchaseScope
from .purchase_scope import PACKAGING_PERMISSION


VIEW_PERMISSION = 'procurement.view_purchaseorder'


def can_read_packaging_as_pmc(access):
    role_ids = {role['id'] for role in access['roles'] if role['code'] == 'PMC'}
    sources = access['actions'].get(VIEW_PERMISSION, {}).get('sources', [])
    return any(source.get('role_id') in role_ids and source.get('scope') in {'MODULE', 'ALL'} for source in sources)


def packaging_tracking_tasks(user, employee, access, *, manage=False):
    tasks = ProductionTask.objects.filter(archived_at__isnull=True)
    if not access['active']:
        return tasks.none()
    if access['is_superuser']:
        return tasks
    allowed = Q(pk__in=[])
    if PACKAGING_PERMISSION in access['actions'] or any(
            row['permission'] == PACKAGING_PERMISSION for row in access['legacy_sources']):
        allowed |= Q(followers=employee)
    if not manage and can_read_packaging_as_pmc(access) and (
            getattr(settings, 'MODULE_ACCESS_ENABLED', False) or user.has_perm(VIEW_PERMISSION)):
        return tasks
    return tasks.filter(allowed).distinct()


def _legacy_customers(user, employee, access):
    """沿用客户归属规则，不把其他业务的模块授权变成采购全量查看。"""
    now = timezone.now()
    period = Q(effective_from__lte=now) & (Q(effective_to__isnull=True) | Q(effective_to__gt=now))
    assignments = CustomerAssignment.objects.filter(period)
    grants = CustomerDataAccessGrant.objects.filter(period, employee=employee, revoked_at__isnull=True,
        permission__content_type__app_label='customers', permission__codename='view_customeraccount')
    legacy_ids = assignments.filter(employee=employee).values('customer_account_id')
    legacy_query = Q(pk__in=legacy_ids) | Q(pk__in=grants.values('customer_account_id'))
    if not getattr(settings, 'SALES_ACCESS_ENABLED', False):
        return CustomerAccount.objects.all() if user.has_perm('customers.view_all_customer') else CustomerAccount.objects.filter(legacy_query)
    code = 'customers.view_customeraccount'
    scopes = set(access['actions'].get(code, {}).get('scopes', []))
    if 'ALL' in scopes:
        return CustomerAccount.objects.all()
    owners = Q(pk__in=[])
    if 'OWN' in scopes:
        owners |= Q(pk=employee.pk)
    if 'TEAM' in scopes:
        from apps.access_control.models import SalesTeamMembership
        owners |= Q(pk__in=SalesTeamMembership.objects.filter(team__manager=employee,
            team__is_active=True).values('employee_id'))
    allowed = Q(pk__in=assignments.filter(assignment_role='PRIMARY_OWNER',
        employee__in=Employee.objects.filter(owners)).values('customer_account_id'))
    legacy = {row['permission'] for row in access['legacy_sources']}
    if code in legacy:
        if user.has_perm('customers.view_all_customer'):
            return CustomerAccount.objects.all()
        allowed |= legacy_query
    if scopes or code in legacy:
        allowed |= Q(pk__in=assignments.filter(employee=employee, assignment_role='COLLABORATOR').values('customer_account_id'))
        allowed |= Q(pk__in=grants.values('customer_account_id'))
    return CustomerAccount.objects.filter(allowed)


def _task_queryset(user, employee, permission, access):
    queryset = ProductionTask.objects.all()
    if not access['active']:
        return queryset.none()
    if access['is_superuser']:
        return queryset
    legacy = {row['permission'] for row in access['legacy_sources']}
    entry = access['actions'].get(permission, {})
    # 关闭模块开关不能把已配置的 FOLLOWED/WORKSHOP 投影变成旧的宽范围权限。
    scopes = set(entry.get('scopes', []))
    granted = bool(scopes or permission in legacy) if getattr(settings, 'MODULE_ACCESS_ENABLED', False) else user.has_perm(permission)
    if not granted:
        return queryset.none()
    if scopes & {'MODULE', 'ALL'}:
        return queryset
    has_legacy = permission in legacy or (not scopes and not getattr(settings, 'MODULE_ACCESS_ENABLED', False))
    allowed = Q(pk__in=[])
    if 'FOLLOWED' in scopes:
        allowed |= Q(followers=employee)
    workshop_ids = {identifier for source in entry.get('sources', []) if source.get('scope') == 'WORKSHOP'
                    for identifier in source.get('resource_ids', [])}
    if workshop_ids:
        allowed |= Q(production_schedules__record_status='ACTIVE', production_schedules__products__removed_at__isnull=True,
            production_schedules__products__crafts__removed_at__isnull=True,
            production_schedules__products__crafts__craft__workshop_id__in=workshop_ids)
    if has_legacy:
        if user.has_perm('production_tasks.view_all_productiontask'):
            return queryset
        allowed |= Q(customer_account_id__in=_legacy_customers(user, employee, access).values('id'))
        allowed |= Q(salesperson=employee) | Q(followers=employee) | Q(created_by_employee=employee)
    return queryset.filter(allowed).distinct()


def accessible_tracking_task_ids(request, permission=VIEW_PERMISSION):
    if not request.user.is_authenticated or not request.user.is_active:
        return ProductionTask.objects.none().values_list('pk', flat=True)
    employee = Employee.objects.filter(user_id=request.user.pk, status='ACTIVE', archived_at__isnull=True).first()
    if employee is None:
        return ProductionTask.objects.none().values_list('pk', flat=True)
    access = access_for(request)
    if permission == PACKAGING_PERMISSION:
        return packaging_tracking_tasks(request.user, employee, access, manage=True).order_by().values_list('pk', flat=True)
    return _task_queryset(request.user, employee, permission, access).order_by().values_list('pk', flat=True)


def accessible_packaging_tracking_task_ids(request):
    return packaging_tracking_tasks(request.user, request.employee, access_for(request)).order_by().values_list('pk', flat=True)


def tracking_task_scopes(request, selected=None):
    """本人能看的采购范围（普通、包材）和各自的生产任务；``selected`` 可以是一个范围或 ALL，不填按本人权限取默认。"""
    can_standard = module_policy.has_permission(request, VIEW_PERMISSION)
    can_packaging = module_policy.has_permission(request, PACKAGING_PERMISSION) or (
        can_standard and can_read_packaging_as_pmc(access_for(request)))
    selected = selected or (PurchaseScope.STANDARD if can_standard else PurchaseScope.PACKAGING)
    scopes = {}
    if can_standard and selected in (PurchaseScope.STANDARD, 'ALL'):
        scopes[PurchaseScope.STANDARD] = accessible_tracking_task_ids(request)
    if can_packaging and selected in (PurchaseScope.PACKAGING, 'ALL'):
        scopes[PurchaseScope.PACKAGING] = accessible_packaging_tracking_task_ids(request)
    if not scopes:
        raise PermissionDenied('当前账号无权查看所选采购范围。')
    return scopes


def employee_can_view_task(employee, task_id, *, packaging=False):
    current = Employee.objects.select_related('user').filter(pk=getattr(employee, 'pk', None), status='ACTIVE',
        archived_at__isnull=True, user__is_active=True).first()
    if current is None:
        return False
    access = effective_access(current.user)
    tasks = (packaging_tracking_tasks(current.user, current, access) if packaging
             else _task_queryset(current.user, current, VIEW_PERMISSION, access))
    return tasks.filter(pk=task_id).exists()
