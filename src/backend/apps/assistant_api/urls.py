from django.urls import path

from apps.journal_mcp.views import JournalMcpView

from .delivery_views import journal_token_page
from .manager_views import ManagerJournalsView

urlpatterns = [
    path('manager/work-journals', ManagerJournalsView.as_view()),
    path('manager/work-journals/mcp', JournalMcpView.as_view(), name='journal-mcp'),
    path('manager/work-journals/token', journal_token_page),
]
