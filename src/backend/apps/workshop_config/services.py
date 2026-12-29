from types import SimpleNamespace
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.access_control.resource_scopes import require_workshop
from apps.access_control.sales_policy import has_permission
from apps.core.api.concurrency import require_matching_etag
from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.organizations.models import Employee

from .models import Craft, Operation, RecordStatus, Workshop, WorkshopRosterEntry
from .selectors import employee_role_workshop, employee_workshop_ids, production_people, roster_hidden


class ActiveChildrenConflict(Conflict):
    api_error_code = "ACTIVE_CHILDREN_EXIST"

    def __init__(self, message, *, blockers):
        self.error_meta = {"blockers": blockers}
        super().__init__(message)


@transaction.atomic
def delete_operation(*, operation_id, actor_employee, request):
    operation = get_object_or_404(Operation.objects.select_for_update(), pk=operation_id)
    require_workshop(request, "workshop_config.change_operation", operation.craft.workshop_id)
    require_matching_etag(request, operation)
    before = _snapshot(operation)
    try:
        operation.delete()
    except ProtectedError as exc:
        raise Conflict("工序已被工价或报工资料引用，不能删除。") from exc
    write_audit_log(object_type="WORKSHOP_OPERATION", object_id=operation_id, action="DELETED",
                    actor_employee=actor_employee, before_data=before, request=request)


def _next_operation_number():
    while True:
        candidate = f"OP-{uuid4().hex[:20].upper()}"
        if not Operation.objects.filter(operation_number=candidate).exists():
            return candidate


def _snapshot(instance):
    if isinstance(instance, Workshop):
        return {"name": instance.name, "status": instance.status}
    if isinstance(instance, Craft):
        return {
            "craft_type": instance.craft_type,
            "workshop_id": str(instance.workshop_id) if instance.workshop_id else None,
            "name": instance.name,
            "plan_category": instance.plan_category,
            "outsourcing_code": instance.outsourcing_code,
            "status": instance.status,
        }
    if isinstance(instance, Operation):
        return {
            "operation_number": instance.operation_number,
            "product_name": instance.product_name,
            "craft_id": str(instance.craft_id),
            "name": instance.name,
            "status": instance.status,
            "unit_price": str(instance.unit_price) if instance.unit_price is not None else None,
            "times_per_product": instance.times_per_product,
        }
    raise TypeError("不支持的车间配置类型。")


def _object_type(instance):
    return {
        Workshop: "WORKSHOP",
        Craft: "WORKSHOP_CRAFT",
        Operation: "WORKSHOP_OPERATION",
    }[type(instance)]


def _save_new_config(*, model_class, validated_data, actor_employee, request):
    if model_class is Operation and not validated_data.get("operation_number"):
        validated_data = {**validated_data, "operation_number": _next_operation_number()}
    instance = model_class(
        created_by_employee=actor_employee,
        updated_by_employee=actor_employee,
        **validated_data,
    )
    instance.full_clean()
    instance.save()
    write_audit_log(
        object_type=_object_type(instance),
        object_id=instance.pk,
        action="CREATED",
        actor_employee=actor_employee,
        after_data=_snapshot(instance),
        request=request,
    )
    return instance


@transaction.atomic
def create_config(*, model_class, validated_data, actor_employee, request=None):
    if model_class is Operation and request is not None:
        require_workshop(request, "workshop_config.add_operation", validated_data["craft"].workshop_id)
    return _save_new_config(
        model_class=model_class, validated_data=validated_data, actor_employee=actor_employee, request=request,
    )


@transaction.atomic
def copy_operation_scheme(*, craft, source_name, target_name, actor_employee, request):
    if not has_permission(request, "workshop_config.view_operation"):
        raise PermissionDenied("当前账号无权查看工序方案。")
    craft = Craft.objects.select_for_update().get(pk=craft.pk)
    require_workshop(request, "workshop_config.view_operation", craft.workshop_id)
    require_workshop(request, "workshop_config.add_operation", craft.workshop_id)
    if craft.status != RecordStatus.ACTIVE:
        raise Conflict("该工艺已停用，请刷新后重试。")
    operations = Operation.objects.filter(craft=craft)
    source_rows = list(operations.filter(product_name=source_name))
    if not source_rows:
        raise NotFound("原方案不存在。")
    if operations.filter(product_name=target_name).exists():
        raise Conflict("新方案名称已存在，请换一个名称。")

    for row in source_rows:
        _save_new_config(
            model_class=Operation,
            validated_data={
                "craft": craft, "product_name": target_name, "name": row.name,
                "reporting_unit_id": row.reporting_unit_id, "status": row.status, "line_order": row.line_order,
                "unit_price": row.unit_price, "times_per_product": row.times_per_product,
            },
            actor_employee=actor_employee,
            request=request,
        )
    return len(source_rows)


