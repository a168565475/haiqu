from django.urls import path

from . import schedule_views, views, workbench_views
from .punch_views import PersonalPunchView


urlpatterns = [
    path("punch/", PersonalPunchView.as_view(), name="attendance-personal-punch"),
    path("overview/", views.OverviewView.as_view(), name="attendance-overview"),
    path("records/monthly/", views.MonthlyRecordsView.as_view(), name="attendance-monthly"),
    path("records/daily/", views.DailyRecordsView.as_view(), name="attendance-daily"),
    path("records/raw/", views.RawRecordsView.as_view(), name="attendance-raw"),
    path("calendar/", views.CalendarView.as_view(), name="attendance-calendar"),
    path("vacation/", views.VacationView.as_view(), name="attendance-vacation"),
    path("schedule/", schedule_views.ScheduleView.as_view(), name="attendance-schedule"),
    path("rules/", schedule_views.RulesView.as_view(), name="attendance-rules"),
    path("sync-runs/", views.SyncStartView.as_view(), name="attendance-sync-start"),
    path("sync-runs/<uuid:run_id>/", views.SyncDetailView.as_view(), name="attendance-sync-detail"),
    path("sync-runs/<uuid:run_id>/step/", views.SyncStepView.as_view(), name="attendance-sync-step"),
    # 新版独立考勤月表工作台接口
    path("matrix/", workbench_views.AttendanceMatrixView.as_view(), name="attendance-matrix"),
    path("matrix/export/", workbench_views.AttendanceMatrixExportView.as_view(), name="attendance-matrix-export"),
    path("matrix/override/", workbench_views.AttendanceDayOverrideView.as_view(), name="attendance-matrix-override"),
    path("matrix/salary/", workbench_views.AttendanceSalaryAdjustmentView.as_view(), name="attendance-matrix-salary"),
    path("quick-sync/", workbench_views.AttendanceQuickSyncView.as_view(), name="attendance-quick-sync"),
    path("workbench-config/", workbench_views.AttendanceWorkbenchConfigView.as_view(), name="attendance-workbench-config"),
]
