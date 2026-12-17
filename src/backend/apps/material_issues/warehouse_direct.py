"""仓库从现行作业计划开单，直接发料只处理本事务新建的单据。"""
from collections import defaultdict
from uuid import uuid5

from django.db.models import F, Q
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access_control.module_policy import has_permission
from apps.access_control.resource_scopes import resource_ids
from apps.access_control.workshop_scopes import require_task_workshop
from apps.boms.models import Bom, BomLine
from apps.inventory.public_stock_cutover import stock_write_transaction
from apps.outsourcing.material_flow import lock_request
from apps.outsourcing.sewing_assignments import internal_sewing_products
from apps.procurement.models import PurchaseGroup, PurchaseScope
from apps.procurement.purchase_scope import packaging_bom_lines
from apps.production_scheduling.models import ProductionScheduleProductCraft
from apps.production_tasks.selectors import accessible_production_tasks
from apps.workshop_config.models import Workshop

from . import metal_task
from .models import MaterialIssue, MaterialIssueAction, MaterialIssueStatus
from .scopes import DIRECT_ISSUE_PERMISSION, PLAN_WORKSHOP_NAMES, TASK_CATEGORIES, WORKSHOP_MATERIAL_SECTION_CODES
from .services import (
    ELIGIBLE_TASK_STATUSES, MaterialIssueConflict, _lock_direct_issue_scope, _payload_hash,
    _post_issue_stock, confirm_issue, create_issue,
)

VIEW_PERMISSION = "material_issues.view_materialissue"


def _tasks(request):
    # 选择和写入均须同时具备领料查询和直接发料的范围。
    for permission in (VIEW_PERMISSION, DIRECT_ISSUE_PERMISSION):
        if not has_permission(request, permission):
            raise PermissionDenied("需要车间领料查看和仓库直接发料权限。")
    readable = accessible_production_tasks(request, VIEW_PERMISSION)
    return accessible_production_tasks(request, DIRECT_ISSUE_PERMISSION).filter(
        pk__in=readable.order_by().values("pk"), archived_at__isnull=True,
    )


def _choices(request, tasks):
    workshops = Workshop.objects.filter(status="ACTIVE", name__in=WORKSHOP_MATERIAL_SECTION_CODES)
    for permission in (VIEW_PERMISSION, DIRECT_ISSUE_PERMISSION):
        ids = resource_ids(request, permission, "WORKSHOP")
        if ids is not None:
            workshops = workshops.filter(pk__in=ids)
    workshop_ids = dict(workshops.values_list("name", "pk"))
    links = ProductionScheduleProductCraft.objects.filter(
        schedule_product__schedule__production_task_id__in=[task.pk for task in tasks],
        schedule_product__schedule__record_status="ACTIVE", schedule_product__removed_at__isnull=True,
        removed_at__isnull=True, craft_type_snapshot="INTERNAL", craft__workshop_id__in=workshop_ids.values(),
        plan_category__in=PLAN_WORKSHOP_NAMES,
    ).filter(~Q(plan_category="SEWING") | Q(schedule_product_id__in=internal_sewing_products().values("pk")))
    plans = defaultdict(dict)
    for task_id, category, workshop_id, plan_id, product_id in links.order_by().values_list(
        "schedule_product__schedule__production_task_id", "plan_category", "craft__workshop_id",
        "schedule_product_id", "schedule_product__product_line_id",
    ):
        if workshop_ids.get(PLAN_WORKSHOP_NAMES[category]) == workshop_id:
            plans[task_id, category][plan_id] = product_id

    # 未排厂内装配的任务，原来可以直接领的包材也从装配进入。只批量查来源，
    # 具体规格、额度和库存进入表单后再核算，不能给其他材料放开作业计划限制。
    assembly_id = workshop_ids.get(PLAN_WORKSHOP_NAMES["ASSEMBLY"])
    unplanned = [t.pk for t in tasks if assembly_id and (t.pk, "ASSEMBLY") not in plans]
    latest = Bom.objects.filter(production_task_id__in=unplanned, archived_at__isnull=True).order_by(
        "product_line_id", "-version_number", "-pk").distinct("product_line_id").values("pk")
    packaging = set(packaging_bom_lines(BomLine.objects.filter(
        Q(raw_values__purchase_required__isnull=True) | ~Q(raw_values__purchase_required=False),
        section__bom_id__in=latest, section__bom__status="VERIFIED",
        section__bom__order_quantity=F("section__bom__product_line__quantity"),
    )).values_list("section__bom__production_task_id", flat=True))
    packaging.update(PurchaseGroup.objects.filter(
        production_task_id__in=unplanned, purchase_scope=PurchaseScope.PACKAGING,
        archived_at__isnull=True, combined_into_sources__isnull=True,
    ).values_list("production_task_id", flat=True))
    choices = defaultdict(list)
    for task in tasks:
        for scope, category in TASK_CATEGORIES.items():
            members = plans.get((task.pk, category))
            if not members:
                continue
            choice = dict(plan_category=category, issue_scope=scope,
                          workshop_id=str(workshop_ids[PLAN_WORKSHOP_NAMES[category]]))
            # 与车间入口相同，金工单款按产品，其他作业由整单表单分摊至各款。
            if category == "METAL" and len(members) == 1:
                plan_id, product_id = next(iter(members.items()))
                choice.update(issue_scope="PRODUCT", schedule_product_id=str(plan_id), product_line_id=str(product_id))
            choices[task.pk].append(choice)
        if task.pk in packaging:
            choices[task.pk].append(dict(plan_category="ASSEMBLY", issue_scope="TASK_ASSEMBLY",
                                         workshop_id=str(assembly_id)))
    return choices


