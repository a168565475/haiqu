from django.urls import path

from .delivery_views import journal_token_page
from .manager_views import ManagerJournalsView

urlpatterns = [
    path('manager/work-journals', ManagerJournalsView.as_view()),
    path('manager/work-journals/token', journal_token_page),
]
