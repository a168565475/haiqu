from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Knowledge",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ],
            options={
                "managed": False,
                "default_permissions": (),
                "permissions": (
                    ("view_knowledge", "知识库：查看"),
                    ("view_secret_knowledge", "知识库：查看机密"),
                    ("manage_knowledge", "知识库：管理"),
                ),
            },
        ),
    ]
