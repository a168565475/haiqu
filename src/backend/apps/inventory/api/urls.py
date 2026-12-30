from rest_framework.routers import SimpleRouter
from .consumables import ConsumableViewSet
from .internal_receipts import InternalReceiptViewSet
from .finished_receipts import AssemblyReceiptViewSet, FinishedRecordViewSet
from .finished_overview import FinishedOverviewViewSet, LegacyFinishedOrderViewSet
from .off_task_receipts import OffTaskReceiptViewSet
from .material_inbound_sources import MaterialInboundSourceViewSet
from .material_transfers import MaterialTransferViewSet
from .material_stock_records import MaterialStockRecordsView
from .warehouse_board import WarehouseBoardView
from .warehouse_workbench import WarehouseWorkbenchViewSet
from django.urls import path

from .views import (
    FinishedGoodsInventoryViewSet,
    MaterialInventoryViewSet,
    WarehouseLocationViewSet,
    WarehouseViewSet,
    WarehouseZoneViewSet,
)


router = SimpleRouter()
router.register("consumables", ConsumableViewSet, basename="consumable")
router.register("warehouse-workbench", WarehouseWorkbenchViewSet, basename="warehouse-workbench")
router.register("assembly-finished-receipts", AssemblyReceiptViewSet, basename="assembly-finished-receipt")
router.register("off-task-finished-receipts", OffTaskReceiptViewSet, basename="off-task-finished-receipt")
router.register("finished-goods-records", FinishedRecordViewSet, basename="finished-goods-record")
router.register("semi-finished-receipts", InternalReceiptViewSet, basename="semi-finished-receipt")
router.register("warehouses", WarehouseViewSet, basename="warehouse")
router.register("warehouse-zones", WarehouseZoneViewSet, basename="warehouse-zone")
router.register("warehouse-locations", WarehouseLocationViewSet, basename="warehouse-location")
router.register("finished-goods-inventory", FinishedGoodsInventoryViewSet, basename="finished-goods-inventory")
router.register("material-inventory", MaterialInventoryViewSet, basename="material-inventory")
router.register("material-transfers", MaterialTransferViewSet, basename="material-transfer")

urlpatterns = [
    path("finished-goods-overview/", FinishedOverviewViewSet.as_view({"get": "overview"}), name="finished-goods-overview"),
    path("legacy-finished-orders/<uuid:pk>/", LegacyFinishedOrderViewSet.as_view({"get": "retrieve", "patch": "partial_update"}), name="legacy-finished-order-detail"),
    path("warehouse-board/", WarehouseBoardView.as_view(), name="warehouse-board"),
    path("material-stock-records/", MaterialStockRecordsView.as_view(), name="material-stock-records"),
    path("material-inbound-sources/", MaterialInboundSourceViewSet.as_view({"get": "list"}), name="material-inbound-source-list"),
    path("material-inbound-sources/options/", MaterialInboundSourceViewSet.as_view({"get": "options_list"}), name="material-inbound-source-options"),
    path("material-inbound-sources/public-options/", MaterialInboundSourceViewSet.as_view({"get": "public_options"}), name="material-inbound-source-public-options"),
    path("material-inbound-sources/<uuid:pk>/", MaterialInboundSourceViewSet.as_view({"get": "retrieve"}), name="material-inbound-source-detail"),
    *router.urls,
]
