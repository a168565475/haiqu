"""新版考勤月表工作台 API 视图。"""
from urllib.parse import quote

from django.db.migrations.recorder import MigrationRecorder
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.access_control.permissions import SuperadministratorOnly
from . import workbench_selectors, workbench_services
from .views import AttendanceUnavailable, AttendanceView, ERROR_RESPONSES
from .workbench_serializers import (
    DayOverrideSaveSerializer,
    MatrixQuerySerializer,
    QuickSyncSerializer,
    SalaryAdjustmentSaveSerializer,
    WorkbenchConfigSaveSerializer,
)


class WorkbenchView(AttendanceView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not MigrationRecorder.Migration.objects.filter(app="attendance", name="0003_workbench_models").exists():
            raise AttendanceUnavailable()


class AttendanceMatrixView(WorkbenchView):
    @extend_schema(parameters=[MatrixQuerySerializer], responses={
        200: OpenApiResponse(description="考勤月表及 can_sync_employees。仅超级管理员可见工资、工资合计及配置。"),
        **ERROR_RESPONSES,
    })
    def get(self, request):
        query = MatrixQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = workbench_selectors.build_matrix(**query.validated_data)
        data["can_sync_employees"] = workbench_services.can_sync_employees(request, data["config"])
        if not request.user.is_superuser:
            del data["config"], data["summary"]["total_salary"]
            for employee in data["employees"]:
                del employee["salary"]
        return Response({"data": data})


class AttendanceMatrixExportView(WorkbenchView):
    @extend_schema(parameters=[MatrixQuerySerializer], responses={
        200: OpenApiResponse(description="考勤 Excel，仅超级管理员的导出包含扣款和工资列。"), **ERROR_RESPONSES,
    })
    def get(self, request):
        query = MatrixQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        matrix = workbench_selectors.build_matrix(**query.validated_data)
        content = workbench_services.export_matrix_xlsx(matrix, include_salary=request.user.is_superuser)
        filename = f"考勤月表-{matrix['month']}.xlsx"
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
        return response


class AttendanceDayOverrideView(WorkbenchView):
    sync_access = True

    @extend_schema(request=DayOverrideSaveSerializer, responses={200: OpenApiResponse(description="已保存修正"), **ERROR_RESPONSES})
    def put(self, request):
        serializer = DayOverrideSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = workbench_services.save_day_override(request, serializer.validated_data)
        return Response({"data": result})


class AttendanceSalaryAdjustmentView(WorkbenchView):
    sync_access = True
    permission_classes = [*AttendanceView.permission_classes, SuperadministratorOnly]

    @extend_schema(request=SalaryAdjustmentSaveSerializer, responses={200: OpenApiResponse(description="已保存工资调整"), **ERROR_RESPONSES})
    def put(self, request):
        serializer = SalaryAdjustmentSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = workbench_services.save_salary_adjustment(request, serializer.validated_data)
        return Response({"data": result})


class AttendanceQuickSyncView(WorkbenchView):
    sync_access = True

    @extend_schema(request=QuickSyncSerializer, responses={200: OpenApiResponse(description="同步回执"), **ERROR_RESPONSES})
    def post(self, request):
        serializer = QuickSyncSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["sync_employees"]:
            workbench_services.require_employee_sync(request)
        result = workbench_services.run_quick_sync(
            serializer.validated_data["month"],
            sync_employees=serializer.validated_data["sync_employees"],
            actor_employee=request.employee,
            request=request,
        )
        return Response({"data": result})


class AttendanceWorkbenchConfigView(WorkbenchView):
    sync_access = True
    permission_classes = [*AttendanceView.permission_classes, SuperadministratorOnly]

    @extend_schema(request=WorkbenchConfigSaveSerializer, responses={200: OpenApiResponse(description="已保存配置"), **ERROR_RESPONSES})
    def put(self, request):
        serializer = WorkbenchConfigSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = workbench_services.save_workbench_config(request, serializer.validated_data)
        return Response({"data": result})
