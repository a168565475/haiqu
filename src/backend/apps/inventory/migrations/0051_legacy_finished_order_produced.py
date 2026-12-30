from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0050_legacy_finished_order")]

    operations = [
        migrations.AddField(
            model_name="legacyfinishedorder",
            name="produced",
            field=models.BooleanField(default=False, db_default=False),
        ),
    ]
