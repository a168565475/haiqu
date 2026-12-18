from django.urls import path

from . import payroll_views, rule_schedule_views, schedule_views, workbench_views
from .punch_views import PersonalPunchView
from .wecom_contacts_callback import WeComContactsCallbackView


urlpatterns = [
    path("punch/", PersonalPunchView.as_view(), name="attendance-personal-punch"),
    path("rules/", schedule_views.RulesView.as_view(), name="attendance-rules"),
    path("rule-schedules/", rule_schedule_views.RuleScheduleListCreateView.as_view(), name="attendance-rule-schedules"),
    path("rule-schedules/<uuid:schedule_id>/", rule_schedule_views.RuleScheduleDetailView.as_view(), name="attendance-rule-schedule-detail"),
    # 考勤月表工作台接口
    path("matrix/", workbench_views.AttendanceMatrixView.as_view(), name="attendance-matrix"),
    path("matrix/export/", workbench_views.AttendanceMatrixExportView.as_view(), name="attendance-matrix-export"),
    path("matrix/override/", workbench_views.AttendanceDayOverrideView.as_view(), name="attendance-matrix-override"),
    path("matrix/override/attachments/", workbench_views.AttendanceDayAttachmentUploadView.as_view(), name="attendance-matrix-override-attachment-upload"),
    path("matrix/override/attachments/<uuid:attachment_id>/", workbench_views.AttendanceDayAttachmentDeleteView.as_view(), name="attendance-matrix-override-attachment-delete"),
    path("matrix/override/attachments/<uuid:attachment_id>/preview/", workbench_views.AttendanceDayAttachmentPreviewView.as_view(), name="attendance-matrix-override-attachment-preview"),
    path("matrix/salary/", workbench_views.AttendanceSalaryAdjustmentView.as_view(), name="attendance-matrix-salary"),
    path("matrix/submit/", workbench_views.AttendanceMonthSubmitView.as_view(), name="attendance-matrix-submit"),
    path("quick-sync/", workbench_views.AttendanceQuickSyncView.as_view(), name="attendance-quick-sync"),
    path("workbench-config/", workbench_views.AttendanceWorkbenchConfigView.as_view(), name="attendance-workbench-config"),
    path("wecom-contacts-callback/", WeComContactsCallbackView.as_view(), name="attendance-wecom-contacts-callback"),
    # 工厂部门白名单、扣款规则、员工薪资档案与月度工资管理接口
    path("deduction-rules/", payroll_views.DeductionRuleView.as_view(), name="attendance-deduction-rules"),
    path("payroll-profiles/", payroll_views.EmployeePayrollProfileListView.as_view(), name="attendance-payroll-profiles"),
    path("payroll-profiles/bulk/", payroll_views.EmployeePayrollProfileBulkView.as_view(), name="attendance-payroll-profiles-bulk"),
    path("payroll-profiles/<uuid:employee_id>/employment-status/", payroll_views.EmployeeEmploymentStatusView.as_view(), name="attendance-employee-employment-status"),
    path("employment-roster/", payroll_views.AttendanceEmploymentRosterView.as_view(), name="attendance-employment-roster"),
    path("payroll/", payroll_views.PayrollMonthView.as_view(), name="attendance-payroll-month"),
    path("payroll/generate/", payroll_views.PayrollGenerateView.as_view(), name="attendance-payroll-generate"),
    path("payroll/items/<uuid:item_id>/", payroll_views.PayrollItemUpdateView.as_view(), name="attendance-payroll-item-update"),
    path("payroll/status/", payroll_views.PayrollBatchStatusView.as_view(), name="attendance-payroll-status"),
    path("payroll/export/", payroll_views.PayrollExportView.as_view(), name="attendance-payroll-export"),
    path("social-security/", payroll_views.SocialSecurityConfigView.as_view(), name="attendance-social-security"),
]
