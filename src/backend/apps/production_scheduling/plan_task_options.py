"""作业计划搜索框的下拉项：一张任务单一项，带产品和颜色供核对。"""
PLAN_TASK_OPTION_LIMIT = 30


def plan_task_options(products, task_ids):
    """products 为可见的排产产品。结果按 task_ids 的顺序返回。"""
    rows = {}
    for product in products.filter(schedule__production_task_id__in=task_ids).select_related(
        "schedule__production_task", "product_line",
    ).order_by("schedule__schedule_number", "line_number", "id"):
        snapshot, line = product.product_snapshot or {}, product.product_line
        name = snapshot.get("product_name") if "product_name" in snapshot else line.product_name_snapshot
        color = snapshot.get("color_name") if "color_name" in snapshot else line.color_name_snapshot
        task = product.schedule.production_task
        row = rows.setdefault(task.pk, {"id": str(task.pk), "task_number": task.task_number,
                                        "product_names": [], "colors": []})
        for key, value in (("product_names", name), ("colors", color)):
            if value and value not in row[key]:
                row[key].append(value)
    return [rows[pk] for pk in task_ids if pk in rows]
