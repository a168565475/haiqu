from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0046_consumable_optional_unit_price"),
    ]

    operations = [
        migrations.AddField(
            model_name="finishedgoodsoutbound",
            name="client_request_id",
            field=models.UUIDField(blank=True, editable=False, null=True, unique=True),
        ),
    ]
