from django.db.models import Prefetch

from .models import MaterialReturn, MaterialReturnLine
from .selectors import accessible_material_issues


RETURN_PERMISSION = "material_issues.review_materialissue"


def returnable_issues(request):
    return accessible_material_issues(request, RETURN_PERMISSION).filter(status="ISSUED")


def visible_return_lines(issues):
    return MaterialReturnLine.objects.filter(issue_line__issue_id__in=issues.order_by().values("pk"))


def material_return_records(issues):
    lines = visible_return_lines(issues)
    return MaterialReturn.objects.filter(pk__in=lines.order_by().values("document_id")).select_related(
        "production_task", "actor_employee",
    ).prefetch_related(Prefetch("lines", queryset=lines))
