from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0017_step3_off'),
    ]

    operations = [
        migrations.AddField(
            model_name='turn',
            name='about',
            field=models.JSONField(blank=True, null=True),
        ),
    ]
