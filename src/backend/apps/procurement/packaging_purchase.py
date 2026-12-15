import hashlib
from collections import defaultdict
from contextlib import ExitStack

from django.db import transaction
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.boms.models import Bom, BomStatus
from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired, etag_for_instance
from apps.core.api.exceptions import Conflict
from apps.production_tasks.models import ProductionTask

from .group_selectors import purchase_groups_with_context
from .packaging_print_files import save_print_files
from .group_services import _confirm_orders_with_default_sheets, create_purchase_batch, create_purchase_group
from .models import PurchaseGroup, PurchaseGroupLine, PurchaseOrder, PurchaseOrderStatus, PurchaseScope, SupplierPurchaseSheet
from .purchase_sheet_services import publish_supplier_purchase_sheets
from .services import purchasable_task_statuses
from .tracking_hooks import defer_supplier_tracking, refresh_tracking_after_commit


def _with_task_number(error, task_number):
    detail = error.detail
    if isinstance(detail, dict):
        error.detail = {**detail, "production_task_number": [task_number]}
    else:
        error.detail = f"生产任务 {task_number}：{detail}"
    return error


def _sources_by_task(sources):
    by_task = defaultdict(list)
    for source in sources:
        by_task[source["production_task_id"]].append(source)
    return by_task


def _partition_packaging_sources(by_task, tasks):
    # 同一任务可以有旧需求和后来才确认的产品；旧需求直接续用，不能把已调整行重新从 BOM 合并。
    existing = {}
    groups = PurchaseGroup.objects.filter(
        production_task_id__in=tasks, purchase_scope=PurchaseScope.PACKAGING, archived_at__isnull=True,
        combined_into_sources__isnull=True,
    ).prefetch_related("bom_sources")
    for group in groups:
        memberships = [(row.product_line_id_snapshot, row.source_revision) for row in group.bom_sources.all()]
        if not memberships and group.product_line_id_snapshot:
            memberships.append((group.product_line_id_snapshot, group.source_revision))
        for product_id, revision in memberships:
            if product_id in existing:
                raise Conflict(f"生产任务 {tasks[group.production_task_id]} 的同一产品存在多份包材需求，请先核对。")
            existing[product_id] = (group.pk, revision)
    latest = {
        bom_id: (task_id, product_id) for bom_id, task_id, product_id, status, quantity, order_quantity in
        Bom.objects.filter(production_task_id__in=tasks, archived_at__isnull=True)
        .order_by("product_line_id", "-version_number", "-id").distinct("product_line_id")
        .values_list("id", "production_task_id", "product_line_id", "status", "order_quantity", "product_line__quantity")
        if status == BomStatus.VERIFIED and quantity == order_quantity
    }
    missing = defaultdict(list)
    group_ids = []
    for task_id, rows in by_task.items():
        for row in rows:
            product = latest.get(row["bom_id"])
            if not product or product[0] != task_id:
                raise Conflict(f"生产任务 {tasks[task_id]} 的产品 BOM 已变化，请重新读取已确认且数量一致的来源。")
            previous = existing.get(product[1])
            if previous is None:
                missing[task_id].append(row)
            elif previous[1] != row["source_revision"]:
                raise Conflict(f"生产任务 {tasks[task_id]} 的包材需求已变化，请重新读取。")
            else:
                group_ids.append(previous[0])
    return list(dict.fromkeys(group_ids)), missing


@transaction.atomic
@defer_supplier_tracking()
def _prepare_packaging_ids(sources, allowed_tasks, request):
    by_task = _sources_by_task(sources)
    tasks = dict(allowed_tasks.filter(pk__in=by_task).values_list("pk", "task_number"))
    if len(tasks) != len(by_task):
        raise NotFound("所选生产任务不存在或不在当前账号的跟进范围内。")
    if allowed_tasks.filter(pk__in=by_task).exclude(status__in=purchasable_task_statuses()).exists():
        raise Conflict("生产任务当前状态不允许办理包材采购。")
    group_ids, missing = _partition_packaging_sources(by_task, tasks)
    if not missing:
        return list(dict.fromkeys(group_ids))
    list(ProductionTask.objects.filter(pk__in=missing).order_by("pk").select_for_update())
    existing_ids, missing = _partition_packaging_sources(missing, {pk: tasks[pk] for pk in missing})
    group_ids.extend(existing_ids)
    task_ids = allowed_tasks.values_list("pk", flat=True)
    for task_id, rows in missing.items():
        try:
            group = create_purchase_group(
                validated_data={"production_task_id": task_id, "sources": rows},
                allowed_task_ids=task_ids, actor_employee=request.employee, request=request,
                purchase_scope=PurchaseScope.PACKAGING,
            )
        except APIException as error:
            raise _with_task_number(error, tasks[task_id])
        group_ids.append(group.pk)
    refresh_tracking_after_commit(missing)
    return list(dict.fromkeys(group_ids))


def prepare_packaging_groups(sources, allowed_tasks, request):
    group_ids = _prepare_packaging_ids(sources, allowed_tasks, request)
    return purchase_groups_with_context(PurchaseGroup.objects.filter(pk__in=group_ids), include_print_files=True).order_by(
        "production_task_number_snapshot", "pk",
    )


@transaction.atomic
def prepare_packaging_page(*, allowed_groups, allowed_tasks, data, request):
    group_ids = list(data["group_ids"])
    group_ids.extend(_prepare_packaging_ids(data["sources"], allowed_tasks, request))
    group_ids = list(dict.fromkeys(group_ids))
    if len(group_ids) > 100:
        raise ValidationError({"group_ids": "单次填写最多选择 100 个采购需求。"})
    return get_packaging_page(allowed_groups, group_ids, data["batch_session_id"])


