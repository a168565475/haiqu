from django.urls import path
from rest_framework.routers import SimpleRouter

from .factory_work import MyWorkDetailView, MyWorkFeedbackView, MyWorkListView
from .views import ApprovalViewSet, SlaTrackingViewSet, TaskSourceOptionsView, TaskViewSet


router = SimpleRouter()
router.register("tasks", TaskViewSet, basename="task")
router.register("approvals", ApprovalViewSet, basename="approval")
router.register("sla-trackings", SlaTrackingViewSet, basename="sla-tracking")

urlpatterns = [
    path("factory-work/", MyWorkListView.as_view(), name="factory-work"),
    path("factory-work/<uuid:pk>/", MyWorkDetailView.as_view(), name="factory-work-detail"),
    path("factory-work/<uuid:pk>/feedback/", MyWorkFeedbackView.as_view(), name="factory-work-feedback"),
    path("task-source-options/", TaskSourceOptionsView.as_view(), name="task-source-options"),
    *router.urls,
]