def direct_options(request, search):
    tasks = _tasks(request).filter(status__in=ELIGIBLE_TASK_STATUSES)
    if search:
        tasks = tasks.filter(Q(task_number__icontains=search) | Q(order_number__icontains=search))
    tasks = list(tasks.only("task_number", "order_number").order_by("-created_at", "-pk")[:100])
    choices = _choices(request, tasks)
    return [dict(id=str(task.pk), task_number=task.task_number, order_number=task.order_number,
                 choices=choices[task.pk]) for task in tasks if choices[task.pk]]


def _post_new(issue, actor, request_id):
    _lock_direct_issue_scope(issue.pk)
    return _post_issue_stock(issue, actor, request_id, _payload_hash({"issue_id": issue.pk, "request_id": request_id}))


@stock_write_transaction
def issue_directly(request, data):
    actor = request.employee
    task_id, workshop_id = data["production_task_id"], data["workshop_id"]
    tasks = _tasks(request)
    for permission in (VIEW_PERMISSION, DIRECT_ISSUE_PERMISSION):
        require_task_workshop(request, permission, task_id, workshop_id, owner_id=actor.pk)
    task = tasks.filter(pk=task_id).first()
    if not task:
        raise PermissionDenied("当前任务不存在或不在领料范围内。")
    key = data["client_request_id"]
    lock_request("warehouse_direct_issue", key)
    existing = MaterialIssue.objects.filter(client_request_id=key).first()
    if existing:
        if (existing.created_by_employee_id == actor.pk and existing.status == MaterialIssueStatus.ISSUED
                and existing.assembly_root_id is None and existing.production_task_id == task_id
                and existing.workshop_id == workshop_id
                and existing.assembly_batch.get("request_hash", existing.request_payload_hash) == _payload_hash(data)
                and existing.audit_events.filter(action=MaterialIssueAction.CREATED, snapshot__warehouse_direct=True).exists()):
            return existing
        raise MaterialIssueConflict("该提交标识已用于其他领料内容，请核对领料记录。")

    if task.status not in ELIGIBLE_TASK_STATUSES:
        raise ValidationError({"production_task_id": "当前任务不可领料。"})
    scope = data.get("issue_scope", "PRODUCT")
    choice = next((row for row in _choices(request, [task])[task.pk]
                   if row["issue_scope"] == scope and row["workshop_id"] == str(workshop_id)), None)
    if not choice or (scope == "PRODUCT" and (
        data["plan_category"] != choice["plan_category"] or str(data["product_line_id"]) != choice["product_line_id"]
        or str(data["schedule_product_id"]) != choice["schedule_product_id"]
    )):
        raise ValidationError({"issue_scope": "作业计划或领料范围已变化，请重新选择任务和作业。"})

    # 不接收已有单号，不提交审核，不产生待办。任一款扣库失败时连同整单一起回滚。
    confirm_id = uuid5(key, "warehouse-direct-issue")
    if scope not in TASK_CATEGORIES:
        issue = create_issue(validated_data=dict(data), actor_employee=actor, request=request, warehouse_direct=True)
        return _post_new(issue, actor, confirm_id)
    root = metal_task.save(data, request, warehouse_direct=True)
    members = list(metal_task.current_members(root))
    if not members:
        raise ValidationError({"lines": "请至少填写一项有效的领料数量。"})
    for member in members:
        updated = _post_new(member, actor, uuid5(confirm_id, str(member.pk)))
    return metal_task.finish_task_action(root, updated, actor, confirm_issue, confirm_id)
