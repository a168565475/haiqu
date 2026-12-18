from django.contrib import admin
from django.urls import include, path
from apps.boms.mcp.setup import setup as bom_import_setup
from apps.boms.mcp.pairing import BomPairingView
from apps.boms.mcp.transport import BomImportMcp, BomImportUpload


urlpatterns = [
    path("mcp/bom-import", BomImportMcp.as_view(), name="bom-import-mcp"),
    path("mcp/bom-import/pair", BomPairingView.as_view(), name="bom-import-pair"),
    path("mcp/bom-import/upload", BomImportUpload.as_view(), name="bom-import-upload"),
    path("mcp/bom-import/setup/", bom_import_setup, name="bom-import-setup"),
    path("", include("apps.assistant_api.factory_urls")),
    path("", include("apps.assistant_api.oauth_urls")),
    path("api/assistant/v1/", include("apps.assistant_api.urls")),
    path("api/workshop-training/", include("apps.workshop_reporting.training_urls")),
    path("admin/", admin.site.urls),
    path("api/v1/workshop-mobile/", include("apps.workshop_mobile.urls")),
    path("api/", include("apps.core.urls")),
]
