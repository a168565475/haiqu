import uuid

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("material_catalog", "0008_packaging_box_colors")]
    operations = [
        migrations.CreateModel(
            name="AiCatalogOrigin",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("kind", models.CharField(max_length=10, choices=[("CATALOG", "品名"), ("OPTION", "属性选项")])),
                ("catalog_id", models.UUIDField(db_index=True)),
                ("option_id", models.UUIDField(null=True, unique=True)),
                ("category_key", models.CharField(max_length=30)),
                ("name", models.CharField(max_length=200)),
                ("field_key", models.CharField(max_length=40, blank=True)),
                ("value", models.CharField(max_length=300, blank=True)),
                ("parent_value", models.CharField(max_length=300, blank=True)),
                ("task_number", models.CharField(max_length=50, db_index=True)),
                ("sheet", models.CharField(max_length=150)),
                ("name_cell", models.CharField(max_length=12)),
                ("cell", models.CharField(max_length=12)),
                ("source_kind", models.CharField(max_length=10, choices=[("WORKBOOK", "原格"), ("TEMPLATE", "模板附带")])),
                ("source_text", models.TextField()),
                ("source_sha256", models.CharField(max_length=64)),
                ("employee_id", models.UUIDField()),
            ],
            options={
                "db_table": "material_catalog_ai_origin",
                "default_permissions": (),
                "constraints": [
                    models.UniqueConstraint(fields=["catalog_id"], condition=Q(kind="CATALOG"), name="mat_ai_catalog_once"),
                    models.CheckConstraint(condition=(
                        Q(kind="CATALOG", option_id__isnull=True, field_key="", value="")
                        | (Q(kind="OPTION", option_id__isnull=False) & ~Q(field_key="") & ~Q(value=""))
                    ), name="mat_ai_origin_kind_valid"),
                ],
            },
        )
    ]
