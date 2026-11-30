from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0039_pending_semi_receipt_zone")]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name="materialinbound",
                    name="material_section",
                    field=models.CharField(
                        blank=True, choices=[
                            ("A", "A区"), ("B", "B区"), ("C", "C区"), ("D", "包材"),
                            ("T", "管材"), ("F", "布面"), ("H", "五金"),
                            ("P", "塑料件"), ("U", "辅料"), ("K", "包材"),
                        ],
                        db_default="", default="", editable=False, max_length=1,
                    ),
                ),
            ],
        ),
    ]