def _enforce_disable_gate(instance, validated_data):
    next_status = validated_data.get("status", instance.status)
    if instance.status == next_status or next_status != RecordStatus.INACTIVE:
        return
    if isinstance(instance, Workshop):
        active_employees = instance.production_employees.filter(workshop_status="ACTIVE").count()
        active_crafts = instance.crafts.filter(status=RecordStatus.ACTIVE).count()
        blockers = []
        if active_employees:
            blockers.append({"resource": "employees", "count": active_employees})
        if active_crafts:
            blockers.append({"resource": "crafts", "count": active_crafts})
        if blockers:
            raise ActiveChildrenConflict("车间仍有启用的员工或工艺，不能停用。", blockers=blockers)
    if isinstance(instance, Craft):
        active_operations = instance.operations.filter(status=RecordStatus.ACTIVE).count()
        if active_operations:
            raise ActiveChildrenConflict(
                "工艺仍有启用的工序，不能停用。",
                blockers=[{"resource": "operations", "count": active_operations}],
            )


@transaction.atomic
def update_config(*, model_class, instance_id, validated_data, actor_employee, request):
    instance = model_class.objects.select_for_update().get(pk=instance_id)
    require_matching_etag(request, instance)
    if isinstance(instance, Operation):
        permission = "workshop_config.change_operation"
        require_workshop(request, permission, instance.craft.workshop_id)
        if craft := validated_data.get("craft"):
            require_workshop(request, permission, craft.workshop_id)
    _enforce_disable_gate(instance, validated_data)
    before_data = _snapshot(instance)
    for field_name, value in validated_data.items():
        setattr(instance, field_name, value)
    instance.updated_by_employee = actor_employee
    instance.full_clean()
    instance.save()
    write_audit_log(
        object_type=_object_type(instance),
        object_id=instance.pk,
        action="UPDATED",
        actor_employee=actor_employee,
        before_data=before_data,
        after_data=_snapshot(instance),
        request=request,
    )
    return instance


@transaction.atomic
def update_employee_workshop(*, instance_id, validated_data, actor_employee, request):
    instance = Employee.objects.select_for_update().get(pk=instance_id)
    require_matching_etag(request, instance)
    if not production_people().filter(pk=instance.pk).exists():
        raise Conflict("员工已不属于生产部，请刷新列表。")
    # 请求入口的权限快照可能早于等待员工锁；保存时重新读取账号和有效授权。
    authorization_request = SimpleNamespace(user=get_user_model().objects.get(pk=request.user.pk))
    allowed_ids = employee_workshop_ids(authorization_request, "workshop_config.change_workshopemployee")
    role_workshop = employee_role_workshop(instance) if instance.workshop_id is None else None
    source_workshop = instance.workshop or role_workshop
    if allowed_ids is not None and (source_workshop is None or str(source_workshop.pk) not in allowed_ids):
        raise PermissionDenied("当前操作未授权该员工所在车间。")
    target = validated_data.get("workshop", instance.workshop)
    if target is not None and allowed_ids is not None and str(target.pk) not in allowed_ids:
        raise PermissionDenied("当前操作未授权目标车间。")
    if instance.workshop_id is None and role_workshop is not None and target is not None and target.pk != role_workshop.pk:
        raise ValidationError({"workshop": "该员工的角色已对应固定车间，不能改到其他车间。"})
    if target != instance.workshop and WorkshopRosterEntry.objects.filter(employee=instance, is_local=True).exists():
        raise ValidationError({"workshop": "这是本车间自己添加的人，不能换车间；不用时请直接移除。"})
    fields = ("workshop_id", "workshop_position", "workshop_is_supervisor", "workshop_status")
    before = {key: str(getattr(instance, key)) if key == "workshop_id" and getattr(instance, key) else getattr(instance, key) for key in fields}
    for key, value in validated_data.items():
        if key not in {"workshop", "workshop_position", "workshop_is_supervisor", "workshop_status"}:
            raise ValidationError({key: "此处只能调整车间专用字段。"})
        setattr(instance, key, value)
    if instance.workshop_id:
        if instance.workshop.status != RecordStatus.ACTIVE or not instance.workshop_position.strip():
            raise ValidationError({"workshop": "请选择启用的车间并填写岗位。"})
    elif instance.workshop_position or instance.workshop_is_supervisor:
        raise ValidationError({"workshop": "未安排车间时不能填写岗位或主管。"})
    instance.full_clean()
    instance.save(update_fields=["workshop", "workshop_position", "workshop_is_supervisor", "workshop_status", "updated_at"])
    if instance.workshop_id and str(instance.workshop_id) != before["workshop_id"]:
        # 重新安排到本车间的人要能看到，不受以前移除的影响。
        WorkshopRosterEntry.objects.filter(employee=instance, workshop_id=instance.workshop_id).update(hidden=False)
    after = {key: str(getattr(instance, key)) if key == "workshop_id" and getattr(instance, key) else getattr(instance, key) for key in fields}
    write_audit_log(object_type="EMPLOYEE_WORKSHOP", object_id=instance.pk, action="UPDATED",
                    actor_employee=actor_employee, before_data=before, after_data=after, request=request)
    return instance