def packaging_page_etag(groups):
    versions = "".join(sorted(etag_for_instance(group) for group in groups))
    return f'"{hashlib.sha256(versions.encode()).hexdigest()}"'


def get_packaging_page(allowed_groups, group_ids, batch_session_id):
    session = PurchaseOrder.objects.filter(batch_session_id=batch_session_id)
    if group_ids is None:
        group_ids = list(session.order_by().values_list("purchase_group_id", flat=True).distinct())
        if not group_ids:
            raise NotFound("没有可继续办理的包材采购批次。")
    groups = list(purchase_groups_with_context(allowed_groups.filter(pk__in=group_ids), include_print_files=True).order_by(
        "production_task_number_snapshot", "pk",
    ))
    if len(groups) != len(group_ids):
        raise NotFound("所选包材采购需求不存在或不在当前账号的跟进范围内。")
    if session.exclude(purchase_group_id__in=group_ids).exists():
        raise Conflict("本批包含其他采购需求，请返回原填写页面继续办理。")
    return groups


def process_packaging_page(*, allowed_groups, allowed_task_ids, data, request, confirm, print_files=None):
    with ExitStack() as rollback:
        with transaction.atomic(), defer_supplier_tracking():
            groups = _write_packaging_page(allowed_groups, allowed_task_ids, data, request, confirm, print_files, rollback)
        rollback.pop_all()
        return groups


def _write_packaging_page(allowed_groups, allowed_task_ids, data, request, confirm, print_files, rollback):
    group_ids = data["group_ids"]
    session_id = data["batch_session_id"]
    batch = data.get("batch")
    task_ids = allowed_groups.filter(pk__in=group_ids).order_by().values("production_task_id")
    list(ProductionTask.objects.filter(pk__in=task_ids).order_by("pk").select_for_update())
    groups = list(allowed_groups.filter(pk__in=group_ids).order_by("pk").select_for_update())
    if len(groups) != len(group_ids):
        raise NotFound("所选包材采购需求不存在或不在当前账号的跟进范围内。")
    session = PurchaseOrder.objects.filter(batch_session_id=session_id)
    if session.exclude(purchase_group_id__in=group_ids).exists():
        raise Conflict("本批包含其他采购需求，请返回原填写页面继续办理。")
    orders = session.filter(archived_at__isnull=True)
    drafts = orders.filter(status=PurchaseOrderStatus.DRAFT)
    already_confirmed = orders.exclude(status=PurchaseOrderStatus.DRAFT).exists()
    rows_by_group = defaultdict(list)
    if batch:
        rows = batch["lines"]
        line_groups = dict(PurchaseGroupLine.objects.filter(
            purchase_group_id__in=group_ids,
            pk__in=[row["purchase_group_line_id"] for row in rows],
        ).values_list("pk", "purchase_group_id"))
        for row in rows:
            group_id = line_groups.get(row["purchase_group_line_id"])
            if group_id is None:
                raise ValidationError({"lines": "采购明细必须属于本页选中的包材采购需求。"})
            rows_by_group[group_id].append(row)
    repeated = bool(batch) and set(rows_by_group) == set(orders.filter(
        batch_request_id=batch["request_id"],
    ).values_list("purchase_group_id", flat=True))
    expected = request.headers.get("If-Match")
    if not expected:
        raise PreconditionRequired()
    if not repeated and not (confirm and already_confirmed and not batch and not drafts.exists()):
        if expected != packaging_page_etag(groups):
            raise PreconditionFailed()
        if already_confirmed:
            raise Conflict("本批已确认，请从采购需求重新新增批次。")
    confirmed_tasks = []
    for group in groups:
        rows = rows_by_group[group.pk]
        if rows:
            try:
                order, created = create_purchase_batch(
                    group_id=group.pk,
                    validated_data={**batch, "lines": rows, "batch_session_id": session_id},
                    allowed_task_ids=allowed_task_ids, actor_employee=request.employee, request=request,
                    group_version_checked=True,
                )
                if created and print_files:
                    save_print_files(order, print_files, request.employee, rollback)
            except APIException as error:
                raise _with_task_number(error, group.production_task_number_snapshot)
        if confirm:
            pending = list(drafts.filter(purchase_group=group).order_by("pk").values_list("pk", flat=True))
            if pending:
                try:
                    _confirm_orders_with_default_sheets(pending, allowed_task_ids, request.employee, request)
                    if data["publish_sheets"]:
                        sheet_ids = SupplierPurchaseSheet.objects.filter(
                            purchase_order_id__in=pending, is_current=True, archived_at__isnull=True,
                        ).values_list("pk", flat=True)
                        publish_supplier_purchase_sheets(
                            sheet_ids=sheet_ids, allowed_task_ids=allowed_task_ids,
                            actor_employee=request.employee, request=request,
                        )
                except APIException as error:
                    raise _with_task_number(error, group.production_task_number_snapshot)
                group.save(update_fields=["updated_at"])
                confirmed_tasks.append(group.production_task_id)
    if confirm and not orders.exclude(status=PurchaseOrderStatus.DRAFT).exists():
        raise Conflict("本批暂无待确认采购。")
    refresh_tracking_after_commit(confirmed_tasks)
    return get_packaging_page(allowed_groups, group_ids, session_id)
