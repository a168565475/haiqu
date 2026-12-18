from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("material_catalog", "0009_ai_catalog_origin")]
    operations = [
        migrations.AddField(
            model_name="materialcatalog",
            name="replacement_catalog",
            field=models.ForeignKey(
                "material_catalog.materialcatalog", null=True, blank=True,
                on_delete=models.PROTECT, related_name="archived_sources",
            ),
        ),
        migrations.AddConstraint(
            model_name="materialcatalog",
            constraint=models.CheckConstraint(
                condition=models.Q(replacement_catalog__isnull=True) | (
                    models.Q(archived_at__isnull=False) & ~models.Q(replacement_catalog=models.F("id"))
                ),
                name="mat_archived_replacement_valid",
            ),
        ),
    ]