def _require_editable_workshop(request, workshop_id):
    # 与修改车间安排相同，保存时重新读取账号和有效授权。
    fresh = SimpleNamespace(user=get_user_model().objects.get(pk=request.user.pk))
    allowed = employee_workshop_ids(fresh, "workshop_config.change_workshopemployee")
    if allowed is not None and str(workshop_id) not in allowed:
        raise PermissionDenied("当前操作未授权该车间。")


@transaction.atomic
def add_local_employee(*, workshop_id, name, actor_employee, request):
    """主任直接填姓名添加的人；不建企业微信、账号和部门归属，只在本车间出现。"""
    _require_editable_workshop(request, workshop_id)
    # 锁住车间，两人同时添加同一姓名时只会成功一个。
    workshop = Workshop.objects.select_for_update().filter(pk=workshop_id, status=RecordStatus.ACTIVE).first()
    if workshop is None:
        raise ValidationError({"workshop": "请选择启用的车间。"})
    people = production_people().filter(workshop=workshop)
    same = list(people.filter(display_name=name).annotate(is_hidden=roster_hidden()))
    if any(not person.is_hidden for person in same):
        raise ValidationError({"name": f"“{name}”已经在本车间名单里。同名的两个人请在姓名后加以区分。"})
    if same:
        raise ValidationError({"name": f"“{name}”之前被移除了，请到“已移除”里恢复。"})
    usual = people.exclude(workshop_position="").values("workshop_position").annotate(
        count=Count("pk")).order_by("-count", "workshop_position").first()
    employee = Employee.objects.create(
        employee_code=f"SHOP-{uuid4().hex[:12].upper()}", display_name=name, workshop=workshop,
        workshop_position=usual["workshop_position"] if usual else "操作工",
    )
    WorkshopRosterEntry.objects.create(workshop=workshop, employee=employee, is_local=True)
    write_audit_log(object_type="EMPLOYEE_WORKSHOP", object_id=employee.pk, action="LOCAL_ADDED",
                    actor_employee=actor_employee, request=request,
                    after_data={"workshop_id": str(workshop.pk), "name": name, "position": employee.workshop_position})
    return employee


@transaction.atomic
def set_roster_hidden(*, instance_id, hidden, actor_employee, request):
    """从本车间名单移除或恢复；重复操作结果相同，不改员工本身。"""
    employee = Employee.objects.select_for_update().get(pk=instance_id)
    if employee.workshop_id is None:
        raise ValidationError({"detail": "该员工还没有安排到车间。"})
    _require_editable_workshop(request, employee.workshop_id)
    entry, created = WorkshopRosterEntry.objects.get_or_create(workshop_id=employee.workshop_id, employee=employee)
    if entry.hidden != hidden:
        entry.hidden = hidden
        entry.save(update_fields=["hidden", "updated_at"])
        write_audit_log(object_type="EMPLOYEE_WORKSHOP", object_id=employee.pk,
                        action="ROSTER_HIDDEN" if hidden else "ROSTER_RESTORED",
                        actor_employee=actor_employee, request=request,
                        before_data={"hidden": not hidden}, after_data={"workshop_id": str(employee.workshop_id), "hidden": hidden})
    return employee
