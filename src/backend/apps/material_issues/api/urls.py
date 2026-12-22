from rest_framework.routers import SimpleRouter

from .views import MaterialIssueViewSet
from .return_views import MaterialReturnViewSet
from .processing_views import MetalProcessingSourceViewSet


router = SimpleRouter()
router.register("material-issues", MaterialIssueViewSet, basename="material-issue")
router.register("material-returns", MaterialReturnViewSet, basename="material-return")
router.register("metal-processing-sources", MetalProcessingSourceViewSet, basename="metal-processing-source")

urlpatterns = router.urls
