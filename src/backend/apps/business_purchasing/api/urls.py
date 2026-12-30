from django.urls import re_path
from rest_framework.routers import SimpleRouter

from ..shared_files import SharedContractView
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

urlpatterns = [
    re_path(rf"^shared/(?P<pk>{UUID})-(?P<signature>[0-9a-f]{{40}})(?P<extension>\.[a-z]{{3,4}})$", SharedContractView.as_view(), name="biz-shared-contract"),
    *router.urls,
]
