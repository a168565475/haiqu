from django.db import migrations


PAYABLE_RULES = (
    ("OUTSOURCE_PAYABLE", "委外应付编号", "WFYF", "委外应付单生成时编号，作废保留编号。"),
    ("OPENING_PAYABLE", "期初应付编号", "QCYF", "按切账日期编号，作废保留编号。"),
    ("PAYABLE_ADJUSTMENT", "应付调整编号", "YFTZ", "按业务日期编号，作废保留编号。"),
    ("SUPPLIER_INVOICE", "供应商发票编号", "GYFP", "按开票日期编号，作废保留编号。"),
    ("SUPPLIER_PAYMENT_APPLICATION", "付款申请编号", "FKSQ", "提交付款申请时编号。"),
    ("SUPPLIER_PAYMENT", "供应商付款编号", "GYFK", "登记付款时编号，作废保留编号。"),
    ("SUPPLIER_OFFSET", "供应商抵扣编号", "GYDZ", "预付款抵扣应付时编号，作废保留编号。"),
)


def register_payable_rules(apps, schema_editor):
    rules = apps.get_model("reference_data", "NumberRule").objects.using(schema_editor.connection.alias)
    for index, (number_type, name, prefix, note) in enumerate(PAYABLE_RULES):
        rules.get_or_create(number_type=number_type, defaults={
            "chinese_name": name, "prefix": prefix, "format_pattern": "{prefix}{short_date}{sequence}",
            "sequence_name": "", "sequence_padding": 3, "date_granularity": "DAY", "reset_policy": "DAILY",
            "is_configured": True, "sort_order": 530 + index * 10,
            "description": f"前缀{prefix}+YYMMDD+至少三位日流水；{note}",
        })


class Migration(migrations.Migration):
    dependencies = [("reference_data", "0034_production_material_return_number_rule")]
    operations = [migrations.RunPython(register_payable_rules, migrations.RunPython.noop)]
