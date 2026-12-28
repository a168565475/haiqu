"""今日工作台（M7-T2）和每周简报。"""
from datetime import date

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.ai_gateway.money import yuan

from .. import weekly, workbench
from ..models import LeadCompany, WeeklyReport
from .views import PERMISSIONS


class WorkbenchViewSet(viewsets.GenericViewSet):
    """GET：今天的回信、待审核、新 A/B 客户、发信、邮箱、后台任务。主管看全部，业务员看自己的。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"list": "outreach.view_leadcompany"}
    queryset = LeadCompany.objects.none()

    def list(self, request):
        see_all = request.user.has_perm("outreach.review_all_sequences")
        return Response({"data": workbench.summary(employee=request.employee, see_all=see_all)})


def _report(report: WeeklyReport | None) -> dict | None:
    if report is None:
        return None
    stats = report.stats
    if stats:  # 存下来的周报记的是美元，看的时候换
        stats = {**stats, "totals": {**stats["totals"], "ai_cost_cny": round(float(yuan(stats["totals"].get("ai_cost_usd") or 0)), 4)}}
    return {
        "week_start": report.week_start.isoformat(), "stats": stats, "summary_zh": report.summary_zh,
        "findings": report.findings, "next_searches": report.next_searches, "error": report.error,
        "updated_at": report.updated_at, "ready": bool(report.stats),
    }


class WeeklyReportViewSet(viewsets.GenericViewSet):
    """每周简报：GET 最新一份（或 ?week=YYYY-MM-DD 那一周）和能看的周；POST generate 重新生成（主管）。"""

    permission_classes = PERMISSIONS
    # 简报是全公司的统计和回信，只给能看全部的人（管理员）
    action_permission_map = {"list": "outreach.review_all_sequences", "generate": "outreach.review_all_sequences"}
    queryset = WeeklyReport.objects.none()

    @staticmethod
    def _week(value) -> date | None:
        if not value:
            return None
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            raise ValidationError({"week": ["日期不对。"]}) from None

    def list(self, request):
        week = self._week(request.query_params.get("week"))
        reports = WeeklyReport.objects.all()
        report = reports.filter(week_start=week).first() if week else reports.exclude(stats={}).first()
        if week and report is None:
            raise NotFound()
        return Response({"data": {
            "report": _report(report),
            "weeks": [d.isoformat() for d in reports.exclude(stats={}).values_list("week_start", flat=True)[:26]],
            "last_week": weekly.last_week_start().isoformat(),
            "can_generate": request.user.has_perm("outreach.review_all_sequences"),
        }})

    @action(detail=False, methods=["post"])
    def generate(self, request):
        week = self._week(request.data.get("week")) or weekly.last_week_start()
        report = weekly.generate(week, employee=request.employee)
        return Response({"data": {"report": _report(report)}})
