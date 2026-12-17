from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("material_issues", "0023_warehouse_return_registration"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="materialissue",
            options={
                "ordering": ["-created_at", "-id"],
                "permissions": [
                    ("view_all_materialissue", "可查看全部生产领料单"),
                    ("submit_materialissue", "可提交生产领料申请"),
                    ("review_materialissue", "可审核生产领料申请"),
                    ("direct_materialissue", "仓库直接发料"),
                ],
            },
        ),
    ]
