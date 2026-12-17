from django.contrib import admin
from django.urls import include, path


urlpatterns = [
    path("", include("apps.assistant_api.factory_urls")),
    path("", include("apps.assistant_api.oauth_urls")),
    path("api/assistant/v1/", include("apps.assistant_api.urls")),
    path("api/workshop-training/", include("apps.workshop_reporting.training_urls")),
    path("admin/", admin.site.urls),
    path("api/v1/workshop-mobile/", include("apps.workshop_mobile.urls")),
    path("api/", include("apps.core.urls")),
]
