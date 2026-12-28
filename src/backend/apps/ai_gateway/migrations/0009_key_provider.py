"""Key 分供应商：原来的都是 OpenAI 的，不用动。带数据库默认值，切换那一分钟旧代码照样能存。"""
from django.db import migrations, models

PROVIDERS = [("fake", "假模型（只用于测试）"), ("openai", "OpenAI"), ("deepseek", "DeepSeek")]


class Migration(migrations.Migration):

    dependencies = [("ai_gateway", "0008_key_module")]

    operations = [
        migrations.AddField("aikey", "provider", models.CharField(choices=PROVIDERS, db_default="openai", default="openai", max_length=20)),
        migrations.AlterField("aisettings", "provider", models.CharField(blank=True, choices=PROVIDERS, max_length=20)),
    ]
