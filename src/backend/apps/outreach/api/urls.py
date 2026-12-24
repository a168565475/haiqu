from django.urls import path
from rest_framework.routers import SimpleRouter

from apps.mailer.views import changyou_callback_view, open_pixel_view, unsubscribe_view

from .assistant_views import AssistantViewSet
from .search_views import SearchViewSet, xfindly_callback_view
from .workbench_views import WeeklyReportViewSet, WorkbenchViewSet
from .views import poster_view, AISettingsViewSet, ImportViewSet, InboundViewSet, LeadCompanyViewSet, OutboundMessageViewSet, SendSettingsViewSet, SequenceViewSet, SuppressionViewSet, TemplateSetViewSet

router = SimpleRouter()
router.register("companies", LeadCompanyViewSet, basename="outreach-company")
router.register("suppressions", SuppressionViewSet, basename="outreach-suppression")
router.register("outbound-messages", OutboundMessageViewSet, basename="outreach-outbound")
router.register("send-settings", SendSettingsViewSet, basename="outreach-send-settings")
router.register("sequences", SequenceViewSet, basename="outreach-sequence")
router.register("templates", TemplateSetViewSet, basename="outreach-template")
router.register("ai-settings", AISettingsViewSet, basename="outreach-ai-settings")
router.register("inbound", InboundViewSet, basename="outreach-inbound")
router.register("imports", ImportViewSet, basename="outreach-import")
router.register("search", SearchViewSet, basename="outreach-search")
router.register("assistant", AssistantViewSet, basename="outreach-assistant")
router.register("workbench", WorkbenchViewSet, basename="outreach-workbench")
router.register("weekly-reports", WeeklyReportViewSet, basename="outreach-weekly-report")

urlpatterns = [
    path("unsubscribe/<uuid:token>/", unsubscribe_view, name="outreach-unsubscribe"),
    path("o/<uuid:token>.gif", open_pixel_view, name="outreach-open-pixel"),
    path("posters/<uuid:token>.jpg", poster_view, name="outreach-poster"),
    path("changyou/<str:token>/<str:kind>/", changyou_callback_view, name="outreach-changyou-callback"),
    path("xfindly/callback/", xfindly_callback_view, name="outreach-xfindly-callback"),
    *router.urls,
]
