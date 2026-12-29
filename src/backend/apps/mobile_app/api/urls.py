from django.urls import path

from .views import AppConfigView, DeviceDetailView, DeviceListView, PasswordView, TodoView


urlpatterns = [
    path("config/", AppConfigView.as_view(), name="mobile-app-config"),
    path("devices/", DeviceListView.as_view(), name="mobile-app-devices"),
    path("devices/<str:device_id>/", DeviceDetailView.as_view(), name="mobile-app-device"),
    path("todo/", TodoView.as_view(), name="mobile-app-todo"),
    path("password/", PasswordView.as_view(), name="mobile-app-password"),
]
