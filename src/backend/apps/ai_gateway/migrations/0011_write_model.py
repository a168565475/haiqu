from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ai_gateway', '0010_write_provider'),
    ]

    operations = [
        migrations.AddField(
            model_name='aisettings',
            name='write_model',
            field=models.CharField(db_default='deepseek-flash', default='deepseek-flash', max_length=100),
        ),
        migrations.AddField(
            model_name='aisettings',
            name='write_effort',
            field=models.CharField(db_default='low', default='low', max_length=20),
        ),
    ]
