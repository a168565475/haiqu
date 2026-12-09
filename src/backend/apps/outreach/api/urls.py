from rest_framework.routers import SimpleRouter

from .views import LeadCompanyViewSet, OutboundMessageViewSet, SuppressionViewSet

router = SimpleRouter()
router.register("companies", LeadCompanyViewSet, basename="outreach-company")
router.register("suppressions", SuppressionViewSet, basename="outreach-suppression")
router.register("outbound-messages", OutboundMessageViewSet, basename="outreach-outbound")

urlpatterns = router.urls
