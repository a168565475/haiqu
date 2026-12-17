from django.db import migrations


class Migration(migrations.Migration):
    # 两条分支分别从 0009 扩展令牌约束、建立厂长只读连接表。
    dependencies = [
        ("assistant_api", "0010_bom_import_mcp"),
        ("assistant_api", "0011_factory_mcp_reader"),
    ]

    operations = []
