from copy import deepcopy

from django.db import migrations
from django.utils import timezone


CONTACT_CATEGORIES = ("CONTACT_LANGUAGE", "CONTACT_TIMEZONE")


def publish_contact_options(apps, schema_editor):
    """联系人语言、时区晚于首版配置写入，全新数据库里一直没有发布；已发布过的库不处理。"""
    alias = schema_editor.connection.alias
    releases = apps.get_model("reference_data", "ConfigRelease").objects.using(alias)
    latest = releases.filter(status="PUBLISHED").order_by("-version").first()
    if latest is None:
        return
    snapshot = deepcopy(latest.snapshot)
    options = snapshot.setdefault("dictionary_options", {})
    missing = [code for code in CONTACT_CATEGORIES if code not in options]
    if not missing:
        return
    dictionary = apps.get_model("reference_data", "ReferenceDictionary").objects.using(alias)
    for category_code in missing:
        options[category_code] = [
            {
                "id": str(row.pk),
                "code": row.item_code,
                "label": row.display_name,
                "english_label": row.english_name,
                "status": row.status,
                "sort_order": row.sort_order,
                "color": row.color,
                "extra": {**row.extra_data, "description": row.description},
            }
            for row in dictionary.filter(
                category_code=category_code, status="ACTIVE", archived_at__isnull=True,
            ).order_by("sort_order", "item_code")
        ]
    releases.create(
        version=releases.order_by("-version").values_list("version", flat=True).first() + 1,
        status="PUBLISHED",
        notes="补发布联系人语言和时区选项。",
        snapshot=snapshot,
        published_at=timezone.now(),
    )


class Migration(migrations.Migration):
    dependencies = [
        ("customers", "0013_remove_customer_credit_grade"),
        ("reference_data", "0035_payable_number_rules"),
    ]
    operations = [migrations.RunPython(publish_contact_options, migrations.RunPython.noop)]
