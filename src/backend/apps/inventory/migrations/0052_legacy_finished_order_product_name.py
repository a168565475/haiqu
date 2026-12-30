from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0051_legacy_finished_order_produced")]

    operations = [
        migrations.AddField(
            model_name="legacyfinishedorder",
            name="product_name",
            field=models.CharField(blank=True, db_default="", default="", max_length=200),
        ),
    ]
