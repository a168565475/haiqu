import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0041_consumable_stock")]

    operations = [
        migrations.AddField(
            model_name="consumablemovement", name="source_reference",
            field=models.CharField(blank=True, db_default="", default="", max_length=120),
        ),
        migrations.AddField(
            model_name="consumablemovement", name="source_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="consumablemovement", name="actor_employee",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    to="organizations.employee"),
        ),
        migrations.RemoveConstraint(model_name="consumablemovement", name="inv_consumable_movement_fields"),
        migrations.AddConstraint(
            model_name="consumablemovement",
            constraint=models.CheckConstraint(
                condition=models.Q(actor_employee__isnull=False) | ~models.Q(source_reference=""),
                name="inv_consumable_movement_actor",
            ),
        ),
        migrations.AddConstraint(
            model_name="consumablemovement",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(direction="IN", recipient_name="")
                    & ((models.Q(unit_price__isnull=False, unit_price__gte=0) & ~models.Q(supplier_name=""))
                       | (~models.Q(source_reference="") & (models.Q(unit_price__isnull=True) | models.Q(unit_price__gte=0))))
                    | models.Q(direction="OUT", supplier_name="", unit_price__isnull=True)
                    & (~models.Q(recipient_name="") | ~models.Q(source_reference=""))
                ),
                name="inv_consumable_movement_fields",
            ),
        ),
    ]
