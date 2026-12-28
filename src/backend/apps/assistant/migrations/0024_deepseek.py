"""企业智能体可以换成 DeepSeek。OpenAI 那份设置一项不动，换回来就是原来的样子。"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("ai_gateway", "0009_key_provider"), ("assistant", "0023_my_work_off")]

    operations = [
        migrations.AddField("assistantsettings", "provider", models.CharField(
            choices=[("openai", "OpenAI"), ("deepseek", "DeepSeek")], db_default="openai", default="openai", max_length=20)),
        migrations.AddField("assistantsettings", "deepseek_model", models.CharField(db_default="deepseek-flash", default="deepseek-flash", max_length=100)),
        migrations.AddField("assistantsettings", "deepseek_effort", models.CharField(db_default="low", default="low", max_length=20)),
    ]
