from rest_framework.exceptions import NotFound


def find_or_404(queryset, what, **filters):
    """找不到时用中文说；看不到别人的单子也说找不到，不透露它存在。"""
    found = queryset.filter(**filters).first()
    if found is None:
        raise NotFound(f"没有这{what}，或者你没有权限看。")
    return found
