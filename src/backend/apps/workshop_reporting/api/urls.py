from django.urls import path
from rest_framework.routers import SimpleRouter

from .daily_reports import DailyReportView
from .employee_assignments import EmployeeAssignmentView
from .punch_reports import (
    MyPunchAssignmentsView, PendingWorkReportConfirmView, PendingWorkReportGroupConfirmView, PendingWorkReportQuantityView,
    PendingWorkReportGroupsView, PendingWorkReportsView,
)
from .views import (
    ReportingContextView,
    PlanWageStatusView,
    ScheduleProgressStatusView,
    WageSchemeViewSet,
    WorkReportDayDetailView,
    WorkReportDayListView,
    WorkReportTaskListView,
    WorkReportTaskProductImageView,
    WorkReportViewSet,
)


router = SimpleRouter()
router.register("wage-schemes", WageSchemeViewSet, basename="wage-scheme")
router.register("work-reports", WorkReportViewSet, basename="work-report")

urlpatterns = [
    path("my-punch-assignments/", MyPunchAssignmentsView.as_view(), name="my-punch-assignments"),
    path("pending-work-reports/", PendingWorkReportsView.as_view(), name="pending-work-reports"),
    path("pending-work-reports/count/", PendingWorkReportsView.as_view(count_only=True), name="pending-work-report-count"),
    path("pending-work-reports/groups/", PendingWorkReportGroupsView.as_view(), name="pending-work-report-groups"),
    path("pending-work-reports/groups/<uuid:task_id>/confirm/", PendingWorkReportGroupConfirmView.as_view(),
         name="pending-work-report-group-confirm"),
    path("pending-work-reports/<uuid:pk>/", PendingWorkReportQuantityView.as_view(), name="pending-work-report-quantity"),
    path("pending-work-reports/<uuid:pk>/confirm/", PendingWorkReportConfirmView.as_view(), name="pending-work-report-confirm"),
    path("employee-assignments/", EmployeeAssignmentView.as_view(), name="workshop-employee-assignments"),
    path("daily-reports/", DailyReportView.as_view(), name="workshop-daily-reports"),
    path("context/", ReportingContextView.as_view(), name="workshop-reporting-context"),
    path("plan-wage-statuses/", PlanWageStatusView.as_view(), name="workshop-reporting-plan-wage-statuses"),
    path("schedule-progress-statuses/", ScheduleProgressStatusView.as_view(), name="workshop-reporting-schedule-progress-statuses"),
    path("work-report-days/", WorkReportDayListView.as_view(), name="work-report-day-list"),
    path("work-report-tasks/", WorkReportTaskListView.as_view(), name="work-report-task-list"),
    path("work-report-tasks/<str:task_id>/products/<str:product_line_id>/image/", WorkReportTaskProductImageView.as_view(), name="work-report-task-product-image"),
    path("work-report-days/<str:production_date>/", WorkReportDayDetailView.as_view(), name="work-report-day-detail"),
] + router.urls
