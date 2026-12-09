from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

from rest_framework import serializers

from apps.inventory.stock_services import InventoryStockValidationError
from apps.production_tasks.selectors import production_task_product_image
from apps.sales_orders.presentation import specification_display

from ..material_flow import line_stock, line_flow_data, legacy_pending_stock, legacy_line_stock_quantities
from ..models import MaterialIssue, MaterialIssueAction, MaterialIssueStatus
from ..scopes import issue_plan_category


QUANTITY_SNAPSHOT_FIELDS = (
    "required_quantity",
    "internal_issued_quantity",
    "outsourcing_issued_quantity",
    "order_remaining",
    "available_stock",
    "max_issue_quantity",
)


def material_issue_product_data(product):
    image = production_task_product_image(product)
    return {
        "id": str(product.pk),
        "product_number": product.product_number_snapshot,
        "product_name": product.product_name_snapshot,
        "specification": product.specification_snapshot,
        "specification_display": specification_display(SimpleNamespace(
            specification_snapshot=product.specification_snapshot,
            color_snapshot=product.color_name_snapshot,
            material_snapshot=product.material_snapshot,
        )),
        "material": product.material_snapshot,
        "color": product.color_name_snapshot,
        "quantity": str(product.quantity),
        "unit": product.unit_name,
        "image_file_id": str(image.pk) if image else None,
    }


def _semi_material(line, source=None):
    public_identity = line.conversion_snapshot.get("public_identity", {})
    identity_snapshot = public_identity.get("identity_snapshot", {}) if isinstance(public_identity, dict) else {}
    material = identity_snapshot.get("material") if isinstance(identity_snapshot, dict) else None
    if material:
        return material
    source_identity = getattr(source, "identity_snapshot", {})
    if isinstance(source_identity, dict) and source_identity.get("material"):
        return source_identity["material"]
    bom_line = getattr(source, "bom_line", None)
    return getattr(bom_line, "material", "") or ""


class MaterialIssueBatchWriteSerializer(serializers.Serializer):
    inbound_line_id = serializers.UUIDField()
    requested_pieces = serializers.DecimalField(max_digits=14, decimal_places=0, min_value=1)


class MaterialIssueLineWriteSerializer(serializers.Serializer):
    requirement_id = serializers.UUIDField()
    source_kind = serializers.ChoiceField(choices=['STOCK', 'CUTTING_DIRECT'], required=False)
    batch_allocations = MaterialIssueBatchWriteSerializer(many=True, required=False, max_length=1000)
    requested_quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0001"))


class MaterialIssueWriteSerializer(serializers.Serializer):
    issue_scope = serializers.ChoiceField(choices=["PRODUCT", "TASK_PACKAGING"], required=False)
    client_request_id = serializers.UUIDField(required=False)
    schedule_product_id = serializers.UUIDField(required=False)
    plan_category = serializers.CharField(required=False, max_length=20)
    production_task_id = serializers.UUIDField(required=False, allow_null=True)
    product_line_id = serializers.UUIDField(required=False, allow_null=True)
    workshop_id = serializers.UUIDField(required=False, allow_null=True)
    recipient_workshop_employee_id = serializers.UUIDField(required=False, allow_null=True)
    issue_at = serializers.DateTimeField(required=False, allow_null=True)
    reference_set_count = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=2147483647,
        help_text="车缝、装配领料的参考套数。库存按明细申请数量审核和出库。",
    )
    remark = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = MaterialIssueLineWriteSerializer(many=True, required=False)

    def validate(self, attrs):
        if self.instance is None and "client_request_id" not in attrs:
            raise serializers.ValidationError({"client_request_id": "创建领料单必须提供提交标识。"})
        scope = attrs.get("issue_scope", self.instance.issue_scope if self.instance else "PRODUCT")
        if self.instance and scope != self.instance.issue_scope:
            raise serializers.ValidationError({"issue_scope": "已保存的领料单不能更改领料方式。"})
        if scope == "TASK_PACKAGING":
            if attrs.get("product_line_id") or any(attrs.get(key) is not None for key in ("schedule_product_id", "plan_category", "reference_set_count")):
                raise serializers.ValidationError({"issue_scope": "整单包材按生产任务和车间领取。"})
            for field in ("production_task_id", "workshop_id"):
                if not attrs.get(field, getattr(self.instance, field, None)):
                    raise serializers.ValidationError({field: "请选择生产任务和车间。"})
            return attrs
        if self.instance is None and "schedule_product_id" not in attrs:
            raise serializers.ValidationError({"schedule_product_id": "生产领料必须从作业计划发起。"})
        if self.instance is None and "plan_category" not in attrs:
            raise serializers.ValidationError({"plan_category": "生产领料必须携带作业计划类型。"})
        if attrs.get("reference_set_count") is not None:
            category = issue_plan_category(self.instance) if self.instance is not None else attrs["plan_category"]
            if category not in {"SEWING", "ASSEMBLY"}:
                raise serializers.ValidationError({"reference_set_count": "仅车缝和装配领料可填写参考套数。"})
        return attrs


