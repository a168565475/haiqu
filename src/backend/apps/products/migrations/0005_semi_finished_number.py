from django.db import migrations, models
from django.db.models import F, Q


def preserve_purchase_material_links(apps, schema_editor):
    db = schema_editor.connection.alias
    materials = apps.get_model("products", "RawMaterialInformation").objects.using(db)
    order_lines = apps.get_model("procurement", "PurchaseOrderLine").objects.using(db)
    group_lines = apps.get_model("procurement", "PurchaseGroupLine").objects.using(db)

    def resolve(number, identity, catalog_id, record):
        if not number or catalog_id:
            return None
        if not isinstance(identity, dict):
            raise ValueError(f"{record} 的材料身份快照格式错误，请先核实该采购行。")
        if identity.get("material_catalog_id") or "raw_material_id" in identity:
            return None
        matches = list(materials.filter(material_number=number).values("id", "item_type", "unit_id")[:2])
        if len(matches) != 1 or matches[0]["item_type"] != "MATERIAL":
            raise ValueError(f"{record} 的旧品号不能唯一对应原料，请先核实该采购行的原料 ID。")
        material = matches[0]
        if identity.get("unit_id") and str(identity["unit_id"]) != str(material["unit_id"]):
            raise ValueError(f"{record} 的原料与历史单位不一致，请先核实该采购行。")
        return {**identity, "raw_material_id": str(material["id"]), "unit_id": str(material["unit_id"])}

    for line in order_lines.filter(material_catalog_id__isnull=True).exclude(raw_material_snapshot="").only(
        "pk", "raw_material_snapshot", "calculation_snapshot",
    ).iterator():
        identity = resolve(line.raw_material_snapshot, line.calculation_snapshot, None, f"采购明细 {line.pk}")
        if identity:
            order_lines.filter(pk=line.pk).update(calculation_snapshot=identity)

    for line in group_lines.only("id", "source_snapshot").iterator():
        source = line.source_snapshot
        identity = resolve(source.get("raw_material_snapshot"), source.get("calculation_snapshot") or {},
                           source.get("material_catalog_id"), f"采购组明细 {line.pk}")
        if identity:
            group_lines.filter(pk=line.pk).update(source_snapshot={**source, "calculation_snapshot": identity})

def keep_semi_finished_numbers(apps, schema_editor):
    materials = apps.get_model("products", "RawMaterialInformation").objects.using(schema_editor.connection.alias)
    materials.filter(item_type="SEMI_FINISHED").update(semi_finished_number=F("material_number"))


class Migration(migrations.Migration):
    dependencies = [
        ("products", "0004_seed_raw_material_information"),
        ("procurement", "0026_catalog_material_receipts"),
    ]
    operations = [
        migrations.AddField(
            model_name="rawmaterialinformation",
            name="semi_finished_number",
            field=models.CharField(blank=True, db_index=True, max_length=100, null=True),
        ),
        migrations.RunPython(preserve_purchase_material_links),
        migrations.RunPython(keep_semi_finished_numbers),
        migrations.RemoveConstraint(model_name="rawmaterialinformation", name="raw_material_new_number_uniq"),
        migrations.RemoveIndex(model_name="rawmaterialinformation", name="raw_material_type_cat_idx"),
        migrations.AlterModelOptions(
            name="rawmaterialinformation", options={"ordering": ["material_name", "source_row_number", "id"]},
        ),
        migrations.RemoveField(model_name="rawmaterialinformation", name="material_number"),
        migrations.AddIndex(
            model_name="rawmaterialinformation",
            index=models.Index(fields=["item_type", "category", "material_name"], name="raw_material_type_cat_idx"),
        ),
        migrations.AddConstraint(
            model_name="rawmaterialinformation",
            constraint=models.CheckConstraint(
                condition=Q(item_type="MATERIAL", semi_finished_number__isnull=True)
                | (Q(item_type="SEMI_FINISHED", semi_finished_number__isnull=False) & ~Q(semi_finished_number="")),
                name="semi_finished_number_by_type",
            ),
        ),
        migrations.AddConstraint(
            model_name="rawmaterialinformation",
            constraint=models.UniqueConstraint(
                fields=["semi_finished_number"],
                condition=Q(item_type="SEMI_FINISHED", source_row_number__isnull=True),
                name="semi_finished_new_number_uniq",
            ),
        ),
    ]
