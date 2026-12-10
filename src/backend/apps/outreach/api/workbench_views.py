"""今日工作台（M7-T2）。"""
from rest_framework import viewsets
from rest_framework.response import Response

from .. import workbench
from ..models import LeadCompany
from .views import PERMISSIONS


class WorkbenchViewSet(viewsets.GenericViewSet):
    """GET：今天的回信、待审核、新 A/B 客户、发信、邮箱、后台任务。主管看全部，业务员看自己的。"""

    permission_classes = PERMISSIONS
    action_permission_map = {"list": "outreach.view_leadcompany"}
    queryset = LeadCompany.objects.none()

    def list(self, request):
        see_all = request.user.has_perm("outreach.review_all_sequences")
        return Response({"data": workbench.summary(employee=request.employee, see_all=see_all)})
