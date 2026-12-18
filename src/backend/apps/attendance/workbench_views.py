"""新版考勤月表工作台 API 视图。"""
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.db.migrations.recorder import MigrationRecorder
from django.http import FileResponse, HttpResponse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.access_control.permissions import SuperadministratorOnly
from apps.files.models import USABLE_FILE_SCAN_STATUSES
from apps.wecom.selectors import get_config
from . import workbench_selectors, workbench_services
from .models import AttendanceDayAttachment
from .views import AttendanceUnavailable, AttendanceView, ERROR_RESPONSES
from .workbench_serializers import (
    AttendanceMonthSubmitSerializer,
    DayAttachmentUploadSerializer,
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
        200: OpenApiResponse(description=(
            "考勤月表及 can_sync_employees。department_tree 为 ERP 部门树，员工行含 department_ids、workshop_name，"
            "directory_summaries 按目录节点汇总。仅超级管理员可见工资、工资合计及配置。"
        )),
        **ERROR_RESPONSES,
    })
    def get(self, request):
        query = MatrixQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = workbench_selectors.build_directory_matrix(**query.validated_data)
        data["can_sync_employees"] = workbench_services.can_sync_employees(request, data["config"])
        if not request.user.is_superuser:
            del data["config"], data["deduction_rule"], data["summary"]["total_salary"]
            for summary in data["directory_summaries"].values():
                del summary["total_salary"]
            for employee in data["employees"]:
                del employee["salary"], employee["social_security_personal"]
        return Response({"data": data})


class AttendanceMatrixExportView(WorkbenchView):
    @extend_schema(parameters=[MatrixQuerySerializer], responses={
        200: OpenApiResponse(description="考勤 Excel，仅超级管理员的导出包含扣款和工资列。"), **ERROR_RESPONSES,
    })
    def get(self, request):
        query = MatrixQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        matrix = workbench_selectors.build_directory_matrix(**query.validated_data)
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


class AttendanceDayAttachmentUploadView(WorkbenchView):
    sync_access = True
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request=DayAttachmentUploadSerializer, responses={201: OpenApiResponse(description="已上传考勤凭证图片"), **ERROR_RESPONSES})
    def post(self, request):
        serializer = DayAttachmentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = workbench_services.upload_day_attachment(
            request,
            user_id=serializer.validated_data["user_id"],
            work_date=serializer.validated_data["work_date"],
            uploaded_file=serializer.validated_data["file"],
            caption=serializer.validated_data.get("caption", ""),
        )
        return Response({"data": result}, status=status.HTTP_201_CREATED)


class AttendanceDayAttachmentDeleteView(WorkbenchView):
    sync_access = True

    @extend_schema(responses={200: OpenApiResponse(description="已删除考勤凭证图片"), **ERROR_RESPONSES})
    def delete(self, request, attachment_id):
        result = workbench_services.delete_day_attachment(request, attachment_id)
        return Response({"data": result})


class AttendanceDayAttachmentPreviewView(WorkbenchView):
    @extend_schema(responses={200: OpenApiResponse(description="预览考勤凭证图片"), **ERROR_RESPONSES})
    def get(self, request, attachment_id):
        corp_id = get_config().corp_id
        attachment = (
            AttendanceDayAttachment.objects.select_related("override", "business_file")
            .filter(pk=attachment_id, override__corp_id=corp_id)
            .first()
        )
        if attachment is None:
            raise NotFound("考勤凭证图片不存在。")
        business_file = attachment.business_file
        if business_file.scan_status not in USABLE_FILE_SCAN_STATUSES:
            raise NotFound("考勤凭证图片尚未通过安全扫描。")
        media_root = Path(settings.MEDIA_ROOT).resolve()
        file_path = (media_root / business_file.storage_key).resolve()
        if media_root not in file_path.parents or not file_path.is_file():
            raise NotFound("考勤凭证图片文件不存在。")
        return FileResponse(
            file_path.open("rb"),
            as_attachment=False,
            filename=business_file.original_name,
            content_type=business_file.content_type,
        )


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


class AttendanceMonthSubmitView(WorkbenchView):
    sync_access = True

    @extend_schema(request=AttendanceMonthSubmitSerializer, responses={200: OpenApiResponse(description="考勤月度提交状态"), **ERROR_RESPONSES})
    def post(self, request):
        serializer = AttendanceMonthSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = workbench_services.submit_attendance_month(request, **serializer.validated_data)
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
