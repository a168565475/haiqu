import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("boms", "0023_bom_import_mcp"),
        ("material_catalog", "0008_packaging_box_colors"),
        ("organizations", "0004_employee_workshop_employee_workshop_is_supervisor_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="BomAttributeAlias",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("task_id", models.UUIDField()),
                ("task_number", models.CharField(max_length=50)),
                ("workbook_sha256", models.CharField(max_length=64)),
                ("sheet", models.CharField(max_length=200)),
                ("cell", models.CharField(max_length=12)),
                ("source", models.CharField(max_length=300)),
                ("source_key", models.CharField(db_index=True, max_length=300)),
                ("meaning", models.CharField(max_length=300)),
                ("catalog_name", models.CharField(max_length=200)),
                ("category_key", models.CharField(max_length=30)),
                ("field_key", models.CharField(max_length=40)),
                ("value", models.CharField(max_length=300)),
                ("request_digest", models.CharField(max_length=64, unique=True)),
                ("confirmed_at", models.DateTimeField(null=True)),
                ("employee", models.ForeignKey(null=True, on_delete=models.SET_NULL,
                                               related_name="+", to="organizations.employee")),
                ("option", models.ForeignKey(null=True, on_delete=models.SET_NULL, related_name="+",
                                             to="material_catalog.materialattributevalue")),
            ],
            options={"db_table": "bom_attribute_alias", "default_permissions": ()},
        ),
    ]
