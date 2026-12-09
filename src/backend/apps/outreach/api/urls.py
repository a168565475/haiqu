from django.urls import path
from rest_framework.routers import SimpleRouter

from apps.mailer.views import unsubscribe_view

from .views import LeadCompanyViewSet, OutboundMessageViewSet, SendSettingsViewSet, SuppressionViewSet

router = SimpleRouter()
router.register("companies", LeadCompanyViewSet, basename="outreach-company")
router.register("suppressions", SuppressionViewSet, basename="outreach-suppression")
router.register("outbound-messages", OutboundMessageViewSet, basename="outreach-outbound")
router.register("send-settings", SendSettingsViewSet, basename="outreach-send-settings")

urlpatterns = [
    path("unsubscribe/<uuid:token>/", unsubscribe_view, name="outreach-unsubscribe"),
    *router.urls,
]
