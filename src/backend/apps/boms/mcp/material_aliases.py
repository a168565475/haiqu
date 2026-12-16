"""按已经复核过原格的索引找线索。索引只给出定位键，当前 ERP 确认记录才是依据。"""

import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from unicodedata import normalize
from uuid import UUID

from rest_framework.exceptions import ValidationError

from apps.access_control import module_policy

from ..models import BomLine, BomStatus
from ..selectors import accessible_boms

EXCLUDED_MARKERS = (
    "pending_new", "trial", "is_trial", "trial_selection", "preview", "is_preview", "test", "test_only",
    "provisional", "temporary", "import_material_matching_deferred",
)


def name_key(value):
    return normalize("NFKC", value).strip().casefold()


def _links(filename, query):
    """只由服务端配置文件路径，MCP 调用者不能上传别名或指定文件。"""
    try:
        document = json.loads(Path(filename).read_text(encoding="utf-8"))
        version = document["version"]
        if type(version) is not int or version != 1 or not isinstance(document["entries"], list):
            raise ValueError
        term = name_key(query)
        result = set()
        for row in document["entries"]:
            if not isinstance(row["alias"], str) or not row["alias"].strip() or len(row["alias"]) > 200:
                raise ValueError
            when = datetime.fromisoformat(row["confirmed_at"])
            if not when.tzinfo:
                raise ValueError
            link = (UUID(row["line_id"]), UUID(row["catalog_id"]), when)
            if name_key(row["alias"]) == term:
                result.add(link)
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ValidationError("已确认 BOM 别名索引无法读取或格式有误，请管理员核对。") from exc


def confirmed_aliases(request, query):
    filename = os.environ.get("BOM_IMPORT_ALIAS_FILE")
    if not filename or not module_policy.has_permission(request, "boms.view_bom"):
        return {}
    links = _links(filename, query)
    if not links:
        return {}
    boms = accessible_boms(request, permission="boms.view_bom").filter(
        status=BomStatus.VERIFIED, confirmed_by_employee__isnull=False, confirmed_at__isnull=False,
        production_task__archived_at__isnull=True,
    )
    lines = BomLine.objects.filter(
        pk__in={key for key, _, _ in links}, section__bom__in=boms, material_catalog__archived_at__isnull=True,
        material_catalog__isnull=False,
    ).values_list("pk", "material_catalog_id", "section__bom__confirmed_at", "section__bom__production_task_id",
                  "raw_values", "material_selection_snapshot", "section__bom__source_metadata")
    tasks = defaultdict(set)
    for line_id, catalog_id, when, task, raw, selection, metadata in lines:
        if not all(isinstance(item, dict) for item in (raw, selection, metadata)):
            continue
        if (line_id, catalog_id, when) not in links or selection.get("catalog_id") != str(catalog_id):
            continue
        plan = raw.get("import_plan", {})
        if not isinstance(plan, dict) or any(
            source.get(flag) for source in (metadata, raw, selection, plan) for flag in EXCLUDED_MARKERS
        ):
            continue
        tasks[str(catalog_id)].add(task)
    # 每个任务只计一次，避免多款共用料和反复选同一品名放大权重。
    return {key: len(value) for key, value in tasks.items()}
