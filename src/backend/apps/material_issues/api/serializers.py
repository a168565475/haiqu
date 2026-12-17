from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

from rest_framework import serializers

from apps.inventory.stock_services import InventoryStockValidationError
from apps.production_tasks.selectors import production_task_product_image
from apps.sales_orders.presentation import specification_display

from ..material_flow import line_flow_data, legacy_pending_stock, legacy_line_stock_quantities
from ..models import MaterialIssue, MaterialIssueAction, MaterialIssueStatus
from ..scopes import MIXED_TASK_SCOPES, TASK_CATEGORIES, TASK_LABELS, issue_plan_category


QUANTITY_SNAPSHOT_FIELDS = (
    "required_quantity",
    "internal_issued_quantity",
    "outsourcing_issued_quantity",
    "order_remaining",
    "available_stock",
    "max_issue_quantity",
)


def _product_summary(product):
    return {
        "product_name": product.product_name_snapshot,
        "specification": specification_display(SimpleNamespace(
            specification_snapshot=product.specification_snapshot,
            color_snapshot=product.color_name_snapshot,
            material_snapshot=product.material_snapshot,
        )),
        "color": product.color_name_snapshot,
        "material": product.material_snapshot,
    }


def material_issue_product_data(product):
    image = production_task_product_image(product)
    summary = _product_summary(product)
    return {
        **summary,
        "id": str(product.pk),
        "product_number": product.product_number_snapshot,
        "specification": product.specification_snapshot,
        "specification_display": summary["specification"],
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


class AssemblySewingCountSerializer(serializers.Serializer):
    product_line_id = serializers.UUIDField()
    count = serializers.IntegerField(min_value=1, max_value=2147483647)
    label = serializers.CharField(read_only=True)

    def validate(self, attrs):
        # PATCH 可以省略整组参考数，但传入的每个款色必须是完整的一对。
        if "product_line_id" not in attrs or "count" not in attrs:
            raise serializers.ValidationError("请同时填写车缝产品颜色和参考数量。")
        return attrs


class AssemblySetCountsSerializer(serializers.Serializer):
    pipe = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2147483647)
    sewing = AssemblySewingCountSerializer(many=True, required=False)

    def validate_sewing(self, rows):
        if len({row["product_line_id"] for row in rows}) != len(rows):
            raise serializers.ValidationError("同一个车缝款色只能填写一次参考数量。")
        return rows


class SewingSetCountSerializer(AssemblySewingCountSerializer):
    # 可以只选颜色、按实物手填，仍需记录归属。
    count = serializers.IntegerField(allow_null=True, min_value=1, max_value=2147483647)


