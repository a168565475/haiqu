from rest_framework.routers import SimpleRouter

from .views import FileViewSet, OrderViewSet, PaymentViewSet, SampleViewSet, SettingsViewSet, SupplierViewSet

UUID = "[0-9a-f-]{36}"
for view in (FileViewSet, OrderViewSet, PaymentViewSet, SampleViewSet, SupplierViewSet):
    view.lookup_value_regex = UUID

router = SimpleRouter()
router.register("suppliers", SupplierViewSet, basename="biz-supplier")
router.register("orders", OrderViewSet, basename="biz-order")
router.register("payments", PaymentViewSet, basename="biz-payment")
router.register("samples", SampleViewSet, basename="biz-sample")
router.register("files", FileViewSet, basename="biz-file")
router.register("", SettingsViewSet, basename="biz-settings")

urlpatterns = router.urls
