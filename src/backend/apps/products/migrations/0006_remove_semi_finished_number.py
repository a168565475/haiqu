from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("products", "0005_semi_finished_number")]

    operations = [
        migrations.RemoveConstraint(model_name="rawmaterialinformation", name="semi_finished_number_by_type"),
        migrations.RemoveConstraint(model_name="rawmaterialinformation", name="semi_finished_new_number_uniq"),
        migrations.RemoveField(model_name="rawmaterialinformation", name="semi_finished_number"),
        # 删除的历史品号无法重建，阻止 Django 反向创建空列并恢复必填约束。
        migrations.RunPython(migrations.RunPython.noop),
    ]