class MaterialIssueWriteSerializer(serializers.Serializer):
    issue_scope = serializers.ChoiceField(choices=["PRODUCT", "TASK_PACKAGING", *TASK_CATEGORIES], required=False)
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
        help_text="车缝、装配领料的参考数量。装配分组填写时仅对应原材料。",
    )
    assembly_set_counts = AssemblySetCountsSerializer(
        required=False, help_text="装配整单的管材及各车缝款色参考数量，库存仍按明细申请数量审核和出库。",
    )
    sewing_set_counts = SewingSetCountSerializer(
        many=True, required=False, help_text="车缝辅料各色参考数量，手填实领时数量可为 null。旧单未分组时与裁片共用。",
    )
    sewing_piece_set_counts = SewingSetCountSerializer(
        many=True, required=False, help_text="车缝裁片各色参考数量，与辅料分别填写，无裁片时传空数组。",
    )
    remark = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = MaterialIssueLineWriteSerializer(many=True, required=False)

    def validate(self, attrs):
        if self.instance is None and "client_request_id" not in attrs:
            raise serializers.ValidationError({"client_request_id": "创建领料单必须提供提交标识。"})
        from ..metal_task import SCOPE, is_raw_task
        previous = self.instance.issue_scope if self.instance else "PRODUCT"
        if self.instance and is_raw_task(self.instance):
            previous = self.instance.assembly_batch["kind"]
        scope = attrs.get("issue_scope", previous)
        if self.instance and scope != previous:
            raise serializers.ValidationError({"issue_scope": "已保存的领料单不能更改领料方式。"})
        if "assembly_set_counts" in attrs and scope != "TASK_ASSEMBLY":
            raise serializers.ValidationError({"assembly_set_counts": "仅装配整单领料可分组填写参考数量。"})
        for field in ("sewing_set_counts", "sewing_piece_set_counts"):
            if field not in attrs:
                continue
            if scope != "TASK_SEWING":
                raise serializers.ValidationError({field: "仅车缝整单领料可按颜色填写参考数量。"})
            colors = attrs[field]
            if len({row["product_line_id"] for row in colors}) != len(colors):
                raise serializers.ValidationError({field: "同一组的车缝款色只能填写一次参考数量。"})
        separate = self.instance and "sewing_piece_set_counts" in self.instance.assembly_batch
        if "sewing_piece_set_counts" in attrs or separate:
            if not separate and "sewing_set_counts" not in attrs:
                raise serializers.ValidationError({"sewing_set_counts": "请同时提交车缝辅料和裁片的颜色，无辅料时传空数组。"})
            attrs["reference_set_count"] = None
        elif "sewing_set_counts" in attrs:
            colors = attrs["sewing_set_counts"]
            attrs["reference_set_count"] = colors[0]["count"] if len(colors) == 1 else None
        if scope in {"TASK_PACKAGING", *TASK_CATEGORIES}:
            if (attrs.get("product_line_id") or attrs.get("schedule_product_id") is not None or attrs.get("plan_category") is not None
                    or (scope not in MIXED_TASK_SCOPES and attrs.get("reference_set_count") is not None)):
                raise serializers.ValidationError({"issue_scope": "整单领料按生产任务和车间领取。"})
            for field in ("production_task_id", "workshop_id"):
                if not attrs.get(field, getattr(self.instance, field, None)):
                    raise serializers.ValidationError({field: "请选择生产任务和车间。"})
            if scope in TASK_CATEGORIES:
                lines = attrs.get("lines", [])
                if len({r["requirement_id"] for r in lines}) != len(lines) or any(
                        (r.get("source_kind") == "CUTTING_DIRECT" and scope != "TASK_SEWING") or r.get("batch_allocations")
                        for r in lines):
                    name = "管材和下料规格" if scope == SCOPE else TASK_LABELS[TASK_CATEGORIES[scope]] + ("材料" if scope in MIXED_TASK_SCOPES else "原材料")
                    raise serializers.ValidationError({"lines": f"每种{name}只能填一次，库区由仓库确认。"})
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


class MaterialIssueCreateSerializer(MaterialIssueWriteSerializer):
    # 原独立包材单仍可按原方式修改，新增包材统一从装配领料提交。
    issue_scope = serializers.ChoiceField(choices=["PRODUCT", *TASK_CATEGORIES], required=False,
                                         error_messages={"invalid_choice": "领料方式无效，包材请在装配领料中办理。"})


class WarehouseDirectIssueSerializer(MaterialIssueCreateSerializer):
    client_request_id = serializers.UUIDField()
    production_task_id = serializers.UUIDField()
    workshop_id = serializers.UUIDField()
    recipient_workshop_employee_id = serializers.UUIDField()
    issue_at = serializers.DateTimeField()
    lines = MaterialIssueLineWriteSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get("issue_scope", "PRODUCT") == "PRODUCT" and not attrs.get("product_line_id"):
            raise serializers.ValidationError({"product_line_id": "请选择作业计划对应的产品。"})
        return attrs


class WarehouseIssueSearchSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")


class WarehouseIssueChoiceSerializer(serializers.Serializer):
    plan_category = serializers.ChoiceField(choices=list(TASK_CATEGORIES.values()))
    issue_scope = serializers.ChoiceField(choices=["PRODUCT", *TASK_CATEGORIES])
    workshop_id = serializers.UUIDField()
    schedule_product_id = serializers.UUIDField(required=False)
    product_line_id = serializers.UUIDField(required=False)


class WarehouseIssueTaskSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    task_number = serializers.CharField()
    order_number = serializers.CharField()
    choices = WarehouseIssueChoiceSerializer(many=True)


class WarehouseIssueOptionsSerializer(serializers.Serializer):
    data = WarehouseIssueTaskSerializer(many=True)


