from django.db import migrations


def register_material_return_rule(apps, schema_editor):
    rule = apps.get_model("reference_data", "NumberRule")
    rule.objects.using(schema_editor.connection.alias).get_or_create(number_type="MATERIAL_RETURN", defaults={
        "chinese_name": "生产退料编号", "prefix": "TL", "format_pattern": "{prefix}{short_date}{sequence}",
        "sequence_name": "", "sequence_padding": 3, "date_granularity": "DAY", "reset_policy": "DAILY",
        "is_configured": True, "sort_order": 375, "description": "仓库确认生产退料时生成。",
    })


class Migration(migrations.Migration):
    dependencies = [("reference_data", "0033_catalog_owned_production_units")]
    run_before = [("material_issues", "0020_production_material_returns")]
    operations = [migrations.RunPython(register_material_return_rule, migrations.RunPython.noop)]
