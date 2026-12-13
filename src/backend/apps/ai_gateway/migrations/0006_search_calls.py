from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai_gateway", "0005_grading_rules")]

    operations = [
        migrations.AddField(model_name="llmcalllog", name="search_calls", field=models.PositiveIntegerField(default=0)),
    ]
