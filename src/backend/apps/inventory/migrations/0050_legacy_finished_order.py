import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0049_off_task_finished_receipts")]

    operations = [
        migrations.CreateModel(
            name="LegacyFinishedOrder",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("order_number", models.CharField(max_length=100, unique=True)),
                ("order_quantity", models.PositiveBigIntegerField(blank=True, null=True)),
                ("ship_date", models.DateField(blank=True, null=True)),
                ("closed", models.BooleanField(default=False)),
                ("note", models.TextField(blank=True)),
            ],
            options={"db_table": "inventory_legacy_finished_order", "default_permissions": ()},
        ),
    ]
