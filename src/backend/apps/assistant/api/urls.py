from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import AssistantStatusView, ConversationViewSet, ManageViewSet, PollView, TurnViewSet

router = SimpleRouter()
router.register("conversations", ConversationViewSet, basename="assistant-conversation")
router.register("turns", TurnViewSet, basename="assistant-turn")

urlpatterns = [
    path("status/", AssistantStatusView.as_view(), name="assistant-status"),
    path("poll/", PollView.as_view(), name="assistant-poll"),
    path("settings/", ManageViewSet.as_view({"get": "show_settings", "patch": "change_settings"}), name="assistant-settings"),
    path("usage/", ManageViewSet.as_view({"get": "usage"}), name="assistant-usage"),
    path("issues/", ManageViewSet.as_view({"get": "issues"}), name="assistant-issues"),
    path("issues/<uuid:pk>/", ManageViewSet.as_view({"patch": "issue"}), name="assistant-issue"),
    *router.urls,
]
