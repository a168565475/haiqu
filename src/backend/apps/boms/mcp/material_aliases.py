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

from ..catalog_selection import SECTION_CATEGORIES
from ..models import BomCreationMethod, BomLine, BomStatus
from ..selectors import accessible_boms
from .specifications import unit_key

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


def _manual_match(plan, line_id, bom_id, catalog_id, *, query, specification, unit, category):
    # 只收录原格有据、当前行最终保存的人工选择。复制的行、后来被改选的记录没有效力。
    source = plan.get("source_catalog")
    chosen = plan.get("manual_catalog")
    if not isinstance(source, dict) or source.get("verified") is not True or not isinstance(chosen, dict):
        return False
    if not chosen.get("employee_id") or any(chosen.get(k) != str(v) for k, v in (
        ("line_id", line_id), ("bom_id", bom_id), ("catalog_id", catalog_id),
    )):
        return False
    if category and SECTION_CATEGORIES.get(source.get("category")) != category:
        return False
    if not isinstance(source.get("unit"), str) or unit_key(source["unit"], category) != unit_key(unit, category):
        return False
    return all(isinstance(source.get(k), str) and name_key(source[k]) == name_key(v) for k, v in (
        ("name", query), ("specification", specification),
    ))


def confirmed_history(request, query, catalog_ids, *, manual=None, evidence=None, specification="", unit="", category=""):
    """别名按任务去重，使用次数按可见的已确认 BOM 去重。人工写法单独返回，只参与排序。"""
    if not module_policy.has_permission(request, "boms.view_bom"):
        return {}, {}
    filename = os.environ.get("BOM_IMPORT_ALIAS_FILE")
    links = _links(filename, query) if filename else set()
    alias_ids = {catalog_id for _, catalog_id, _ in links}
    boms = accessible_boms(request, permission="boms.view_bom").filter(
        status=BomStatus.VERIFIED, confirmed_by_employee__isnull=False, confirmed_at__isnull=False,
        production_task__archived_at__isnull=True,
    ).exclude(
        Q(confirmation_reason__iregex="试选|模拟|测试|试用|演练") | Q(bom_number__iregex="TEST|SIM|TRIAL") |
        Q(production_task__task_number__iregex="TEST|SIM|TRIAL")
    )
    if manual is not None:
        # 同一原名可以对应目录中完全不同的品名。先找候选 ID，再统计这些 ID 的全部可见使用。
        alias_ids.update(BomLine.objects.filter(
            section__bom__in=boms, section__bom__creation_method=BomCreationMethod.IMPORT,
            raw_values__import_plan__manual_catalog__isnull=False,
            raw_values__import_plan__source_catalog__name__iexact=query.strip(), material_catalog_id__isnull=False,
        ).order_by().values_list("material_catalog_id", flat=True).distinct())
    if not catalog_ids and not alias_ids:
        return {}, {}
    lines = BomLine.objects.filter(
        material_catalog_id__in=catalog_ids | alias_ids, section__bom__in=boms,
        material_catalog__archived_at__isnull=True,
    ).exclude(notes__iregex="试选|模拟[用数]|演练|暂选|待确认|试用档案|临时选|待选档").order_by().values_list(
        "pk", "material_catalog_id", "section__bom_id", "section__bom__confirmed_at",
        "section__bom__production_task_id", "raw_values", "material_selection_snapshot", "section__bom__source_metadata",
        "section__title", "part_name", "specification", "unit",
    )
    tasks, uses, chosen_tasks = defaultdict(set), defaultdict(set), defaultdict(set)
    for line_id, catalog_id, bom_id, when, task, raw, selection, metadata, section, name, spec, measure in lines.iterator():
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
        if (evidence is not None and SECTION_CATEGORIES.get(section) == category
                and selection.get("scope") == "BASE" and selection.get("processing_state") == "RAW"
                and selection.get("name") == name and selection.get("category_key") == category
                and selection.get("unit_name") == measure and unit_key(measure, category) == unit_key(unit, category)
                and isinstance(selection.get("attributes"), dict)):
            evidence.setdefault(str(catalog_id), []).append((name, spec, selection["attributes"]))
        if (line_id, catalog_id, when) in links:
            tasks[str(catalog_id)].add(task)
        if manual is not None and _manual_match(
            plan, line_id, bom_id, catalog_id, query=query, specification=specification, unit=unit, category=category,
        ):
            chosen_tasks[str(catalog_id)].add(task)
    if manual is not None:
        manual.update({key: len(value) for key, value in chosen_tasks.items()})
    return ({key: len(value) for key, value in tasks.items()}, {key: len(value) for key, value in uses.items()})
