from django.urls import path
from rest_framework.routers import SimpleRouter

from .model_settings import ModelSettingsViewSet
from .views import AssistantStatusView, CompanyAliasViewSet, ConversationViewSet, DraftViewSet, FileViewSet, ManageViewSet, MessageViewSet, MineViewSet, PickViewSet, PollView, ProposalViewSet, RoleNoteViewSet, ScheduleViewSet, ShortcutsView, TaskViewSet, TodosView, TurnViewSet, WatchViewSet

router = SimpleRouter()
router.register("conversations", ConversationViewSet, basename="assistant-conversation")
router.register("turns", TurnViewSet, basename="assistant-turn")
router.register("drafts", DraftViewSet, basename="assistant-draft")
router.register("proposals", ProposalViewSet, basename="assistant-proposal")
router.register("picks", PickViewSet, basename="assistant-pick")
router.register("tasks", TaskViewSet, basename="assistant-task")
router.register("watches", WatchViewSet, basename="assistant-watch")
router.register("schedules", ScheduleViewSet, basename="assistant-schedule")
router.register("files", FileViewSet, basename="assistant-file")
router.register("messages", MessageViewSet, basename="assistant-message")
router.register("role-notes", RoleNoteViewSet, basename="assistant-role-note")
router.register("model-settings", ModelSettingsViewSet, basename="assistant-model-settings")
router.register("company-aliases", CompanyAliasViewSet, basename="assistant-company-alias")

urlpatterns = [
    path("status/", AssistantStatusView.as_view(), name="assistant-status"),
    path("shortcuts/", ShortcutsView.as_view(), name="assistant-shortcuts"),
    path("todos/", TodosView.as_view(), name="assistant-todos"),
    path("poll/", PollView.as_view(), name="assistant-poll"),
    path("settings/", ManageViewSet.as_view({"get": "show_settings", "patch": "change_settings"}), name="assistant-settings"),
    path("usage/", ManageViewSet.as_view({"get": "usage"}), name="assistant-usage"),
    path("issues/", ManageViewSet.as_view({"get": "issues"}), name="assistant-issues"),
    path("issues/<uuid:pk>/", ManageViewSet.as_view({"patch": "issue"}), name="assistant-issue"),
    path("memories/", MineViewSet.as_view({"get": "mine"}), name="assistant-memories"),
    path("memories/<uuid:pk>/", MineViewSet.as_view({"delete": "delete_habit", "patch": "propose_habit"}), name="assistant-memory"),
    path("aliases/<uuid:pk>/", MineViewSet.as_view({"delete": "delete_alias", "patch": "propose"}), name="assistant-alias"),
    *router.urls,
]