class WarehouseIssueResultSerializer(serializers.Serializer):
    data = serializers.DictField(help_text="已出库的领料单详情，含单号、实际领料人、仓库经办人和扣库明细。")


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
    sewing_set_counts = SewingSetCountSerializer(many=True, required=False)
    sewing_piece_set_counts = SewingSetCountSerializer(many=True, required=False)

    def to_representation(self, issue: MaterialIssue):
        result = self._one(issue)
        products = self.context.get("issue_products", {}).get(issue.pk)
        if products is not None:
            result["product_summary"] = [_product_summary(p) for p in products]
        from ..metal_task import current_members, is_raw_task, merged_lines, source_key
        if is_raw_task(issue):
            result["issue_scope"] = issue.assembly_batch["kind"]
            picked = issue.assembly_batch["lines"]
            result["line_count"] = len(picked)
            if self.context.get("include_detail", True):
                for field in ("assembly_set_counts", "sewing_set_counts", "sewing_piece_set_counts"):
                    if field in issue.assembly_batch:
                        result[field] = issue.assembly_batch[field]
                from ..selectors import material_issues_with_context
                from ..return_limits import with_returned_quantity
                by_source = {}
                for child in material_issues_with_context(current_members(issue)):
                    data = self._one(child)
                    if data.get("stock_quantities_unavailable"):
                        result["stock_quantities_unavailable"] = True
                    returns = dict(with_returned_quantity(child.lines.all()).values_list("id", "returned_issue_quantity")) if child.status == MaterialIssueStatus.ISSUED else {}
                    for row in data["lines"]:
                        by_source[source_key(issue, child, row["requirement_id"])] = dict(
                            row, _member_id=child.pk, returned_quantity=str(returns.get(UUID(row["id"])) or 0))
                result["lines"] = merged_lines(issue, by_source)
            result["plan_category"] = TASK_CATEGORIES[result["issue_scope"]]
            return result
        if not issue.assembly_batch:
            return result
        result["line_count"] = issue.assembly_batch["tube_count"]
        result["reference_set_count"] = sum(p["sets"] for p in result["assembly_products"])
        if not self.context.get("include_detail", True):
            return result
        from ..assembly_tubes import tube_specification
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
            # 与喷塑回货、装配选料共用同一实物标识，包含喷塑色，与成品款色无关。
            identity = row["conversion_snapshot"]["public_identity"]
            key, snapshot = identity["identity_key"], identity["identity_snapshot"]
            item = groups.setdefault(key, {"stock_item_id": key, "name": snapshot["part_name"],
                "specification": tube_specification(snapshot), "color": snapshot["color"],
                "requested_quantity": 0, "issued_quantity": 0, "returned_quantity": 0})
            for field in ("requested_quantity", "issued_quantity", "returned_quantity"):
                item[field] += int(Decimal(row[field] or 0))
        result["assembly_tubes"] = list(groups.values())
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
                    if legacy_pending is None:
                        legacy_pending = legacy_pending_stock(list(issue.lines.all()), exclude_issue_id=issue.pk)
                    stock = legacy_line_stock_quantities(line, pending=legacy_pending)
                    quantities = {
                        "required_quantity": issued_snapshot.get("required_quantity", str(requirement.required_quantity)),
                        "internal_issued_quantity": issued_snapshot.get("internal_issued_quantity", str(requirement.internal_issued_quantity)),
                        "outsourcing_issued_quantity": issued_snapshot.get("outsourcing_issued_quantity", str(requirement.outsourcing_issued_quantity)),
                        "order_remaining": issued_snapshot.get("order_remaining", str(max(remaining, Decimal("0")))),
                        "available_stock": issued_snapshot.get("available_stock", stock["available_stock"]),
                        "max_issue_quantity": issued_snapshot.get("max_issue_quantity", stock["max_issue_quantity"]),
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
            "is_warehouse_direct": any(event.action == MaterialIssueAction.CREATED and event.snapshot.get("warehouse_direct")
                                       for event in issue.audit_events.all()),
            "issue_number": issue.issue_number,
            **({"assembly_products": issue.assembly_batch["products"]} if "products" in issue.assembly_batch else {}),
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
