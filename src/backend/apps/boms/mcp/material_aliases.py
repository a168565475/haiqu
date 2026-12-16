"""可见的已确认 BOM 提供档案使用次数，历史原格索引只提供别名定位键。"""

import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from unicodedata import normalize
from uuid import UUID

from django.db.models import Q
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


def confirmed_history(request, query, catalog_ids):
    """别名按任务去重，使用次数按可见的已确认 BOM 去重。两者都核对当前快照。"""
    if not module_policy.has_permission(request, "boms.view_bom"):
        return {}, {}
    filename = os.environ.get("BOM_IMPORT_ALIAS_FILE")
    links = _links(filename, query) if filename else set()
    alias_ids = {catalog_id for _, catalog_id, _ in links}
    if not catalog_ids and not alias_ids:
        return {}, {}
    boms = accessible_boms(request, permission="boms.view_bom").filter(
        status=BomStatus.VERIFIED, confirmed_by_employee__isnull=False, confirmed_at__isnull=False,
        production_task__archived_at__isnull=True,
    ).exclude(
        Q(confirmation_reason__iregex="试选|模拟|测试|试用|演练") | Q(bom_number__iregex="TEST|SIM|TRIAL") |
        Q(production_task__task_number__iregex="TEST|SIM|TRIAL")
    )
    lines = BomLine.objects.filter(
        material_catalog_id__in=catalog_ids | alias_ids, section__bom__in=boms,
        material_catalog__archived_at__isnull=True,
    ).exclude(notes__iregex="试选|模拟[用数]|演练|暂选|待确认|试用档案|临时选|待选档").order_by().values_list(
        "pk", "material_catalog_id", "section__bom_id", "section__bom__confirmed_at",
        "section__bom__production_task_id", "raw_values", "material_selection_snapshot", "section__bom__source_metadata",
    )
    tasks, uses = defaultdict(set), defaultdict(set)
    for line_id, catalog_id, bom_id, when, task, raw, selection, metadata in lines.iterator():
        if not all(isinstance(item, dict) for item in (raw, selection, metadata)):
            continue
        if selection.get("catalog_id") != str(catalog_id):
            continue
        plan = raw.get("import_plan", {})
        if not isinstance(plan, dict) or any(
            source.get(flag) for source in (metadata, raw, selection, plan) for flag in EXCLUDED_MARKERS
        ):
            continue
        uses[str(catalog_id)].add(bom_id)
        if (line_id, catalog_id, when) in links:
            tasks[str(catalog_id)].add(task)
    return ({key: len(value) for key, value in tasks.items()}, {key: len(value) for key, value in uses.items()})
