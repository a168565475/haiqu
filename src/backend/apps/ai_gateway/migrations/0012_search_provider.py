from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ai_gateway', '0011_write_model'),
    ]

    operations = [
        migrations.AddField(
            model_name='aisettings',
            name='search_provider',
            field=models.CharField(choices=[('openai', 'OpenAI'), ('deepseek', 'DeepSeek')], db_default='openai', default='openai', max_length=20),
        ),
    ]
