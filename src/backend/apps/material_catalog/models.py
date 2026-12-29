from django.db import models
from django.db.models import Q

from apps.core.models import ArchivableModel, UUIDPrimaryKeyModel

from .definitions import CATEGORY_CHOICES, TEMPLATE_CHOICES


class MaterialScope(models.TextChoices):
    BASE = "BASE", "基础属性"
    SPRAY = "SPRAY", "半成品属性"


class MaterialCatalog(ArchivableModel):
    category_key = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    template_key = models.CharField(max_length=30, choices=TEMPLATE_CHOICES)
    name = models.CharField(max_length=200)
    replacement_catalog = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="archived_sources",
    )
    spray_enabled = models.BooleanField(default=False)
    base_warehouse = models.ForeignKey(
        "inventory.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="base_material_catalogs",
    )
    # 放在这个仓的几楼（库区）。收货按它带出位置。
    base_zone = models.ForeignKey(
        "inventory.WarehouseZone", null=True, blank=True, on_delete=models.PROTECT, related_name="base_material_catalogs",
    )
    semi_warehouse = models.ForeignKey(
        "inventory.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="semi_material_catalogs",
    )

    class Meta:
        db_table = "material_catalog"
        ordering = ["name", "id"]
        default_permissions = ("add", "change", "view")
        constraints = [
            models.UniqueConstraint(fields=["category_key", "name"], condition=Q(archived_at__isnull=True),
                                    name="mat_catalog_active_category_name_uniq"),
            models.CheckConstraint(condition=~Q(name=""), name="mat_catalog_name_not_empty"),
            models.CheckConstraint(
                condition=Q(replacement_catalog__isnull=True) | (
                    Q(archived_at__isnull=False) & ~Q(replacement_catalog=models.F("id"))
                ),
                name="mat_archived_replacement_valid",
            ),
            models.CheckConstraint(
                condition=(Q(category_key="TUBE", template_key="TUBE")
                    | Q(category_key="FABRIC", template_key__in=["FABRIC", "COTTON", "AUXILIARY_GENERAL"])
                    | Q(category_key="HARDWARE", template_key="HARDWARE")
                    | Q(category_key="PLASTIC", template_key="PLASTIC")
                    | Q(category_key="PACKAGING", template_key__in=["CARTON", "BAG", "PACKAGING_GENERAL"])
                    | Q(category_key="AUXILIARY", template_key__in=["TAPE", "COTTON", "AUXILIARY_GENERAL"])
                    | Q(category_key="FABRIC_SEMI", template_key="FABRIC_SEMI")),
                name="mat_catalog_template_valid",
            ),
            models.CheckConstraint(
                condition=Q(spray_enabled=False) | Q(category_key__in=["TUBE", "HARDWARE"]),
                name="mat_catalog_spray_valid",
            ),
        ]


class MaterialAttributeValue(ArchivableModel):
    catalog = models.ForeignKey(MaterialCatalog, on_delete=models.PROTECT, related_name="attribute_values")
    scope = models.CharField(max_length=10, choices=MaterialScope.choices)
    field_key = models.CharField(max_length=40)
    value = models.CharField(max_length=300)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="dimensions")
    product_color = models.ForeignKey(
        "reference_data.ProductColor", null=True, blank=True, on_delete=models.PROTECT, related_name="catalog_color_options",
    )
    color_card = models.CharField(max_length=100, blank=True, default="")
    color_code = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        db_table = "material_catalog_attribute_value"
        ordering = ["created_at", "id"]
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(
                fields=["catalog", "scope", "field_key", "value", "parent", "color_card", "color_code"],
                nulls_distinct=False, condition=Q(product_color__isnull=True), name="mat_catalog_value_uniq",
            ),
            models.UniqueConstraint(
                fields=["catalog", "scope", "field_key", "product_color"],
                condition=Q(product_color__isnull=False), name="mat_catalog_color_uniq",
            ),
            models.CheckConstraint(
                condition=Q(product_color__isnull=True) | Q(scope="BASE", field_key="color"),
                name="mat_catalog_color_field_valid",
            ),
            models.CheckConstraint(condition=Q(scope__in=MaterialScope.values), name="mat_catalog_value_scope_valid"),
            models.CheckConstraint(condition=~Q(value=""), name="mat_catalog_value_not_empty"),
            models.CheckConstraint(
                condition=(Q(field_key="section_size", scope="BASE", parent__isnull=False)
                    | (~Q(field_key="section_size") & Q(parent__isnull=True))),
                name="mat_catalog_parent_shape_valid",
            ),
        ]


class MaterialAllowedUnit(ArchivableModel):
    catalog = models.ForeignKey(MaterialCatalog, on_delete=models.PROTECT, related_name="allowed_units")
    scope = models.CharField(max_length=10, choices=MaterialScope.choices)
    unit = models.ForeignKey("reference_data.ProductionUnit", on_delete=models.PROTECT, related_name="material_catalog_options")

    class Meta:
        db_table = "material_catalog_allowed_unit"
        ordering = ["created_at", "id"]
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["catalog", "scope", "unit"], name="mat_catalog_unit_uniq"),
            models.CheckConstraint(condition=Q(scope__in=MaterialScope.values), name="mat_catalog_unit_scope_valid"),
        ]


class AiCatalogOrigin(UUIDPrimaryKeyModel):
    """新建时的只读快照。保留删除痕迹，不给品名、选项或员工新增删除障碍。"""
    created_at = models.DateTimeField(auto_now_add=True)
    kind = models.CharField(max_length=10, choices=[("CATALOG", "品名"), ("OPTION", "属性选项")])
    catalog_id = models.UUIDField(db_index=True)
    option_id = models.UUIDField(null=True, unique=True)
    category_key = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    field_key = models.CharField(max_length=40, blank=True)
    value = models.CharField(max_length=300, blank=True)
    parent_value = models.CharField(max_length=300, blank=True)
    task_number = models.CharField(max_length=50, db_index=True)
    sheet = models.CharField(max_length=150)
    name_cell = models.CharField(max_length=12)
    cell = models.CharField(max_length=12)
    source_kind = models.CharField(max_length=10, choices=[("WORKBOOK", "原格"), ("TEMPLATE", "模板附带")])
    source_text = models.TextField()
    source_sha256 = models.CharField(max_length=64)
    employee_id = models.UUIDField()

    class Meta:
        db_table = "material_catalog_ai_origin"
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["catalog_id"], condition=Q(kind="CATALOG"), name="mat_ai_catalog_once"),
            models.CheckConstraint(condition=(
                Q(kind="CATALOG", option_id__isnull=True, field_key="", value="")
                | (Q(kind="OPTION", option_id__isnull=False) & ~Q(field_key="") & ~Q(value=""))
            ), name="mat_ai_origin_kind_valid"),
        ]