class AssemblyProductSerializer(serializers.Serializer):
    revision = serializers.CharField(max_length=64)
    schedule_product_id = serializers.UUIDField()
    sets = serializers.IntegerField(min_value=1, max_value=2147483647)


class AssemblyTubeSerializer(serializers.Serializer):
    client_request_id = serializers.UUIDField()
    production_task_id = serializers.UUIDField()
    workshop_id = serializers.UUIDField()
    recipient_workshop_employee_id = serializers.UUIDField()
    issue_at = serializers.DateTimeField()
    remark = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    products = AssemblyProductSerializer(many=True, allow_empty=False)
    stock_keys = serializers.ListField(child=serializers.CharField(max_length=128), allow_empty=False)

    def validate(self, attrs):
        products = [p["schedule_product_id"] for p in attrs["products"]]
        if len(set(products)) != len(products) or len(set(attrs["stock_keys"])) != len(attrs["stock_keys"]):
            raise serializers.ValidationError("同一款或管件只能选择一次。")
        return attrs


class MaterialIssueReturnSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=2, max_length=1000, trim_whitespace=True)


class MaterialIssueConfirmSerializer(serializers.Serializer):
    request_id = serializers.UUIDField()


class MaterialIssueReadSerializer(serializers.Serializer):
    def to_representation(self, issue: MaterialIssue):
        result = self._one(issue)
        if not issue.assembly_batch:
            return result
        result["line_count"] = issue.assembly_batch["tube_count"]
        if not self.context.get("include_detail", True):
            return result
        from ..selectors import material_issues_with_context
        from ..return_limits import with_returned_quantity
        products = {p["issue_id"]: p["label"] for p in result["assembly_products"]}
        rows = []
        for member in [issue, *material_issues_with_context(issue.assembly_members.all())]:
            data = result if member == issue else self._one(member)
            if data.get("stock_quantities_unavailable"):
                result["stock_quantities_unavailable"] = True
            returned = dict(with_returned_quantity(member.lines.all()).values_list("id", "returned_issue_quantity")) if member.status == MaterialIssueStatus.ISSUED else {}
            for line in data["lines"]:
                qty = returned.get(UUID(line["id"])) or Decimal(0)
                rows.append({**line, "assembly_product_label": products[str(member.pk)], "returned_quantity": str(qty),
                             "net_issued_quantity": str(Decimal(line["issued_quantity"]) - qty) if line["issued_quantity"] is not None else None})
        result["lines"] = rows
        groups = {}
        for row in rows:
            key = row["conversion_snapshot"]["public_identity"]["identity_key"]
            item = groups.setdefault(key, {"stock_item_id": key, "name": row["material_name"], "specification": row["specification"],
                "color": row["color"], "requested_quantity": 0, "issued_quantity": 0, "returned_quantity": 0})
            for field in ("requested_quantity", "issued_quantity", "returned_quantity"):
                item[field] += int(Decimal(row[field] or 0))
        result["assembly_tubes"] = list(groups.values())
        result["reference_set_count"] = sum(p["sets"] for p in result["assembly_products"])
        return result

    def _one(self, issue):
        include_detail = self.context.get("include_detail", True)
        lines = []
        public_quantity_context = None
        stock_quantities_unavailable = False
        issued_snapshots = {}
        if include_detail and issue.status == MaterialIssueStatus.ISSUED:
            issued_event = next(
                (event for event in issue.audit_events.all() if event.action == MaterialIssueAction.ISSUED),
                None,
            )
            if issued_event:
                issued_snapshots = {
                    item["line_id"]: item
                    for item in issued_event.snapshot.get("issued_line_snapshots", [])
                    if item.get("line_id")
                }
        if include_detail:
            legacy_pending = None
            # 在已预加载的结果上排序，避免重新查询后丢失各明细的关联缓存。
            for line in sorted(issue.lines.all(), key=lambda item: (item.line_number, item.pk)):
                issued_snapshot = issued_snapshots.get(str(line.pk), {})
                if issue.stock_mode == "PUBLIC_V2" or issue.issue_scope == "TASK_PACKAGING":
                    from ..public_issue_services import public_issue_quantity_context, public_line_flow_data, public_line_quantities
                    if all(field in issued_snapshot for field in QUANTITY_SNAPSHOT_FIELDS):
                        quantities = {field: issued_snapshot[field] for field in QUANTITY_SNAPSHOT_FIELDS}
                        quantities["pending_issue_quantity"] = issued_snapshot.get("pending_issue_quantity", "0")
                        if 'direct_available_quantity' in issued_snapshot:
                            quantities['direct_available_quantity'] = issued_snapshot['direct_available_quantity']
                    else:
                        if public_quantity_context is None and not stock_quantities_unavailable:
                            try:
                                public_quantity_context = public_issue_quantity_context(
                                    issue, exclude_issue_id=issue.pk, lines=list(issue.lines.all()),
                                )
                            except InventoryStockValidationError as error:
                                if error.api_error_code != "PUBLIC_STOCK_IDENTITY_INVALID":
                                    raise
                                stock_quantities_unavailable = True
                        if stock_quantities_unavailable:
                            quantities = {field: issued_snapshot.get(field) for field in QUANTITY_SNAPSHOT_FIELDS}
                        else:
                            quantities = public_line_quantities(line, context=public_quantity_context, limit_to_order=False)
                    semi_requirement = line.semi_requirement if line.semi_requirement_id else None
                    flow = public_line_flow_data(line)
                    lines.append({
                        **flow, **quantities,
                        "id": str(line.pk), "line_number": line.line_number,
                        "stock_mode": issue.stock_mode,
                        "requirement_id": str(line.semi_requirement_id or line.requirement_id),
                        "line_type": line.line_type, "section_code": line.section_code_snapshot,
                        "raw_material_id": str(line.raw_material_id) if line.raw_material_id else None,
                        "material_catalog_id": str(line.material_catalog_id) if line.material_catalog_id else None,
                        "material_selection_snapshot": line.material_selection_snapshot,
                        "material_number": line.material_number_snapshot,
                        "material_name": line.material_name_snapshot,
                        "material": _semi_material(line, semi_requirement) if line.line_type == "SEMI" else "",
                         "bom_attributes": line.conversion_snapshot.get("bom_attributes", []),
                        "specification": line.specification_snapshot, "color": line.color_snapshot,
                        "unit": line.unit_snapshot, "requested_quantity": str(line.requested_quantity),
                        "issued_quantity": str(line.issued_quantity) if line.issued_quantity is not None else None,
                        "completed_craft": line.conversion_snapshot.get("completed_craft", semi_requirement.completed_craft.name if semi_requirement else ""),
                        "warehouse_zone": line.conversion_snapshot.get("warehouse_zone", ""),
                        "quality": "AVAILABLE",
                        **{field: issued_snapshot[field] for field in ("stock_before", "stock_after") if field in issued_snapshot},
                    })
                    continue
                if line.line_type == "SEMI":
                    balance = line.semi_finished_balance
                    stock = balance.quantity
                    if "max_issue_quantity" not in issued_snapshot and legacy_pending is None:
                        legacy_pending = legacy_pending_stock(list(issue.lines.all()), exclude_issue_id=issue.pk)
                    maximum = (issued_snapshot["max_issue_quantity"] if "max_issue_quantity" in issued_snapshot
                               else legacy_line_stock_quantities(line, pending=legacy_pending)["max_issue_quantity"])
                    lines.append(
                        {
                            **line_flow_data(line),
                            "id": str(line.pk),
                            "line_number": line.line_number,
                            "requirement_id": str(balance.pk),
                            "line_type": line.line_type,
                            "section_code": line.section_code_snapshot,
                            "raw_material_id": None,
                            "semi_finished_balance_id": str(balance.pk),
                            "material_number": line.material_number_snapshot,
                            "material_name": line.material_name_snapshot,
                            "material": _semi_material(line, balance),
                             "bom_attributes": line.conversion_snapshot.get("bom_attributes", []),
                            "specification": line.specification_snapshot,
                            "color": line.color_snapshot,
                            "unit": line.unit_snapshot,
                            "required_quantity": issued_snapshot.get("required_quantity", str(stock + (line.issued_quantity or Decimal("0")))),
                            "internal_issued_quantity": issued_snapshot.get("internal_issued_quantity", str(line.issued_quantity or Decimal("0"))),
                            "outsourcing_issued_quantity": issued_snapshot.get("outsourcing_issued_quantity", "0"),
                            "order_remaining": issued_snapshot.get("order_remaining", str(stock)),
                            "available_stock": issued_snapshot.get("available_stock", str(stock)),
                            "max_issue_quantity": maximum,
                            "requested_quantity": str(line.requested_quantity),
                            "issued_quantity": str(line.issued_quantity) if line.issued_quantity is not None else None,
                            "completed_craft": line.conversion_snapshot.get("completed_craft", balance.completed_craft.name),
                            "warehouse_zone": line.conversion_snapshot.get("warehouse_zone", f"{balance.zone.warehouse.warehouse_name} / {balance.zone.zone_name}"),
                            "quality": balance.quality,
                        }
                    )
                    continue
                if all(field in issued_snapshot for field in QUANTITY_SNAPSHOT_FIELDS):
                    quantities = {field: issued_snapshot[field] for field in QUANTITY_SNAPSHOT_FIELDS}
                else:
                    # 旧单缺快照时保留逐字段回退；完整已出库快照不再扫描当前库存。
                    requirement = line.requirement
                    remaining = (
                        requirement.required_quantity
                        - requirement.internal_issued_quantity
                        - requirement.outsourcing_issued_quantity
                    )
                    stock = line_stock(line)
                    if legacy_pending is None:
                        legacy_pending = legacy_pending_stock(list(issue.lines.all()), exclude_issue_id=issue.pk)
                    quantities = {
                        "required_quantity": issued_snapshot.get("required_quantity", str(requirement.required_quantity)),
                        "internal_issued_quantity": issued_snapshot.get("internal_issued_quantity", str(requirement.internal_issued_quantity)),
                        "outsourcing_issued_quantity": issued_snapshot.get("outsourcing_issued_quantity", str(requirement.outsourcing_issued_quantity)),
                        "order_remaining": issued_snapshot.get("order_remaining", str(max(remaining, Decimal("0")))),
                        "available_stock": issued_snapshot.get("available_stock", str(stock)),
                        "max_issue_quantity": issued_snapshot.get("max_issue_quantity",
                            legacy_line_stock_quantities(line, pending=legacy_pending)["max_issue_quantity"]),
                    }
                lines.append(
                    {
                        **line_flow_data(line),
                        "id": str(line.pk),
                        "line_number": line.line_number,
                        "requirement_id": str(line.requirement_id),
                        "line_type": line.line_type,
                        "section_code": line.section_code_snapshot,
                        "raw_material_id": str(line.raw_material_id),
                        "material_number": line.material_number_snapshot,
                        "material_name": line.material_name_snapshot,
                        "bom_attributes": line.conversion_snapshot.get("bom_attributes", []),
                        "specification": line.specification_snapshot,
                        "color": line.color_snapshot,
                        "unit": line.unit_snapshot,
                        **quantities,
                        "requested_quantity": str(line.requested_quantity),
                        "issued_quantity": str(line.issued_quantity) if line.issued_quantity is not None else None,
                    }
                )
        events = []
        header = {}
        if include_detail:
            history = sorted(issue.audit_events.all(), key=lambda item: (item.created_at, item.pk))
            created = next((event for event in history if event.action == MaterialIssueAction.CREATED), None)
            header["plan_category"] = (created.snapshot.get("plan_source") or {}).get("plan_category") if created else None
            # 参考套数随单据版本保存。旧客户端的局部编辑可能仅更新明细，显式清空则保留 null。
            header["reference_set_count"] = next(
                (event.snapshot["reference_set_count"] for event in reversed(history) if "reference_set_count" in event.snapshot),
                None,
            )
            events = [
                {
                    "id": str(event.pk),
                    "action": event.action,
                    "action_display": event.get_action_display(),
                    "issue_version": event.issue_version,
                    "actor": {"id": str(event.actor_employee_id), "name": event.actor_employee.display_name},
                    "reason": event.reason,
                    "created_at": event.created_at,
                }
                for event in history
            ]
        task = issue.production_task
        product = issue.product_line
        return {
            "id": str(issue.pk),
            "stock_mode": issue.stock_mode,
            "issue_scope": issue.issue_scope,
            "issue_number": issue.issue_number,
            **({"assembly_products": issue.assembly_batch["products"]} if issue.assembly_batch else {}),
            **({"assembly_root_id": str(issue.assembly_root_id)} if issue.assembly_root_id else {}),
            "status": issue.status,
            "status_display": issue.get_status_display(),
            "version": issue.version,
            "production_task": (
                {
                    "id": str(task.pk),
                    "task_number": task.task_number,
                    "order_number": task.order_number,
                    "customer_name": task.customer_account.account_name if task.customer_account_id else "",
                }
                if task
                else None
            ),
            "product": material_issue_product_data(product) if product else None,
            "workshop": (
                {"id": str(issue.workshop_id), "name": issue.workshop.name} if issue.workshop_id else None
            ),
            "recipient": (
                {
                    "id": str(issue.recipient_workshop_employee_id) if issue.recipient_workshop_employee_id else None,
                    "name": issue.recipient_name_snapshot,
                }
                if issue.recipient_workshop_employee_id or issue.recipient_name_snapshot
                else None
            ),
            "issue_at": issue.issue_at,
            **header,
            "remark": issue.remark,
            "source_revision_hash": issue.source_revision_hash,
            "line_count": len(lines) if include_detail else issue.lines.count(),
            "lines": lines,
            **({"stock_quantities_unavailable": True} if stock_quantities_unavailable else {}),
            "audit_events": events,
            "created_by": {"id": str(issue.created_by_employee_id), "name": issue.created_by_employee.display_name},
            "submitted_at": issue.submitted_at,
            "issued_at": issue.issued_at,
            "issued_by": (
                {"id": str(issue.issued_by_employee_id), "name": issue.issued_by_employee.display_name}
                if issue.issued_by_employee_id
                else None
            ),
            "created_at": issue.created_at,
            "updated_at": issue.updated_at,
        }
