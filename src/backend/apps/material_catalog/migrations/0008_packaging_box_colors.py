from django.db import migrations
from django.utils import timezone


def add_box_colors(apps, schema_editor):
    Catalog = apps.get_model("material_catalog", "MaterialCatalog")
    Option = apps.get_model("material_catalog", "MaterialAttributeValue")
    alias = schema_editor.connection.alias
    catalogs = Catalog.objects.using(alias).filter(category_key="PACKAGING", archived_at__isnull=True)
    for catalog in catalogs.iterator():
        if catalog.template_key != "CARTON":
            name = catalog.name
            if catalog.template_key != "PACKAGING_GENERAL" or any(word in name for word in ("不干胶", "贴", "箱唛", "胶带", "标签")):
                continue
            if not (name.endswith(("箱", "盒")) or any(word in name for word in ("外箱", "纸箱", "展示盒", "彩盒", "邮购盒"))):
                continue
        options = Option.objects.using(alias).filter(catalog=catalog, scope="BASE", field_key="color")
        changed = False
        for name in ("彩盒", "棕盒"):
            if options.filter(value=name, archived_at__isnull=True).exists():
                continue
            option, created = Option.objects.using(alias).get_or_create(catalog=catalog, scope="BASE", field_key="color", value=name, product_color_id=None, color_card="", color_code="")
            if not created:
                options.filter(pk=option.pk).update(archived_at=None, archived_by_employee_id=None, archive_reason="", updated_at=timezone.now())
            changed = True
        if changed:
            Catalog.objects.using(alias).filter(pk=catalog.pk).update(updated_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("material_catalog", "0007_unique_active_catalog_name")]
    operations = [migrations.RunPython(add_box_colors, migrations.RunPython.noop)]
